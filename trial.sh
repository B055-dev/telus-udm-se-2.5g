#!/bin/sh
# On the gateway, after explicit approval and staging. The unit runs locally
# even if this terminal loses connectivity. No boot activation.
set -eu
test "$#" = 1 && test "$1" = "--accept-wan-interruption" || {
    echo 'Review AGENTS.md before authorizing a live trial.' >&2
    exit 2
}
cd /root/sfp25
test "$(id -u)" = 0
test ! -e interrupted
test ! -e /run/sfp25/owner
test ! -e /run/sfp25/pending
test ! -e /run/netns/sfp25
if systemctl is-active --quiet sfp25.timer || systemctl is-enabled --quiet sfp25.timer; then
    echo 'Stop. An automatic attempt is scheduled.' >&2
    exit 1
fi
systemctl start --wait sfp25@trial.service || {
    echo 'Trial failed. Check journal and recovery state locally. Do not retry.' >&2
    exit 1
}
test "$(systemctl show sfp25@trial.service -p Result --value)" = success
test "$(systemctl show sfp25@trial.service -p ActiveState --value)" = inactive
test ! -e interrupted
test ! -e /run/sfp25/owner
test ! -e /run/sfp25/pending
test ! -e /run/netns/sfp25
test "$(cat verified)" = trial-and-recovery-passed
python3 -IB preflight.py
echo 'Trial returned to 1G. Verify this run in the journal before requesting monitored mode.'
