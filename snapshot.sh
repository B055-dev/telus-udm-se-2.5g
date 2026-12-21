#!/bin/sh
# Run on the selected device. No login, writes, resets, or register access.
set -eu
export LC_ALL=C
case "${1:-}" in
udm)
    cd /sys/class/net/eth9 || exit 1
    [ "$(basename "$(readlink -f device)")" = "0000:00:00.0" ] || exit 1
    echo "sample=udm"
    for f in speed carrier carrier_down_count ifindex statistics/rx_bytes statistics/tx_bytes statistics/rx_errors statistics/tx_errors statistics/rx_dropped statistics/tx_dropped device/link_poll_interval device/force_1000_base_x device/rx_los device/tx_fault device/tx_disable; do
        if [ -r "$f" ]; then printf '%s=%s\n' "${f##*/}" "$(cat "$f")"; fi
    done
    if [ -r device/mac_errors ]; then
        awk '/FIFO/ && $NF ~ /^[0-9]+$/ {print}' device/mac_errors
    fi
    ;;
*) echo "Usage: sh snapshot.sh udm" >&2; exit 2;;
esac
