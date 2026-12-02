#!/usr/bin/env bash
# Hardware RT on this RX 7600: the title's own ray tracing, measured.
#
# One diag build (D:/VIctory-RDNA-hwrt, branch hwrt), one save copy restored
# before every launch, the quality preset's switches, and only the RT
# switches changing between arms:
#   base   - ray tracing off (the control)
#   rt     - the structure builder + AMD's IntersectBvhNode node test
#   rtsoft - the structure builder, the node test emulated in DXIL
# A/B/base/rt alternating, shots in the world, a run that never reached the
# world or overlapped another victory.exe is void.
cd /d/ZZ-box || exit 1
log=logs/measure-hwrt.log
: > "$log"
say() { echo "$(date +%H:%M:%S) $*" >> "$log"; }
count() { tasklist //FI "IMAGENAME eq victory.exe" //FO CSV //NH 2>/dev/null | grep -c victory; }
world() {
    python - "$1" <<'EOF' 2>/dev/null
import re, sys
n = 0
for line in open(sys.argv[1], 'rb'):
    text = line.decode('utf-8', 'replace')
    m = re.search(r'(\d+) draws/frame', text)
    if m and int(m.group(1)) >= 1000 and ' fps, ' in text:
        n += 1
print(n)
EOF
}

DATA=/d/ZZ-box/logs/pc-data-samebuild
PRISTINE=/d/ZZ-box/logs/pc-data-samebuild-pristine
restore_save() { rm -rf "$DATA" && cp -r "$PRISTINE" "$DATA"; }

# run_once <name> <config> <timeout s> <shot times...>
run_once() {
    local name=$1 cfg=$2 to=$3; shift 3
    local shots=("$@")
    local before; before=$(ls -t logs/victory-*.log 2>/dev/null | head -1)
    restore_save
    say "run $name start ($cfg, restored save)"
    python -m kalaga launch --preset rx7600-rdna-quality --config "$cfg" --timeout "$to" \
        > "logs/run-$name.out" 2>&1 &
    local lp=$! at=0 dirty=0 i=0
    while kill -0 "$lp" 2>/dev/null; do
        sleep 10
        at=$((at + 10))
        [ "$(count)" -gt 1 ] && dirty=1
        if [ "$i" -lt "${#shots[@]}" ] && [ "$at" -ge "${shots[$i]}" ]; then
            i=$((i + 1))
            powershell.exe -NoProfile -ExecutionPolicy Bypass -File D:/capture-game-window.ps1 \
                -Out "D:/ZZ-box/logs/shot-$name-$i.png" >> "$log" 2>&1
            say "  shot $i at ${at}s"
        fi
    done
    wait "$lp"
    local newest; newest=$(ls -t logs/victory-*.log 2>/dev/null | head -1)
    local w=0
    [ "$newest" != "$before" ] && w=$(world "$newest")
    say "run $name end after ${at}s dirty=$dirty world=$w log=$newest"
    [ "$dirty" -eq 0 ] && [ "$w" -ge 20 ]
}

run_once warm  logs/rdna-config.hwrt-base.toml 340 300; say "warm done"
run_once base1 logs/rdna-config.hwrt-base.toml 480 300 420 && say "base1 ok" || say "base1 void"
run_once rt1   logs/rdna-config.hwrt-rt.toml   600 320 450 570 && say "rt1 ok" || say "rt1 void"
run_once rtsoft1 logs/rdna-config.hwrt-rtsoft.toml 540 320 450 520 && say "rtsoft1 ok" || say "rtsoft1 void"
run_once base2 logs/rdna-config.hwrt-base.toml 480 300 420 && say "base2 ok" || say "base2 void"
run_once rt2   logs/rdna-config.hwrt-rt.toml   600 320 450 570 && say "rt2 ok" || say "rt2 void"
run_once rtbal logs/rdna-config.hwrt-rtbal.toml 540 320 450 520 && say "rtbal ok" || say "rtbal void"
say done
