#!/usr/bin/env bash
# The second arm of the Leonida head-to-head: BOTH runtimes at a 2560x1440 output
# with the world drawn at 2560x1440, because the first booking showed the output
# size (not the render size) is what the 8 GB card runs out of.
#
#   python scripts/gameslot.py run --name leonida-h2h-1440 --minutes 30 -- bash scripts/measure-leonida-1440.sh
#
# Order A B B A: ours, Leonida, Leonida, ours; each ended 300 s after the first
# frame with 1000+ draws; the window read is [world+60 s, world+240 s].
# Ours is the same preset with VICTORY_OUTPUT/VICTORY_RENDER_SCALE overridden in
# its config copy; Leonida is `-Resolution 1440` (-Resolution holds the render
# height and the output at that height).
cd /d/ZZ-box || exit 1
log=logs/measure-leonida-1440.log
: > "$log"
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$log"; }

VICTORY_DATA=/d/ZZ-box/logs/pc-data-leonida-h2h
PRISTINE_V=/d/ZZ-box/logs/pc-data-leonida-h2h-pristine
PRISTINE_L=/d/Leonida-data/pristine

mkdir -p logs/h2h/caps-v-1440-1 logs/h2h/caps-v-1440-2

summary() {
    python - "$1" <<'PY'
import json, sys
from pathlib import Path
p = Path("logs/h2h-results") / f"{sys.argv[1]}.json"
if not p.is_file():
    print("no result"); raise SystemExit
m = json.loads(p.read_text(encoding="utf-8"))
print(f"n={m.get('samples')} fps={m.get('fps_median')} ms={m.get('ms_median')} "
      f"p99={m.get('ms_p99')} max={m.get('ms_max')} draws={m.get('draws_median')} "
      f"prep={m.get('preparing_median')} busy={m.get('busy_median')} "
      f"vram={m.get('vram_used_mb')}/{m.get('vram_budget_mb')} "
      f"removed={m.get('device_removed')} secs={m.get('seconds')}")
PY
}

mkcfg() { # path, capture dir
    sed -e "s|@CAPTURE@|$2|" -e "s|@DATA@|D:/ZZ-box/logs/pc-data-leonida-h2h|" \
        -e "s|^\[launch.extra_env\]$|[launch.extra_env]\nVICTORY_OUTPUT = \"2560x1440\"\nVICTORY_RENDER_SCALE = \"1.0\"|" \
        scripts/rdna-config.h2h.template.toml > "$1"
}
mkcfg logs/rdna-config.h2h-v1440-1.toml "D:/ZZ-box/logs/h2h/caps-v-1440-1"
mkcfg logs/rdna-config.h2h-v1440-2.toml "D:/ZZ-box/logs/h2h/caps-v-1440-2"

restore_v() { rm -rf "$VICTORY_DATA" && cp -r "$PRISTINE_V" "$VICTORY_DATA"; }
restore_l() { rm -rf /d/Leonida-data/data && cp -r "$PRISTINE_L" /d/Leonida-data/data; }

run_v() { # name config after-world
    restore_v
    say "run $1 (victory 1440p output, $2, ${3}s of world)"
    python scripts/h2h.py run --name "$1" --after-world "$3" --timeout 900 -- \
        python -m kalaga launch --preset rx7600-rdna-quality --config "$2" \
        >> "$log" 2>&1
    say "run $1 exit $?: $(summary "$1")"
}

run_l() { # name after-world
    restore_l
    say "run $1 (leonida 1440p native, ${2}s of world)"
    python scripts/h2h.py run --name "$1" --after-world "$2" --timeout 900 -- \
        powershell.exe -NoProfile -ExecutionPolicy Bypass \
        -File 'D:\Leonida-data\run-h2h.ps1' -Name "$1" -Resolution 1440 \
        >> "$log" 2>&1
    say "run $1 exit $?: $(summary "$1")"
}

say "measured A1/4: ours at 1440p"
run_v v1440-1 logs/rdna-config.h2h-v1440-1.toml 300
say "measured B1/4: leonida 1440p native"
run_l l1440-1 300
say "measured B2/4: leonida 1440p native"
run_l l1440-2 300
say "measured A2/4: ours at 1440p"
run_v v1440-2 logs/rdna-config.h2h-v1440-2.toml 300

for d in logs/h2h/caps-v-1440-*; do say "captures in $d: $(ls "$d"/*.png 2>/dev/null | wc -l) png"; done
say "done"
