#!/bin/sh
# Run inside reviewed checkout on the gateway. No service activation.
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
python3 -IB -c 'import sys; sys.path.insert(0,"experimental"); import p10; p10.load_profiles()'
python3 -IB preflight.py
for path in /root/sfp25 /etc/systemd/system/sfp25@.service /etc/systemd/system/sfp25.timer /run/sfp25; do
    if test -e "$path" || test -L "$path"; then echo "Conflict: $path"; exit 1; fi
done
umask 077
mkdir /root/sfp25
install -m 600 preflight.py experimental/p10.py experimental/profiles.json experimental/boot.py /root/sfp25/
install -m 644 experimental/sfp25@.service experimental/sfp25.timer /etc/systemd/system/
systemctl daemon-reload
systemd-analyze verify sfp25@trial.service sfp25@keep.service sfp25.timer
echo 'Staged only. Follow AGENTS.md for the self-reverting trial.'
