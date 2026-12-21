#!/bin/sh
set -eu
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null; then
    hash_files() { sha256sum "$@"; }
else
    hash_files() { shasum -a 256 "$@"; }
fi
if [ "${1:-}" = "--refresh" ]; then
    hash_files checks.sh experimental/boot.py experimental/p10.py experimental/sfp25.timer experimental/sfp25@.service preflight.py prepare.py snapshot.sh stage.sh tests/simulate.py throughput.py trial.sh > SHA256SUMS
fi
hash_files -c SHA256SUMS
for script in ./*.sh; do sh -n "$script"; done
python3 -IB tests/simulate.py -v
