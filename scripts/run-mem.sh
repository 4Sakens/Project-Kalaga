#!/usr/bin/env bash
# One measured load: wait until no victory.exe runs (other agents share this
# PC), then sample memory and play the same save to the boat.
#   logs/run-mem.sh <config> <csv-name> [timeout]
set -u
cd "$(dirname "$0")/.." || exit 1
config="$1"
csv="$2"
limit="${3:-300}"

free_at=""
for _ in $(seq 1 90); do
    if powershell.exe -NoProfile -Command 'if (Get-Process victory -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }'; then
        free_at=$(date +%H:%M:%S)
        break
    fi
    sleep 10
done
if [ -z "$free_at" ]; then
    echo "no slot in 15 minutes"
    exit 3
fi
echo "slot free at $free_at"

MEMWATCH_OUT="D:\\ZZ-box\\logs\\$csv" powershell.exe -NoProfile -ExecutionPolicy Bypass -File logs/memwatch.ps1 &
watch=$!
sleep 2
python -m kalaga launch --preset rx7600-rdna-quality --config "$config" --timeout "$limit" 2>&1 | tail -3
wait $watch 2>/dev/null
echo "done $config -> $csv"
