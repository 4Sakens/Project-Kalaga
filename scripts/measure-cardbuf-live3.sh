#!/usr/bin/env bash
# One more live-policy arm at the boat, with a 180 s after-world window: the
# first booking got one live run (the other launch sat on the title's first-run
# notices) and two base runs. This repeats the live side; read it over
# [world+60 s, world+180 s] against the base runs' same window.
cd /d/ZZ-box || exit 1
log=logs/measure-cardbuf-live3.log
: > "$log"
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$log"; }

VICTORY_DATA=/d/ZZ-box/logs/pc-data-cardbuf
PRISTINE=/d/ZZ-box/logs/pc-data-leonida-h2h-pristine

mkcfg() { # path, capture dir; live policy (no VICTORY_CARD_BUFFERS_MB)
    sed -e "s|@CAPTURE@|$2|" -e "s|@DATA@|D:/ZZ-box/logs/pc-data-cardbuf|" \
        -e 's|D:/VIctory-RDNA|D:/VIctory-RDNA-livebuf|' \
        scripts/rdna-config.h2h.template.toml > "$1"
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

rm -rf "$VICTORY_DATA"
cp -r "$PRISTINE" "$VICTORY_DATA"
mkdir -p logs/h2h/caps-cb-live-3
mkcfg logs/rdna-config.cb-live-3.toml "D:/ZZ-box/logs/h2h/caps-cb-live-3"

say "run cb-live-3 (live policy, 180 s window)"
python scripts/h2h.py run --name cb-live-3 --after-world 180 --timeout 420 -- \
    python -m kalaga launch --preset rx7600-rdna-quality \
    --config logs/rdna-config.cb-live-3.toml >> "$log" 2>&1
say "run cb-live-3 exit $?"
python scripts/h2h.py read --window 120 logs/h2h-cb-live-3.log 2>/dev/null \
    | tee -a "$log" | tail -20
