#!/usr/bin/env python
"""Shared game-slot queue (see ``kalaga/gameslot.py``).

    python scripts\\gameslot.py run --name <agent-topic> --minutes <expected> -- <command...>
    python scripts\\gameslot.py status
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kalaga.gameslot import main  # noqa: E402  (after the path fix)

if __name__ == "__main__":
    raise SystemExit(main())
