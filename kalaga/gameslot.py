"""A fair, crash-safe queue for the one game process this PC can run at a time.

Only one ``victory.exe`` may run at a time: the card and the memory are
shared, and frame times measured beside another run are worthless.  Every
agent that wants the game joins this queue:

    python scripts\\gameslot.py run --name <agent-topic> --minutes <expected> -- <command...>
    python -m kalaga launch --slot <agent-topic> --slot-minutes <expected>

``run`` registers the caller (its pid), waits until it is first, then starts
the command and holds the slot until the command exits.  The slot is released
in a ``finally``, so Ctrl+C and exceptions release it too.  A process that is
killed outright leaves an entry behind; the next reader removes it because its
pid no longer exists.

State lives in ``logs/gameslot/`` (git-ignored):

* ``state.json`` - the holder and the FIFO queue, written atomically
  (temp file + ``os.replace``).
* ``lock`` - created with ``O_EXCL`` and removed after each short update; it
  serialises readers and writers.  A lock whose owner died is taken over.

If a ``victory.exe`` runs that the queue does not know about (an older script
that still polls for a quiet PC), the queue waits for it to end before starting
the next command.  A holder past twice its expected time is shown in
``status``, never killed.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

# A holder past this multiple of its expected minutes is reported, not killed.
OVERDUE_FACTOR = 2.0

# Windows process access rights used by pid_alive().
_SYNCHRONIZE = 0x00100000
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5

_TH32CS_SNAPPROCESS = 0x00000002


@dataclass
class Entry:
    """One agent in the queue, or the holder (``started`` is set then)."""

    name: str
    pid: int
    seq: int
    joined: float
    minutes: float
    command: str = ""
    started: float | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "pid": self.pid,
            "seq": self.seq,
            "joined": self.joined,
            "minutes": self.minutes,
            "command": self.command,
            "started": self.started,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Entry":
        started = data.get("started")
        return cls(
            name=str(data.get("name", "?")),
            pid=int(data.get("pid", 0)),
            seq=int(data.get("seq", 0)),
            joined=float(data.get("joined", 0.0)),
            minutes=float(data.get("minutes", 0.0)),
            command=str(data.get("command", "")),
            started=float(started) if started is not None else None,
        )


@dataclass
class State:
    seq: int = 0
    holder: Entry | None = None
    queue: list[Entry] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "holder": self.holder.to_dict() if self.holder else None,
            "queue": [entry.to_dict() for entry in self.queue],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "State":
        holder = data.get("holder")
        queue = data.get("queue") or []
        return cls(
            seq=int(data.get("seq", 0)),
            holder=Entry.from_dict(holder) if isinstance(holder, dict) else None,
            queue=[Entry.from_dict(e) for e in queue if isinstance(e, dict)],
        )


@dataclass
class Status:
    """What ``status`` shows: the holder, the waiting line, unknown games."""

    holder: Entry | None
    queue: list[Entry]
    unknown: list[int]
    now: float

    @property
    def holder_elapsed(self) -> float:
        if self.holder is None:
            return 0.0
        return max(0.0, self.now - (self.holder.started or self.holder.joined))

    @property
    def holder_expected_end(self) -> float | None:
        if self.holder is None:
            return None
        return (self.holder.started or self.now) + self.holder.minutes * 60.0

    @property
    def overdue(self) -> bool:
        if self.holder is None or self.holder.minutes <= 0:
            return False
        return self.holder_elapsed > OVERDUE_FACTOR * self.holder.minutes * 60.0


def _read_text_shared(path: Path) -> str:
    """Read a small file without blocking its deletion on Windows.

    Python's ``open()`` does not pass ``FILE_SHARE_DELETE``, so a reader holds
    the lock file undeletable for a moment.  With several agents polling that
    window is hit often: the owner's ``unlink`` fails, the lock leaks and the
    owner then waits on its own lock.  ``CreateFileW`` with all three share
    flags closes that hole.
    """

    if os.name != "nt":
        return path.read_text(encoding="utf-8")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ]
    kernel32.ReadFile.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
    ]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(
        str(path),
        0x80000000,              # GENERIC_READ
        0x1 | 0x2 | 0x4,         # FILE_SHARE_READ | WRITE | DELETE
        None,
        3,                       # OPEN_EXISTING
        0x80,                    # FILE_ATTRIBUTE_NORMAL
        None,
    )
    if not handle or handle in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        error = ctypes.get_last_error()
        if error == 2:  # ERROR_FILE_NOT_FOUND
            raise FileNotFoundError(str(path))
        raise PermissionError(error, "cannot read", str(path))
    try:
        chunks: list[bytes] = []
        while True:
            buffer = ctypes.create_string_buffer(4096)
            read = ctypes.c_uint32()
            if not kernel32.ReadFile(handle, buffer, 4096, ctypes.byref(read), None):
                raise OSError(ctypes.get_last_error(), "ReadFile failed", str(path))
            if not read.value:
                break
            chunks.append(buffer.raw[: read.value])
        return b"".join(chunks).decode("utf-8", "replace")
    finally:
        kernel32.CloseHandle(handle)


def default_state_dir() -> Path:
    override = os.environ.get("KALAGA_GAMESLOT_DIR")
    if override:
        return Path(override)
    from .config import REPO_ROOT

    return main_checkout(Path(REPO_ROOT)) / "logs" / "gameslot"


def main_checkout(root: Path) -> Path:
    """The main checkout of the repository `root` belongs to.

    Agents run from separate git worktrees of this repo; each worktree's
    `.git` is a file (`gitdir: <main>/.git/worktrees/<name>`). The queue must
    be one queue for all of them, so its state lives in the main checkout.
    """
    marker = root / ".git"
    if marker.is_file():
        try:
            text = marker.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return root
        for line in text.splitlines():
            if line.startswith("gitdir:"):
                gitdir = Path(line[len("gitdir:"):].strip())
                if not gitdir.is_absolute():
                    gitdir = (root / gitdir).resolve()
                # <main>/.git/worktrees/<name> -> <main>
                if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                    return gitdir.parent.parent.parent
    return root


# ---------------------------------------------------------------------------
# Process probes (stdlib only; no psutil, no tasklist subprocess)


def pid_alive(pid: int) -> bool:
    """Whether *pid* is a live process.  On Windows ``os.kill(pid, 0)`` would
    terminate it, so OpenProcess + GetExitCodeProcess is used instead."""

    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(
        _SYNCHRONIZE | _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        # A live process we may not query (a system service) denies access;
        # a dead one fails with ERROR_INVALID_PARAMETER.
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ProcessID", ctypes.c_uint32),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_uint32),
        ("cntThreads", ctypes.c_uint32),
        ("th32ParentProcessID", ctypes.c_uint32),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_uint32),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def running_victory_pids(name: str = "victory.exe") -> list[int]:
    """Pids of running processes whose executable is *name* (Windows only)."""

    if os.name != "nt":
        return []
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    kernel32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return []
    wanted = name.casefold()
    found: list[int] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.casefold() == wanted:
                found.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


# ---------------------------------------------------------------------------
# The queue


class Queue:
    """The shared game slot: a FIFO queue with one holder at a time."""

    def __init__(
        self,
        directory: str | Path | None = None,
        *,
        alive=None,
        victory_pids=None,
        clock=None,
        sleep=None,
        poll: float = 5.0,
        lock_timeout: float = 120.0,
        lock_stale: float = 120.0,
        pid: int | None = None,
    ) -> None:
        self.directory = Path(directory) if directory is not None else default_state_dir()
        self.state_path = self.directory / "state.json"
        self.lock_path = self.directory / "lock"
        self.alive = alive or pid_alive
        self.victory_pids = victory_pids or running_victory_pids
        self.clock = clock or time.time
        self._sleep = sleep or time.sleep
        self.poll = poll
        self.lock_timeout = lock_timeout
        self.lock_stale = lock_stale
        self.pid = os.getpid() if pid is None else int(pid)
        self._seq: int | None = None
        self._name = ""
        self._minutes = 0.0
        self._command = ""

    # -- state file ---------------------------------------------------------

    def _load(self) -> State:
        for attempt in range(5):
            try:
                text = _read_text_shared(self.state_path)
                break
            except FileNotFoundError:
                return State()
            except OSError:
                # A reader must never mistake a transient failure for an empty
                # queue: the next _save would then erase the holder.
                if attempt == 4:
                    raise
                time.sleep(0.01)
        try:
            data = json.loads(text)
        except ValueError:
            return State()
        if not isinstance(data, dict):
            return State()
        try:
            state = State.from_dict(data)
        except (TypeError, ValueError):
            return State()
        state.queue.sort(key=lambda entry: entry.seq)
        return state

    def _save(self, state: State) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(
            f".state.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        )
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(state.to_dict(), handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, self.state_path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05)

    # -- the lock -----------------------------------------------------------

    def _lock_state(self) -> tuple[str | None, float, int | None]:
        try:
            raw = _read_text_shared(self.lock_path)
            age = self.clock() - self.lock_path.stat().st_mtime
        except OSError:
            return None, 0.0, None
        try:
            owner = int(json.loads(raw).get("pid", 0))
        except (ValueError, TypeError, AttributeError):
            owner = None
        return raw, age, owner

    def _lock_is_stale(self, raw: str | None, age: float, owner: int | None) -> bool:
        if raw is None:
            return False
        if age > self.lock_stale:
            return True
        if owner is None:
            # A lock file caught between create and its first write: only a
            # writer that died in that window leaves it like this.
            return age > 30.0
        return not self.alive(owner)

    def _break_lock(self, stale_raw: str | None) -> None:
        if stale_raw is None:
            return
        try:
            current = _read_text_shared(self.lock_path)
            if current == stale_raw:  # not replaced by a live contender since
                os.unlink(self.lock_path)
        except OSError:
            pass

    def _acquire_lock(self) -> str:
        self.directory.mkdir(parents=True, exist_ok=True)
        token = f"{self.pid}-{uuid.uuid4().hex}"
        payload = json.dumps(
            {"pid": self.pid, "token": token, "time": self.clock()}
        )
        deadline = time.monotonic() + self.lock_timeout
        delay = 0.01
        while True:
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except (FileExistsError, PermissionError):
                # Windows reports a lock that another process is deleting as
                # access denied; both mean "someone else is mid-update".
                raw, age, owner = self._lock_state()
                if self._lock_is_stale(raw, age, owner):
                    self._break_lock(raw)
                    continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"the game-slot lock stayed busy for "
                        f"{self.lock_timeout:.0f} s: {self.lock_path}"
                    )
                self._sleep(delay)
                delay = min(delay * 2, 0.05)
                continue
            try:
                os.write(fd, payload.encode("utf-8"))
            finally:
                os.close(fd)
            return token

    def _drop_lock(self, token: str) -> None:
        # Readers share delete, so unlink normally succeeds first time.  A
        # short retry covers a reader that started before that fix, and a
        # failed unlink is retried rather than leaked: a leaked lock would
        # leave this process waiting on itself.
        for attempt in range(40):
            try:
                raw = _read_text_shared(self.lock_path)
                if json.loads(raw).get("token") != token:
                    return
                os.unlink(self.lock_path)
                return
            except FileNotFoundError:
                return
            except PermissionError:
                if attempt == 39:
                    return
                self._sleep(0.005)
            except (OSError, ValueError, AttributeError):
                return

    @contextlib.contextmanager
    def locked(self):
        """Hold the state lock: the short critical section around an update."""

        token = self._acquire_lock()
        try:
            yield
        finally:
            self._drop_lock(token)

    # -- queue operations ---------------------------------------------------

    def prune(self, state: State) -> bool:
        """Remove entries whose process is gone.  Returns whether it changed."""

        changed = False
        if state.holder is not None and not self.alive(state.holder.pid):
            state.holder = None
            changed = True
        kept = [entry for entry in state.queue if self.alive(entry.pid)]
        if len(kept) != len(state.queue):
            state.queue = kept
            changed = True
        return changed

    def _read_pruned(self) -> State:
        with self.locked():
            state = self._load()
            if self.prune(state):
                self._save(state)
            return state

    def join(self, name: str, minutes: float, command: str = "") -> Entry:
        """Register this process at the back of the FIFO queue."""

        name = str(name).strip()
        if not name:
            raise ValueError("the game slot needs a name for this run")
        if float(minutes) <= 0:
            raise ValueError("--minutes must be greater than zero")
        with self.locked():
            state = self._load()
            self.prune(state)
            state.seq += 1
            entry = Entry(
                name=name,
                pid=self.pid,
                seq=state.seq,
                joined=self.clock(),
                minutes=float(minutes),
                command=command,
            )
            # A retry from the same pid replaces its old entry, never doubles it.
            state.queue = [e for e in state.queue if e.pid != self.pid]
            state.queue.append(entry)
            self._save(state)
        self._seq = entry.seq
        self._name, self._minutes, self._command = name, float(minutes), command
        return entry

    def try_acquire(self) -> bool:
        """Take the slot if this process is first and no game is running."""

        if self._seq is None:
            raise RuntimeError("join() before try_acquire()")
        with self.locked():
            state = self._load()
            changed = self.prune(state)
            holder = state.holder
            if holder is not None and holder.pid == self.pid and holder.seq == self._seq:
                if changed:
                    self._save(state)
                return True
            mine = state.queue[0] if state.queue else None
            if (
                holder is None
                and mine is not None
                and mine.seq == self._seq
                and not self.victory_pids()
            ):
                entry = state.queue.pop(0)
                entry.started = self.clock()
                state.holder = entry
                self._save(state)
                return True
            if changed:
                self._save(state)
            return False

    def release(self) -> None:
        """Give the slot back and leave the queue; safe to call twice."""

        seq = self._seq
        if seq is None:
            return
        with self.locked():
            state = self._load()
            changed = self.prune(state)
            if (
                state.holder is not None
                and state.holder.pid == self.pid
                and state.holder.seq == seq
            ):
                state.holder = None
                changed = True
            kept = [e for e in state.queue if e.seq != seq]
            if len(kept) != len(state.queue):
                state.queue = kept
                changed = True
            if changed:
                self._save(state)
        self._seq = None

    def status(self) -> Status:
        """The current holder, queue and any game the queue does not know."""

        with self.locked():
            state = self._load()
            if self.prune(state):
                self._save(state)
            unknown = [] if state.holder else list(self.victory_pids())
            return Status(
                holder=state.holder,
                queue=list(state.queue),
                unknown=unknown,
                now=self.clock(),
            )

    def position(self) -> int | None:
        """1-based place in the waiting line, or None when not queued."""

        if self._seq is None:
            return None
        state = self._read_pruned()
        for index, entry in enumerate(state.queue, 1):
            if entry.seq == self._seq:
                return index
        return None

    def wait_turn(self, on_wait=None) -> None:
        """Block until this process holds the slot, reporting its place."""

        if self._seq is None:
            raise RuntimeError("join() before wait_turn()")
        last_key = None
        while True:
            if self.try_acquire():
                return
            state = self.status()
            position = next(
                (i for i, e in enumerate(state.queue, 1) if e.seq == self._seq), None
            )
            if position is None and not (
                state.holder is not None
                and state.holder.pid == self.pid
                and state.holder.seq == self._seq
            ):
                # Someone wiped the state file: quietly take our place again.
                self.join(self._name, self._minutes, self._command)
                continue
            key = (
                position,
                state.holder.seq if state.holder else None,
                tuple(state.unknown),
            )
            if key != last_key and on_wait is not None:
                on_wait(position, state)
            last_key = key
            self._sleep(self.poll)

    @contextlib.contextmanager
    def hold(self, name: str, minutes: float, command: str = "", on_wait=None):
        """Join, wait for the turn, hold while the block runs, then release."""

        self.join(name, minutes, command)
        try:
            self.wait_turn(on_wait=on_wait)
            yield self
        finally:
            self.release()


# ---------------------------------------------------------------------------
# Command line


def _clock(ts: float | None) -> str:
    if not ts:
        return "-"
    return time.strftime("%H:%M:%S", time.localtime(ts))


def _duration(seconds: float) -> str:
    minutes = int(round(max(0.0, seconds) / 60.0))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def format_status(status: Status, me: int | None = None) -> str:
    lines: list[str] = []
    if status.holder is not None:
        holder = status.holder
        end = status.holder_expected_end
        lines.append(
            f"holder : {holder.name} (pid {holder.pid}), started "
            f"{_clock(holder.started)}, expected end {_clock(end)}"
        )
        lines.append(
            f"         {_duration(status.holder_elapsed)} in of "
            f"{holder.minutes:g} min expected"
        )
        if status.overdue:
            lines.append(
                f"         OVERDUE: past {OVERDUE_FACTOR:g}x the expected "
                f"{holder.minutes:g} min; reported, not killed"
            )
    else:
        lines.append("holder : free")
    if status.queue:
        lines.append(f"queue  : {len(status.queue)} waiting")
        for index, entry in enumerate(status.queue, 1):
            mine = "  <- this process" if me is not None and entry.pid == me else ""
            lines.append(
                f"  {index}. {entry.name} (pid {entry.pid}), joined "
                f"{_clock(entry.joined)}, expects {entry.minutes:g} min{mine}"
            )
    else:
        lines.append("queue  : empty")
    if status.unknown:
        pids = ", ".join(str(pid) for pid in status.unknown)
        lines.append(
            f"unknown: victory.exe running outside the queue (pid {pids}); "
            "the next run waits for it to end"
        )
    return "\n".join(lines)


def announce_wait(position: int | None, status: Status) -> None:
    """The default ``on_wait`` printer for ``gameslot run`` and ``kalaga launch``."""
    if status.unknown:
        ahead = "waiting for a victory.exe the queue does not know"
    elif status.holder is not None:
        ahead = (
            f"holder {status.holder.name} (pid {status.holder.pid}), "
            f"{_duration(status.holder_elapsed)} in"
        )
    else:
        ahead = "no holder; next in line"
    place = f"#{position}" if position else "queued"
    print(f"gameslot: {place} - {ahead}", file=sys.stderr, flush=True)


def _queue_for(args) -> Queue:
    return Queue(getattr(args, "dir", None), poll=getattr(args, "poll", 5.0))


def cmd_run(args) -> int:
    command = list(args.command or [])
    if command and command[0] == "--":
        command.pop(0)
    if not command:
        print("gameslot: put the command after --, for example:\n"
              "  python scripts\\gameslot.py run --name narrow --minutes 40 -- "
              "python -m kalaga launch --preset rx7600-rdna-quality",
              file=sys.stderr)
        return 2
    if args.minutes <= 0:
        print("gameslot: --minutes must be greater than zero", file=sys.stderr)
        return 2
    queue = _queue_for(args)
    try:
        with queue.hold(
            args.name,
            args.minutes,
            command=" ".join(command),
            on_wait=announce_wait,
        ):
            print(
                f"gameslot: slot held by {args.name} (pid {os.getpid()}), "
                f"expected {args.minutes:g} min",
                file=sys.stderr,
                flush=True,
            )
            try:
                proc = subprocess.Popen(command)
            except OSError as exc:
                print(f"gameslot: could not start {command[0]}: {exc}", file=sys.stderr)
                return 127
            try:
                return proc.wait()
            except KeyboardInterrupt:
                try:
                    proc.terminate()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    proc.wait()
                print(
                    "\ngameslot: stopped (Ctrl+C); the command was ended and the "
                    "slot released",
                    file=sys.stderr,
                )
                return 130
    except KeyboardInterrupt:
        print("gameslot: stopped while waiting; left the queue", file=sys.stderr)
        return 130
    except TimeoutError as exc:
        print(f"gameslot: {exc}", file=sys.stderr)
        return 75
    except ValueError as exc:
        print(f"gameslot: {exc}", file=sys.stderr)
        return 2


def cmd_status(args) -> int:
    status = _queue_for(args).status()
    if args.json:
        print(json.dumps(
            {
                "holder": status.holder.to_dict() if status.holder else None,
                "queue": [entry.to_dict() for entry in status.queue],
                "unknown_victory_pids": status.unknown,
                "overdue": status.overdue,
                "now": status.now,
            },
            indent=2,
        ))
    else:
        print(format_status(status, me=os.getpid()))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gameslot.py",
        description="One game at a time: a fair, crash-safe queue for victory.exe.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="join the queue, wait, then run a command")
    run.add_argument("--name", required=True, help="who is testing, e.g. narrow-barriers")
    run.add_argument("--minutes", type=float, required=True,
                     help="how long the run is expected to take")
    run.add_argument("--dir", help="state folder (default: logs/gameslot)")
    run.add_argument("--poll", type=float, default=5.0,
                     help="seconds between queue checks (default 5)")
    run.add_argument("command", nargs=argparse.REMAINDER,
                     help="the command to run while holding the slot, after --")
    run.set_defaults(func=cmd_run)

    status = sub.add_parser("status", help="show the holder and the queue")
    status.add_argument("--dir", help="state folder (default: logs/gameslot)")
    status.add_argument("--json", action="store_true", help="machine-readable output")
    status.set_defaults(func=cmd_status, poll=5.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
