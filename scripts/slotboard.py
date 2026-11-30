#!/usr/bin/env python
"""A live dashboard for the shared game slot: holder, queue, runs, agents.

    python scripts\\slotboard.py [--port 8765]

Serves one page on ``http://127.0.0.1:8765`` (loopback only, never ``0.0.0.0``)
that fetches ``/api/status`` every three seconds.  Standard library only; the
queue is read through :mod:`kalaga.gameslot`, so the state file format is never
reimplemented here and the queue itself is untouched.

What the page shows, in order: the holder (with a progress bar and OVERDUE past
twice its expected time), the waiting line with estimated starts, every
``victory.exe`` running right now (orange when the queue does not know it), the
last ten runs from ``logs/victory-*.log`` with their worktree and median world
fps, and the "Who is doing what" table from ``docs/agent-handoff.md``.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import statistics
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kalaga import gameslot  # noqa: E402  (after the path fix)

# The frame line the runtime writes: "6.7 fps, 149.3 ms/frame (...), 3676
# draws/frame, ...".  Draw counts under 1000 are the account picker, not the
# world; only world frames count for the fps figure.
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FRAME_RE = re.compile(
    r"(?P<fps>\d+(?:\.\d+)?)\s+fps,\s+"
    r"(?P<ms>\d+(?:\.\d+)?)\s+ms/frame.*?"
    r"(?P<draws>\d+)\s+draws/frame"
)

WORLD_DRAWS = 1000
FPS_WINDOW = 25
RECENT_RUNS = 10
LOG_TAIL_BYTES = 512 * 1024
LOG_HEAD_BYTES = 8 * 1024


# ---------------------------------------------------------------------------
# Frame lines and log summaries


def strip_ansi(text: str) -> str:
    """Remove the terminal colour codes the runtime's log filter writes."""

    return ANSI_RE.sub("", text)


def parse_frame_lines(text: str) -> list[tuple[float, int]]:
    """Every ``(fps, draws)`` frame line in *text*, ANSI codes stripped."""

    frames: list[tuple[float, int]] = []
    for line in strip_ansi(text).splitlines():
        match = FRAME_RE.search(line)
        if match is not None:
            frames.append((float(match.group("fps")), int(match.group("draws"))))
    return frames


def world_frames(frames: list[tuple[float, int]]) -> list[tuple[float, int]]:
    """The frames that reached the world: at least 1000 draws in the frame."""

    return [(fps, draws) for fps, draws in frames if draws >= WORLD_DRAWS]


def median_world_fps(frames: list[tuple[float, int]]) -> float | None:
    """Median fps of the last :data:`FPS_WINDOW` world frames, or ``None``.

    This is the project's measuring rule (docs/agent-handoff.md rule 6), so a
    run that never reached the world returns ``None`` instead of a title-screen
    number.
    """

    world = world_frames(frames)[-FPS_WINDOW:]
    if not world:
        return None
    return round(statistics.median(fps for fps, _draws in world), 2)


def parse_log_head(text: str) -> dict:
    """The start time and the ``# argv:`` build folder from a log's head."""

    started: float | None = None
    argv = ""
    build = ""
    for line in text.splitlines():
        if not line.startswith("#"):
            continue
        if started is None and line.startswith("# "):
            # "# 2026-11-29 19:51:12 victory"
            parts = line[2:].split()
            if len(parts) >= 2:
                try:
                    started = time.mktime(
                        time.strptime(" ".join(parts[:2]), "%Y-%m-%d %H:%M:%S")
                    )
                except ValueError:
                    started = None
        if line.startswith("# argv:"):
            argv = line[len("# argv:"):].strip()
            build = build_folder(argv)
    return {"started": started, "argv": argv, "build": build}


def build_folder(argv: str) -> str:
    """The worktree a build lives in, from its ``victory.exe`` path.

    ``D:\\VIctory-RDNA-texmem\\target\\<triple>\\diag\\victory.exe`` is the
    ``D:\\VIctory-RDNA-texmem`` worktree; anything else is the exe's folder.
    """

    text = argv.strip()
    if not text:
        return ""
    if text[0] in "\"'":
        end = text.find(text[0], 1)
        text = text[1:end] if end > 0 else text[1:]
    else:
        text = text.split(" ")[0]
    path = Path(text)
    parts = list(path.parts)
    lowered = [part.casefold() for part in parts]
    if "target" in lowered:
        return str(Path(*parts[: lowered.index("target")]))
    return str(path.parent) if path.parent != path else ""


