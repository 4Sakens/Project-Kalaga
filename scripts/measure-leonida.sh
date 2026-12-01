#!/usr/bin/env bash
# The Leonida head-to-head, in ONE game-slot booking (the queue makes the PC
# ours, so no other chat launches or builds beside the runs):
#
#   python scripts/gameslot.py run --name leonida-h2h --minutes 70 -- bash scripts/measure-leonida.sh
#
# What it does, in order:
#   1. builds D:\Leonida's d3d12 runtime (leonida.exe) with the GNU toolchain
#      this PC has (no MSVC Build Tools) and the diag profile its launcher uses;
#   2. translates the title's shaders for it, once, into its own cache;
#   3. warm-up launches: one per runtime, not measured (pipelines, driver cache);
#   4. six measured launches, interleaved ld lm v lm ld v so drift hits both:
#        ld = Leonida, its default Series X: 2560x1440 output, dynamic 1080-1440
#        lm = Leonida matched to our preset: 3840x2160 output, render scale 0.667
#             (2573x1447, the same numbers as VICTORY_OUTPUT/VICTORY_RENDER_SCALE)
#        v  = VIctory-RDNA, rx7600-rdna-quality: 3840x2160 at 0.67 = 2573x1447
#      each ended 300 s after the first frame with 1000+ draws; the window read
#      is [world+60 s, world+240 s] by scripts/h2h.py (48 reports of ~5 s).
#      If lm's first run never reaches the world (its launcher has no single
#      switch for 4K at 2/3), the second Leonida run falls back to 1440p native
#      instead of adding a launch: the pair then compares render pixels, not
#      output size, and the document says so.
# Every launch gets its own copy of the save (the title rewrites autosaves),
# its own log and its own frame captures. Nothing of the game is written to a
# repository.
cd /d/ZZ-box || exit 1
log=logs/measure-leonida.log
: > "$log"
say() { echo "$(date +%H:%M:%S) $*" | tee -a "$log"; }

export PATH="/c/Users/Light/.cargo/bin:/d/projectz-deps/mingw64/bin:$PATH"
GAME='D:\GTA 6\GTA6.Xbox.v1.0.2.1-CYBERLEEK'
LD=/d/Leonida/d3d12
LEXE=$LD/target/x86_64-pc-windows-gnu/diag/leonida.exe
LEONIDA_DATA='D:\Leonida-data'
VICTORY_DATA=/d/ZZ-box/logs/pc-data-leonida-h2h
PRISTINE_V=/d/ZZ-box/logs/pc-data-leonida-h2h-pristine
PRISTINE_L=/d/Leonida-data/pristine

mkdir -p logs/h2h logs/h2h-results logs/h2h/caps-v-quality-1 logs/h2h/caps-v-quality-2
[ -d "$PRISTINE_V" ] || cp -r "$VICTORY_DATA" "$PRISTINE_V"
[ -d "$PRISTINE_L" ] || cp -r /d/Leonida-data/data "$PRISTINE_L"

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

# ---------------------------------------------------------------- 1. build
say "leonida build check: $LEXE"
if [ ! -f "$LEXE" ]; then
    say "building leonida (gnu, diag, diagnostics+mimalloc) - no game may run yet"
    ( cd "$LD" && cargo "+1.98.1-x86_64-pc-windows-gnu" build --locked \
        --target x86_64-pc-windows-gnu --profile diag -p leonida \
        --features diagnostics,mimalloc ) >> "$log" 2>&1
    if [ ! -f "$LEXE" ]; then say "BUILD FAILED - see $log"; exit 1; fi
    say "built: $(ls -la "$LEXE" | awk '{print $5, $6, $7, $8}')"
else
    say "already built: $(ls -la "$LEXE" | awk '{print $5, $6, $7, $8}')"
fi
say "leonida exe sha256 before the runs: $(sha256sum "$LEXE" | cut -c1-16)"
# play-nvidia.ps1 looks in target\<profile>\; the gnu target puts it one folder deeper.
mkdir -p "$LD/target/diag"
cp -f "$LEXE" "$LD/target/diag/leonida.exe"
echo "diagnostics,mimalloc" > "$LD/target/diag/built-with.txt"
cp -f /d/projectz-deps/dxc/dxcompiler.dll "$LD/target/diag/" 2>/dev/null
cp -f /d/projectz-deps/dxc/dxil.dll "$LD/target/diag/" 2>/dev/null

