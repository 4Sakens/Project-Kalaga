#!/usr/bin/env python3
"""What PortWatch tracks that this project has not read yet.

    python scripts/portwatch.py                      # fetch the live tracker
    python scripts/portwatch.py --file tracker.json  # a saved copy
    python scripts/portwatch.py --amd --live         # AMD only, check each repo answers

Reads PortWatch's tracker (``portwatch-vi.xyz/data/tracker.json``) and lists
its efforts and the scout's candidates with, for each repository:

- its GPU and the tracker's own summary or description;
- whether it is **known** here: named in ``kalaga/candidates.py``, a
  ``patches/*/UPSTREAM.toml`` or any doc under ``docs/`` and ``patches/``;
- with ``--live``, whether ``git ls-remote`` still answers for it (a
  repository taken down, made private or deleted asks for a login).

It also lists what the tracker records as taken down (``nukedBuilds``) and the
DMCA notices it has read, so a run shows at once which upstreams are gone.

Nothing here is a measurement: every figure is the tracker's or the owner's.
Report only; the exit code is 0 unless the tracker cannot be read at all.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://portwatch-vi.xyz/data/tracker.json"
# The host's card, not the console's: every project says "RDNA2" for the
# Series GPU it translates from, so only RDNA 3/4 count as a host word.
AMD_WORDS = re.compile(r"\b(amd|radeon|rdna\s?[34]|rx\s?[5-9]\d{3}(\s?xt)?)\b", re.I)


@dataclass
class Entry:
    repo: str
    kind: str  # "effort/tracked", "effort/watchlist", "candidate"
    gpu: str
    pushed: str
    text: str
    known: bool = False
    live: bool | None = None

    @property
    def amd(self) -> bool:
        return "AMD" in self.gpu.split("/") or bool(AMD_WORDS.search(self.text))


def load(file: str | None = None, url: str = URL) -> dict:
    if file:
        return json.loads(Path(file).read_text(encoding="utf-8"))
    request = urllib.request.Request(url, headers={"User-Agent": "kalaga-portwatch"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def entries(tracker: dict) -> list[Entry]:
    """Every effort and candidate with a repository, once each (efforts win)."""
    seen: dict[str, Entry] = {}
    for effort in tracker.get("efforts") or []:
        repo = effort.get("repo")
        if not repo or repo.lower() in seen:
            continue
        stats = effort.get("stats") or {}
        seen[repo.lower()] = Entry(
            repo=repo,
            kind=f"effort/{effort.get('tier') or '?'}",
            gpu="/".join(effort.get("gpu") or []),
            pushed=str(stats.get("pushedAt") or "")[:10],
            text=" ".join(str(effort.get(k) or "") for k in ("summary", "target")).strip(),
        )
    for candidate in tracker.get("candidates") or []:
        repo = candidate.get("repo")
        if not repo or repo.lower() in seen:
            continue
        seen[repo.lower()] = Entry(
            repo=repo,
            kind="candidate",
            gpu="",
            pushed=str(candidate.get("pushedAt") or "")[:10],
            text=str(candidate.get("description") or "").strip(),
        )
    return list(seen.values())


def known_names(root: Path = ROOT) -> str:
    """Everything this repository has written about other repositories, lowered."""
    parts: list[str] = []
    for pattern in ("docs/**/*.md", "patches/*.md", "patches/*/UPSTREAM.toml", "kalaga/candidates.py",
                    "README.md"):
        for path in root.glob(pattern):
            try:
                parts.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    return "\n".join(parts).lower()


def mark_known(items: list[Entry], text: str) -> None:
    """Known: named as a whole (``foo/bar`` is not ``foo/barbaz``)."""
    for item in items:
        name = re.escape(item.repo.lower())
        item.known = re.search(rf"(?<![\w.-]){name}(?![\w-]|\.\w)", text) is not None


def answers(repo: str, timeout: int = 40) -> bool:
    """Whether ``git ls-remote`` answers for the GitHub repository, without a login."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "echo"}
    try:
        done = subprocess.run(
            ["git", "ls-remote", "--exit-code", f"https://github.com/{repo}", "HEAD"],
            capture_output=True, timeout=timeout, env=env, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def check_live(items: list[Entry], probe=answers, workers: int = 8) -> None:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item, live in zip(items, pool.map(lambda e: probe(e.repo), items)):
            item.live = live


def _cell(text: str, most: int = 110) -> str:
    text = " ".join(text.split()).replace("|", "/")
    return text if len(text) <= most else text[: most - 1] + "…"


def markdown(tracker: dict, items: list[Entry]) -> str:
    out = [f"## PortWatch (tracker updated {tracker.get('updated', '?')})", ""]
    new = [e for e in items if not e.known]
    out.append(f"{len(items)} repositories listed, {len(new)} not yet named in this repository.")
    out.append("")
    live_col = any(e.live is not None for e in items)
    head = "| Repository | Kind | GPU | Pushed |" + (" Answers |" if live_col else "") + " Known | What the tracker says |"
    out += [head, "|" + "---|" * (head.count("|") - 1)]
    order = sorted(items, key=lambda e: (e.known, not e.amd, e.kind != "effort/tracked", e.repo.lower()))
    for e in order:
        live = "" if not live_col else (" yes |" if e.live else " **no** |" if e.live is False else " ? |")
        out.append(
            f"| {e.repo} | {e.kind} | {e.gpu or '-'} | {e.pushed or '-'} |{live}"
            f" {'yes' if e.known else '**new**'} | {_cell(e.text)} |"
        )
    nuked = tracker.get("nukedBuilds") or []
    if nuked:
        out += ["", "### Taken down (the tracker's record)", ""]
        for n in nuked:
            out.append(f"- {n.get('repo') or n.get('name')}: {n.get('cause', '?')} on {str(n.get('at', '?'))[:10]}")
    dmca = [d for d in tracker.get("dmca") or [] if d.get("gta6")]
    if dmca:
        out += ["", "### DMCA notices naming the game", ""]
        for d in dmca:
            tracked = ", ".join(d.get("tracked") or []) or "untracked repositories"
            out.append(f"- {d.get('date')}: {d.get('repoCount')} repositories ({tracked}) — {d.get('url')}")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", help="a saved tracker.json instead of the live one")
    parser.add_argument("--url", default=URL)
    parser.add_argument("--amd", action="store_true", help="only repositories for AMD cards")
    parser.add_argument("--new", action="store_true", help="only repositories not named here yet")
    parser.add_argument("--live", action="store_true", help="check that each repository still answers")
    parser.add_argument("--out", help="also write the markdown to this file")
    args = parser.parse_args(argv)
    try:
        tracker = load(args.file, args.url)
    except (OSError, ValueError) as exc:
        print(f"PortWatch tracker could not be read: {exc}", file=sys.stderr)
        return 1
    items = entries(tracker)
    mark_known(items, known_names())
    if args.amd:
        items = [e for e in items if e.amd]
    if args.new:
        items = [e for e in items if not e.known]
    if args.live:
        check_live(items)
    text = markdown(tracker, items)
    sys.stdout.write(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