def summarise_log(path: Path, *, mtime: float | None = None) -> dict:
    """The cheap facts about one run log: only its head and its tail are read."""

    path = Path(path)
    stat = path.stat()
    size = stat.st_size
    mtime = stat.st_mtime if mtime is None else mtime

    with open(path, "rb") as handle:
        head = handle.read(LOG_HEAD_BYTES).decode("utf-8", "replace")
        if size > LOG_TAIL_BYTES:
            handle.seek(size - LOG_TAIL_BYTES)
            tail_bytes = handle.read()
            newline = tail_bytes.find(b"\n")
            tail_bytes = tail_bytes[newline + 1:] if newline >= 0 else tail_bytes
        else:
            tail_bytes = b""
        if not tail_bytes:
            handle.seek(0)
            tail_bytes = handle.read()
    tail = tail_bytes.decode("utf-8", "replace")

    head_facts = parse_log_head(head)
    frames = parse_frame_lines(tail)
    world = world_frames(frames)
    started = head_facts["started"]
    duration = max(0.0, mtime - started) if started else None
    return {
        "log": path.name,
        "path": str(path),
        "started": started,
        "duration_seconds": duration,
        "worktree": Path(head_facts["build"]).name if head_facts["build"] else "",
        "worktree_path": head_facts["build"],
        "argv": head_facts["argv"],
        "fps": median_world_fps(frames),
        "draws": world[-1][1] if world else None,
        "frames": len(world),
        "reached_world": bool(world),
    }


class LogCache:
    """Log summaries keyed by file size and mtime, so refreshes stay cheap."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[int, int, dict]] = {}

    def summary(self, path: Path) -> dict:
        path = Path(path)
        stat = path.stat()
        key = str(path)
        with self._lock:
            cached = self._items.get(key)
        if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2]
        data = summarise_log(path, mtime=stat.st_mtime)
        with self._lock:
            self._items[key] = (stat.st_size, stat.st_mtime_ns, data)
        return data


# ---------------------------------------------------------------------------
# The running victory.exe processes


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]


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


_TH32CS_SNAPPROCESS = 0x00000002
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    kernel32.Process32FirstW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)
    ]
    kernel32.Process32NextW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)
    ]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME),
    ]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


def parent_map() -> dict[int, int]:
    """Every process's parent, from one toolhelp snapshot (Windows only)."""

    if os.name != "nt":
        return {}
    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return {}
    parents: dict[int, int] = {}
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return parents


