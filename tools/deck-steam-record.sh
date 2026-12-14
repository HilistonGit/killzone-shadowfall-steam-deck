#!/bin/bash
set -euo pipefail
cd /home/deck/Games/Killzone
export KZSF_BENCH_GAMING=1
unset GOW3_PAD_FILE
if [[ -f bench/steam-suite-request.json ]]; then
    exec python3 -B -u deck_steam_suite.py
fi
exec python3 -B deck_play.py
