#!/usr/bin/env bash
# The card-buffer cap, A/B at the Chapter I boat, on the live-budget build
# (D:\VIctory-RDNA-livebuf, branch livebuf = kalaga-prs f87c33f + rdna 0148).
#
# The 4K arm is where the CPU is the wall: preparing ~115 ms against a card
# 73-75 % busy, and 49-52 ms of that is the snapshot copy of ~235 MB of title
# buffer copies that the 512 MB cap turned away from the card. The live
# policy sizes that cap at an eighth of the card's live budget (512-768 MB).
# `base` pins the old 512 MB over the policy; `live` leaves it to the policy.
#
#   python scripts/gameslot.py run --name cardbuf --minutes 45 -- bash scripts/measure-cardbuf.sh
#
# A B B A, the same build both sides; each launch ended 300 s after the first
# frame with 1000+ draws, the window read as [world+60 s, world+300 s].
cd /d/ZZ-box || exit 1
log=logs/measure-cardbuf.log
: > "$log"
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$log"; }

VICTORY_DATA=/d/ZZ-box/logs/pc-data-cardbuf
PRISTINE=/d/ZZ-box/logs/pc-data-leonida-h2h-pristine

summary() {
    python - "$1" <<'PY'
import json, sys
from pathlib import Path
p = Path("logs/h2h-results") / f"{sys.argv[1]}.json"
if not p.is_file():
    print("no result"); raise SystemExit
m = json.loads(p.read_text(encoding="utf-8"))
print(f"n={m.get('samples')} fps={m.get('fps_median')} ms={m.get('ms_median')} "
      f"prep={m.get('preparing_median')} busy={m.get('busy_median')} "
      f"vram={m.get('vram_used_mb')}/{m.get('vram_budget_mb')} "
      f"removed={m.get('device_removed')} secs={m.get('seconds')}")
PY
}

mkcfg() { # path, capture dir, base|live
    sed -e "s|@CAPTURE@|$2|" -e "s|@DATA@|D:/ZZ-box/logs/pc-data-cardbuf|" \
        -e 's|D:/VIctory-RDNA|D:/VIctory-RDNA-livebuf|' \
        scripts/rdna-config.h2h.template.toml > "$1"
    if [ "$3" = base ]; then
        sed -i 's|^\[launch.extra_env\]$|[launch.extra_env]\nVICTORY_CARD_BUFFERS_MB = "512"|' "$1"
    fi
    # The saved copy has not accepted the first-run notices, and at 30 fps the
    # template's sparse keys (25, 40, ...) can land on an animation and be
    # lost. Press Enter every 5 s through the notices and the account picker;
    # the template's 200 s-onward bursts stay for the boat's dialogs.
    python - "$1" <<'PY'
import sys
path = sys.argv[1]
lines = open(path).read().splitlines()
for i, line in enumerate(lines):
    if line.startswith("VICTORY_KEYS"):
        old = line.split('"')[1]
        tail = old[old.index("200-204"):]
        early = ",".join(f"{second}:Enter" for second in range(5, 185, 5))
        lines[i] = f'VICTORY_KEYS = "{early},{tail}"'
open(path, "w").write("\n".join(lines) + "\n")
PY
}

restore() { rm -rf "$VICTORY_DATA" && cp -r "$PRISTINE" "$VICTORY_DATA"; }

run_v() { # name config
    restore
    say "run $1 (victory, $2)"
    python scripts/h2h.py run --name "$1" --after-world 300 --timeout 900 -- \
        python -m kalaga launch --preset rx7600-rdna-quality --config "$2" \
        >> "$log" 2>&1
    say "run $1 exit $?: $(summary "$1")"
}

mkdir -p logs/h2h/caps-cb-base-1 logs/h2h/caps-cb-live-1 \
         logs/h2h/caps-cb-live-2 logs/h2h/caps-cb-base-2
mkcfg logs/rdna-config.cb-base-1.toml "D:/ZZ-box/logs/h2h/caps-cb-base-1" base
mkcfg logs/rdna-config.cb-live-1.toml "D:/ZZ-box/logs/h2h/caps-cb-live-1" live
mkcfg logs/rdna-config.cb-live-2.toml "D:/ZZ-box/logs/h2h/caps-cb-live-2" live
mkcfg logs/rdna-config.cb-base-2.toml "D:/ZZ-box/logs/h2h/caps-cb-base-2" base

say "measured A1/4: 512 MB cap"
run_v cb-base-1 logs/rdna-config.cb-base-1.toml
say "measured B1/4: live-budget cap"
run_v cb-live-1 logs/rdna-config.cb-live-1.toml
say "measured B2/4: live-budget cap"
run_v cb-live-2 logs/rdna-config.cb-live-2.toml
say "measured A2/4: 512 MB cap"
run_v cb-base-2 logs/rdna-config.cb-base-2.toml

say "done"
python scripts/h2h.py table 2>/dev/null | grep -E '^\| cb-' | tee -a "$log"
python scripts/h2h.py phases logs/h2h-cb-base-1.log logs/h2h-cb-live-1.log \
    logs/h2h-cb-live-2.log logs/h2h-cb-base-2.log | tee -a "$log"