def process_details(pid: int) -> dict:
    """The exe path and start time of *pid* (empty on failure or off Windows)."""

    details = {"pid": int(pid), "exe": "", "started": None}
    if os.name != "nt":
        return details
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return details
    try:
        size = ctypes.c_uint32(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            details["exe"] = buffer.value
        created = _FILETIME()
        exited = _FILETIME()
        kernel = _FILETIME()
        user = _FILETIME()
        if kernel32.GetProcessTimes(
            handle, ctypes.byref(created), ctypes.byref(exited),
            ctypes.byref(kernel), ctypes.byref(user),
        ):
            ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
            if ticks:
                details["started"] = ticks / 10_000_000 - 11_644_473_600
    finally:
        kernel32.CloseHandle(handle)
    return details


def outside_the_queue(pid: int, holder_pid: int | None, parents: dict[int, int]) -> bool:
    """Whether a running ``victory.exe`` is not the holder's own run.

    With no holder every game is outside the queue (the queue's own rule).  With
    a holder, the parent chain decides: reaching the holder makes it that run's;
    a chain of live processes that never reaches the holder makes it someone
    else's (a translate job, an older script); a chain that breaks because a
    wrapper exited is treated as the holder's, since nothing can be proven.
    """

    if holder_pid is None:
        return True
    if not parents:
        return False  # no snapshot to argue from: trust the queue's holder
    seen: set[int] = set()
    current = int(pid)
    while current and current not in seen:
        if current == int(holder_pid):
            return False
        seen.add(current)
        if current not in parents:
            return False  # a dead wrapper: cannot be attributed either way
        current = parents[current]
    return True


def victory_processes(
    pids: list[int] | None = None,
    parents: dict[int, int] | None = None,
    holder_pid: int | None = None,
) -> list[dict]:
    """Every running ``victory.exe``: pid, start, build folder, queued or not.

    A process counts as the queue's own when the holder (the ``gameslot.py run``
    process) is its ancestor.  Anything else is "running outside the queue" and
    is flagged; the queue itself reports such a game only while it has no
    holder, so this walks the parent chain instead.
    """

    if pids is None:
        pids = gameslot.running_victory_pids()
    if not pids:
        return []
    if parents is None:
        parents = parent_map()
    found: list[dict] = []
    for pid in pids:
        details = process_details(pid)
        exe = details["exe"]
        found.append({
            "pid": int(pid),
            "started": details["started"],
            "exe": exe,
            "build": Path(build_folder(exe)).name if exe else "",
            "build_path": build_folder(exe) if exe else "",
            "outside": outside_the_queue(pid, holder_pid, parents),
        })
    return found


# ---------------------------------------------------------------------------
# The queue's estimate and the handoff table


def estimate_starts(now: float, holder_remaining: float, entries) -> list[float]:
    """When each waiting entry may start: the expected minutes ahead, summed.

    The holder's remaining expected time comes first (never negative), then
    each waiting entry's expected minutes in queue order.
    """

    cursor = now + max(0.0, float(holder_remaining or 0.0))
    starts: list[float] = []
    for entry in entries:
        starts.append(cursor)
        cursor += max(0.0, float(getattr(entry, "minutes", 0.0))) * 60.0
    return starts


def shorten(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


def parse_agents(text: str) -> list[dict]:
    """The "Who is doing what" rows, tolerant of wrapped and broken rows."""

    rows: list[dict] = []
    buffer: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if buffer is None:
            if stripped.startswith("|"):
                buffer = stripped
        elif stripped:
            buffer = buffer + " " + stripped
        if buffer is None or not buffer.endswith("|"):
            continue
        cells = [cell.strip() for cell in buffer.strip("|").split("|")]
        buffer = None
        if len(cells) < 5:
            continue
        if all(set(cell) <= set("-: ") for cell in cells if cell):
            continue  # the |---|---| separator
        if cells[0].casefold() == "agent":
            continue  # the header row
        notes = " | ".join(cells[5:]) if len(cells) > 5 else ""
        rows.append({
            "agent": cells[0],
            "topic": cells[1],
            "status": cells[2],
            "started": cells[3],
            "updated": cells[4],
            "notes": notes,
            "topic_short": shorten(cells[1], 90),
            "status_short": shorten(cells[2], 170),
        })
    return rows


# ---------------------------------------------------------------------------
# The board


class Board:
    """Everything the page shows, read fresh (logs cached by size and mtime)."""

    def __init__(
        self,
        state_dir: str | Path | None = None,
        log_dir: str | Path | None = None,
        handoff: str | Path | None = None,
        *,
        clock=None,
        victory_pids=None,
        victory_procs=None,
    ) -> None:
        self.state_dir = (
            Path(state_dir) if state_dir is not None else gameslot.default_state_dir()
        )
        repo = gameslot.main_checkout(Path(__file__).resolve().parents[1])
        self.log_dir = Path(log_dir) if log_dir is not None else repo / "logs"
        self.handoff = (
            Path(handoff) if handoff is not None
            else self.log_dir.parent / "docs" / "agent-handoff.md"
        )
        self.clock = clock or time.time
        self._victory_pids = victory_pids or gameslot.running_victory_pids
        self._victory_procs = victory_procs
        self.cache = LogCache()

    def status(self) -> dict:
        now = self.clock()
        errors: list[str] = []
        holder: dict | None = None
        queue_rows: list[dict] = []
        processes: list[dict] = []
        pids: list[int] = []

        try:
            pids = list(self._victory_pids())
        except Exception as exc:  # a probe must never take the page down
            errors.append(f"victory.exe probe: {exc}")

        try:
            state = gameslot.Queue(
                self.state_dir,
                clock=self.clock,
                victory_pids=lambda: list(pids),
                lock_timeout=15.0,
            ).status()
        except Exception as exc:
            errors.append(f"queue: {exc}")
            state = None

        holder_pid: int | None = None
        if state is not None:
            if state.holder is not None:
                entry = state.holder
                started = entry.started or entry.joined or now
                expected = max(0.0, float(entry.minutes)) * 60.0
                elapsed = max(0.0, now - started)
                holder_pid = entry.pid
                holder = {
                    "name": entry.name,
                    "pid": entry.pid,
                    "started": started,
                    "expected_end": started + expected,
                    "minutes": entry.minutes,
                    "elapsed_seconds": elapsed,
                    "expected_seconds": expected,
                    "progress": min(1.0, elapsed / expected) if expected else 0.0,
                    "overdue": bool(state.overdue),
                    "command": entry.command,
                }
            remaining = (
                max(0.0, holder["expected_end"] - now) if holder is not None else 0.0
            )
            starts = estimate_starts(now, remaining, state.queue)
            for position, (entry, start) in enumerate(zip(state.queue, starts), 1):
                queue_rows.append({
                    "position": position,
                    "name": entry.name,
                    "pid": entry.pid,
                    "joined": entry.joined,
                    "minutes": entry.minutes,
                    "estimated_start": start,
                })

        try:
            if self._victory_procs is not None:
                processes = self._victory_procs(pids, holder_pid)
            else:
                processes = victory_processes(pids, holder_pid=holder_pid)
        except Exception as exc:
            errors.append(f"victory.exe details: {exc}")

        runs: list[dict] = []
        try:
            files = sorted(
                self.log_dir.glob("victory-*.log"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )[:RECENT_RUNS]
            runs = [self.cache.summary(path) for path in files]
        except Exception as exc:
            errors.append(f"logs: {exc}")

        agents: list[dict] = []
        try:
            agents = parse_agents(self.handoff.read_text(encoding="utf-8", errors="replace"))
        except FileNotFoundError:
            pass
        except Exception as exc:
            errors.append(f"handoff: {exc}")

        return {
            "generated": now,
            "state_dir": str(self.state_dir),
            "log_dir": str(self.log_dir),
            "holder": holder,
            "queue": queue_rows,
            "processes": processes,
            "runs": runs,
            "agents": agents,
            "errors": errors,
        }


# ---------------------------------------------------------------------------
# HTTP


class Handler(BaseHTTPRequestHandler):
    board: Board

    server_version = "KalagaSlotBoard/1.0"

    def do_GET(self) -> None:  # noqa: N802 (http.server's spelling)
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        elif path == "/api/status":
            try:
                body = json.dumps(self.board.status(), allow_nan=False)
            except Exception as exc:  # still answer with valid JSON
                body = json.dumps({"errors": [f"status: {exc}"], "generated": time.time()})
            self._send(200, "application/json; charset=utf-8", body.encode("utf-8"))
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found\n")

    def do_HEAD(self) -> None:  # noqa: N802
        self._send(200, "text/html; charset=utf-8", b"", write=False)

    def _send(self, code: int, kind: str, body: bytes, *, write: bool = True) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if write:
            self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass  # the page polls every 3 s; do not fill the console


class BoardServer(ThreadingHTTPServer):
    """Threaded HTTP on loopback.

    ``SO_REUSEADDR`` on Windows lets a second process bind the same port and
    silently take some of the connections, so a second board would answer with
    stale code instead of failing.  There it stays off and a busy port is a
    clear error.
    """

    daemon_threads = True
    allow_reuse_address = os.name != "nt"


def make_server(port: int, board: Board, host: str = "127.0.0.1") -> BoardServer:
    """A loopback-only server for *board* (port 0 picks a free one)."""

    handler = type("BoundHandler", (Handler,), {"board": board})
    return BoardServer((host, port), handler)


def serve(port: int, board: Board) -> tuple[BoardServer, threading.Thread]:
    """Start the server on a background thread (used by the tests)."""

    server = make_server(port, board)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


# ---------------------------------------------------------------------------
# The page


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kalaga slot board</title>
<style>
  :root {
    --bg: #0d1117; --panel: #161b22; --panel2: #1c2430; --line: #30363d;
    --text: #e6edf3; --muted: #8b949e; --accent: #58a6ff;
    --green: #3fb950; --orange: #d29922; --red: #f85149;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.45 "Segoe UI", system-ui, -apple-system, sans-serif;
  }
  header {
    position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap;
    align-items: center; justify-content: space-between; gap: 10px;
    padding: 14px 24px; background: rgba(13, 17, 23, .92);
    border-bottom: 1px solid var(--line); backdrop-filter: blur(6px);
  }
  .brand { font-size: 17px; font-weight: 600; letter-spacing: .2px; }
  .brand .dot {
    display: inline-block; width: 9px; height: 9px; margin-right: 9px;
    border-radius: 50%; background: var(--green); vertical-align: 1px;
  }
  .meta { display: flex; align-items: center; gap: 12px; color: var(--muted); }
  .pill {
    padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
    letter-spacing: .4px; border: 1px solid var(--line); color: var(--muted);
  }
  .pill.busy { color: var(--accent); border-color: #1f6feb; background: #0d2a4d; }
  .pill.free { color: var(--green); border-color: #238636; background: #0f2d1b; }
  .pill.overdue { color: #fff; border-color: var(--red); background: #6e1a17; }
  main { max-width: 1120px; margin: 0 auto; padding: 20px 24px 60px; }
  section { margin-bottom: 26px; }
  h2 {
    margin: 0 0 10px; font-size: 13px; font-weight: 600; text-transform: uppercase;
    letter-spacing: .9px; color: var(--muted);
  }
  .count { color: var(--text); }
  .card {
    background: var(--panel); border: 1px solid var(--line); border-radius: 10px;
    padding: 18px 20px;
  }
  .holder-top { display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px; }
  .holder-name { font-size: 22px; font-weight: 650; }
  .pid { color: var(--muted); font-variant-numeric: tabular-nums; }
  .badge {
    padding: 2px 9px; border-radius: 6px; font-size: 12px; font-weight: 600;
    border: 1px solid var(--line); color: var(--muted);
  }
  .badge.overdue { color: #fff; background: #8b1d18; border-color: var(--red); }
  .badge.warn { color: #1b1300; background: var(--orange); border-color: #b8860b; }
  .badge.ok { color: var(--green); border-color: #238636; }
  .facts {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px 22px; margin-top: 16px;
  }
  .fact .k { font-size: 11px; text-transform: uppercase; letter-spacing: .7px; color: var(--muted); }
  .fact .v { font-size: 15px; font-variant-numeric: tabular-nums; }
  .bar { height: 10px; margin-top: 16px; border-radius: 999px; background: #21262d; overflow: hidden; }
  .bar > i { display: block; height: 100%; border-radius: 999px; background: var(--accent); transition: width .6s ease; }
  .bar.overdue > i { background: var(--red); }
  .sub { margin-top: 8px; color: var(--muted); font-size: 12px; }
  .cmd { margin-top: 8px; color: var(--muted); font: 12px/1.4 Consolas, monospace; overflow-wrap: anywhere; }
  table { width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; overflow: hidden; }
  th, td { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-size: 11px; text-transform: uppercase; letter-spacing: .7px; color: var(--muted); background: var(--panel2); }
  tr:last-child td { border-bottom: 0; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .empty { padding: 16px 20px; border: 1px dashed var(--line); border-radius: 10px; color: var(--muted); }
  .muted { color: var(--muted); }
  .small { font-size: 12px; }
  .fps { font-weight: 650; }
  .outside { color: var(--orange); font-weight: 600; }
  .errors { border: 1px solid #6e1a17; background: #2b1210; color: #ffb4ad; padding: 10px 14px; border-radius: 8px; margin-bottom: 20px; font-size: 12px; }
  .errors ul { margin: 0; padding-left: 18px; }
  a { color: var(--accent); text-decoration: none; }
  @media (max-width: 640px) { th, td { padding: 7px 8px; } .hide-sm { display: none; } }
</style>
</head>
<body>
<header>
  <div class="brand"><span class="dot" id="dot"></span>Kalaga slot board</div>
  <div class="meta">
    <span class="pill" id="pill">&hellip;</span>
    <span class="small" id="stamp">loading&hellip;</span>
  </div>
</header>
<main>
  <div id="errors"></div>
  <section id="holder-section"><h2>Holder</h2><div id="holder"></div></section>
  <section><h2>Queue <span class="count" id="queue-count"></span></h2><div id="queue"></div></section>
  <section><h2>victory.exe now</h2><div id="procs"></div></section>
  <section><h2>Recent runs</h2><div id="runs"></div></section>
  <section><h2>Who is doing what</h2><div id="agents"></div></section>
</main>
<script>
const REFRESH_MS = 3000;
const $ = (id) => document.getElementById(id);
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (c) => ESC[c]);

function clock(ts) {
  if (!ts) return "\u2013";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
function when(ts) {
  if (!ts) return "\u2013";
  const d = new Date(ts * 1000);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function minutes(seconds) {
  if (seconds == null) return "\u2013";
  const m = Math.max(0, Math.round(seconds / 60));
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  return h + " h " + String(m % 60).padStart(2, "0") + " min";
}
function ago(ts, now) {
  if (!ts) return "";
  const seconds = Math.round(ts - (now || Date.now() / 1000));
  if (seconds <= 0) return "now";
  if (seconds < 90) return "in " + seconds + " s";
  return "in " + minutes(seconds);
}

function renderErrors(d) {
  const errors = d.errors || [];
  $("errors").innerHTML = errors.length
    ? '<div class="errors"><strong>Some data could not be read</strong><ul>' +
      errors.map((e) => "<li>" + esc(e) + "</li>").join("") + "</ul></div>"
    : "";
}

function renderHolder(d) {
  const h = d.holder;
  if (!h) {
    $("holder").innerHTML =
      '<div class="card"><div class="holder-top"><span class="holder-name">Slot free</span>' +
      '<span class="badge ok">free</span></div>' +
      '<div class="sub">' +
      (d.queue.length ? esc(d.queue.length) + " waiting to start" : "Nobody is waiting.") +
      "</div></div>";
    return;
  }
  const pct = Math.min(100, Math.round((h.progress || 0) * 100));
  const over = h.overdue;
  const badge = over
    ? '<span class="badge overdue">OVERDUE</span>'
    : '<span class="badge ok">running</span>';
  $("holder").innerHTML =
    '<div class="card">' +
    '<div class="holder-top"><span class="holder-name">' + esc(h.name) + "</span>" +
    '<span class="pid">pid ' + esc(h.pid) + "</span>" + badge + "</div>" +
    '<div class="facts">' +
    '<div class="fact"><div class="k">Started</div><div class="v">' + clock(h.started) + "</div></div>" +
    '<div class="fact"><div class="k">Expected end</div><div class="v">' + clock(h.expected_end) + "</div></div>" +
    '<div class="fact"><div class="k">In / expected</div><div class="v">' +
      minutes(h.elapsed_seconds) + " / " + esc(h.minutes) + " min</div></div>" +
    '<div class="fact"><div class="k">Elapsed</div><div class="v">' + pct + " %</div></div>" +
    "</div>" +
    '<div class="bar' + (over ? " overdue" : "") + '"><i style="width:' + pct + '%"></i></div>' +
    (over ? '<div class="sub outside">Past twice the expected time &mdash; reported, never killed.</div>' : "") +
    (h.command ? '<div class="cmd">' + esc(h.command) + "</div>" : "") +
    "</div>";
}

function renderQueue(d) {
  $("queue-count").textContent = d.queue.length ? "(" + d.queue.length + ")" : "";
  if (!d.queue.length) {
    $("queue").innerHTML = '<div class="empty">The waiting line is empty.</div>';
    return;
  }
  const rows = d.queue.map((e) =>
    "<tr><td class='num'>" + esc(e.position) + "</td><td><strong>" + esc(e.name) + "</strong></td>" +
    "<td class='num muted'>" + esc(e.pid) + "</td>" +
    "<td class='num muted'>" + clock(e.joined) + "</td>" +
    "<td class='num'>" + esc(e.minutes) + " min</td>" +
    "<td class='num'>" + clock(e.estimated_start) +
    " <span class='muted small'>" + ago(e.estimated_start, d.generated) + "</span></td></tr>"
  ).join("");
  $("queue").innerHTML =
    "<table><thead><tr><th class='num'>#</th><th>Name</th><th class='num'>pid</th>" +
    "<th class='num'>Joined</th><th class='num'>Expects</th><th class='num'>Estimated start</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table>";
}

function renderProcs(d) {
  if (!d.processes.length) {
    $("procs").innerHTML = '<div class="empty">No victory.exe is running.</div>';
    return;
  }
  const rows = d.processes.map((p) => {
    const state = p.outside
      ? "<span class='outside'>running outside the queue</span>"
      : "<span class='badge ok'>queued run</span>";
    return "<tr><td class='num'>" + esc(p.pid) + "</td>" +
      "<td class='num'>" + clock(p.started) + "</td>" +
      "<td>" + (p.build ? "<strong>" + esc(p.build) + "</strong>" : "<span class='muted'>unknown</span>") +
      (p.build_path ? "<div class='muted small'>" + esc(p.build_path) + "</div>" : "") + "</td>" +
      "<td>" + state + "</td></tr>";
  }).join("");
  $("procs").innerHTML =
    "<table><thead><tr><th class='num'>pid</th><th class='num'>Started</th><th>Build folder</th>" +
    "<th>State</th></tr></thead><tbody>" + rows + "</tbody></table>";
}

function renderRuns(d) {
  if (!d.runs.length) {
    $("runs").innerHTML = '<div class="empty">No logs/victory-*.log yet.</div>';
    return;
  }
  const rows = d.runs.map((r) => {
    const fps = r.reached_world
      ? "<span class='fps'>" + esc(Number(r.fps).toFixed(2)) + "</span> fps"
      : "<span class='muted'>never reached the world</span>";
    return "<tr><td>" + when(r.started) + "</td>" +
      "<td>" + (r.worktree ? "<strong>" + esc(r.worktree) + "</strong>" : "<span class='muted'>&ndash;</span>") +
      (r.worktree_path ? "<div class='muted small'>" + esc(r.worktree_path) + "</div>" : "") + "</td>" +
      "<td class='num'>" + minutes(r.duration_seconds) + "</td>" +
      "<td class='num'>" + fps + "</td>" +
      "<td class='num muted'>" + (r.draws == null ? "&ndash;" : esc(r.draws)) + "</td>" +
      "<td class='muted small hide-sm'>" + esc(r.log) + "</td></tr>";
  }).join("");
  $("runs").innerHTML =
    "<table><thead><tr><th>Time</th><th>Worktree</th><th class='num'>Duration</th>" +
    "<th class='num'>Median fps</th><th class='num'>Draws</th><th class='hide-sm'>Log</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table>";
}

function renderAgents(d) {
  if (!d.agents.length) {
    $("agents").innerHTML = '<div class="empty">docs/agent-handoff.md has no table yet.</div>';
    return;
  }
  const rows = d.agents.map((a) =>
    "<tr><td><strong>" + esc(a.agent) + "</strong></td>" +
    "<td title='" + esc(a.topic) + "'>" + esc(a.topic_short) + "</td>" +
    "<td title='" + esc(a.status) + "'>" + esc(a.status_short) + "</td>" +
    "<td class='num muted small'>" + esc(a.updated) + "</td></tr>"
  ).join("");
  $("agents").innerHTML =
    "<table><thead><tr><th>Agent</th><th>Topic</th><th>Status</th><th class='num'>Updated</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table>";
}

function render(d) {
  renderErrors(d);
  renderHolder(d);
  renderQueue(d);
  renderProcs(d);
  renderRuns(d);
  renderAgents(d);

  const pill = $("pill");
  const outside = (d.processes || []).some((p) => p.outside);
  if (d.holder && d.holder.overdue) {
    pill.textContent = "OVERDUE";
    pill.className = "pill overdue";
  } else if (d.holder) {
    pill.textContent = "BUSY";
    pill.className = "pill busy";
  } else if (outside) {
    pill.textContent = "OUTSIDE THE QUEUE";
    pill.className = "pill overdue";
  } else {
    pill.textContent = "FREE";
    pill.className = "pill free";
  }
  $("dot").style.background = d.holder
    ? (d.holder.overdue ? "var(--red)" : "var(--accent)")
    : "var(--green)";
  $("stamp").textContent = "updated " + clock(d.generated);
}

async function refresh() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    render(await response.json());
    document.body.style.opacity = "1";
  } catch (err) {
    $("stamp").textContent = "offline: " + err.message;
    document.body.style.opacity = ".55";
  }
}

refresh();
setInterval(refresh, REFRESH_MS);
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Command line


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slotboard.py",
        description="A live, read-only dashboard for the shared game slot.",
    )
    parser.add_argument("--port", type=int, default=8765,
                        help="port on 127.0.0.1 (default 8765)")
    parser.add_argument("--state-dir", help="game-slot state folder (default: logs/gameslot)")
    parser.add_argument("--log-dir", help="folder with victory-*.log (default: logs)")
    parser.add_argument("--handoff", help="agent-handoff.md (default: docs/agent-handoff.md)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    board = Board(args.state_dir, args.log_dir, args.handoff)
    try:
        server = make_server(args.port, board)
    except OSError as exc:
        print(f"slotboard: cannot listen on 127.0.0.1:{args.port}: {exc}",
              file=sys.stderr)
        return 1
    print(f"slotboard: http://127.0.0.1:{server.server_port}  "
          f"(queue {board.state_dir}, logs {board.log_dir})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