# ------------------------------------------------------------ 2. shaders
if [ ! -d /d/Leonida-data/cache-2/shaders ]; then
    say "translating the title's shaders for leonida (minutes, once)"
    ( cd "$LD" && LEONIDA_GAME_DIR="$GAME" \
        LEONIDA_CACHE_DIR='D:\Leonida-data\cache-2' \
        LEONIDA_DATA_DIR="$LEONIDA_DATA\data" \
        ./target/x86_64-pc-windows-gnu/diag/leonida.exe shaders "$GAME\\shaders.rpf" ) >> "$log" 2>&1
    say "shader translation finished"
else
    say "leonida shader cache present"
fi

# ------------------------------------------------------------- runners
mkcfg() {
    sed -e "s|@CAPTURE@|$2|" -e "s|@DATA@|D:/ZZ-box/logs/pc-data-leonida-h2h|" \
        scripts/rdna-config.h2h.template.toml > "$1"
}
mkcfg logs/rdna-config.h2h-v1.toml "D:/ZZ-box/logs/h2h/caps-v-quality-1"
mkcfg logs/rdna-config.h2h-v2.toml "D:/ZZ-box/logs/h2h/caps-v-quality-2"

restore_v() { rm -rf "$VICTORY_DATA" && cp -r "$PRISTINE_V" "$VICTORY_DATA"; }
restore_l() { rm -rf /d/Leonida-data/data && cp -r "$PRISTINE_L" /d/Leonida-data/data; }

run_v() { # name config after-world
    restore_v
    say "run $1 (victory, $2, ${3}s of world)"
    python scripts/h2h.py run --name "$1" --after-world "$3" --timeout 900 -- \
        python -m kalaga launch --preset rx7600-rdna-quality --config "$2" \
        >> "$log" 2>&1
    say "run $1 exit $?: $(summary "$1")"
}

run_l() { # name mode(default|1440|match) after-world
    restore_l
    local mode="$2" args=()
    case "$mode" in
        1440) args=(-Resolution 1440) ;;
        match) args=(-Match) ;;
    esac
    say "run $1 (leonida ${mode:-default}, ${3}s of world)"
    python scripts/h2h.py run --name "$1" --after-world "$3" --timeout 900 -- \
        powershell.exe -NoProfile -ExecutionPolicy Bypass \
        -File 'D:\Leonida-data\run-h2h.ps1' -Name "$1" "${args[@]}" \
        >> "$log" 2>&1
    local rc=$?
    say "run $1 exit $rc: $(summary "$1")"
    return $rc
}

# ------------------------------------------------------------- 3 + 4. runs
say "warm-up: leonida default (pipelines for its first world)"
run_l lp-warm '' 300
say "warm-up: victory quality"
run_v vp-warm logs/rdna-config.h2h-v1.toml 180

say "measured 1/6: leonida default"
run_l lp-def-1 '' 300
say "measured 2/6: leonida matched (4K output at 0.667)"
if run_l lp-match-1 match 300; then
    lm2=match
else
    lm2=1440
    say "the matched config did not reach the world: the second Leonida run is 1440p native"
fi
say "measured 3/6: victory quality"
run_v vp-quality-1 logs/rdna-config.h2h-v1.toml 300
say "measured 4/6: leonida $lm2"
run_l "lp-$lm2-2" "$lm2" 300
say "measured 5/6: leonida default"
run_l lp-def-2 '' 300
say "measured 6/6: victory quality"
run_v vp-quality-2 logs/rdna-config.h2h-v2.toml 300

for d in logs/h2h/caps-*; do say "captures in $d: $(ls "$d"/*.png 2>/dev/null | wc -l) png"; done
say "leonida exe sha256 after the runs: $(sha256sum "$LEXE" | cut -c1-16)"
say "done: results in logs/h2h-results/, captures in logs/h2h/"
