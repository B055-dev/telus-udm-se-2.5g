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
nokia)
    cd /opt/lantiq/bin || exit 1
    echo "sample=nokia"
    read_fields() {
        label=$1
        keys=$2
        shift 2
        data=$("$@") || return 1
        printf '%s\n' "$data" | awk -v label="$label" -v keys="$keys" '
        /^errorcode=0 / {
            for(i=2;i<=NF;i++){
                split($i,a,"=")
                if (index(" " keys " "," " a[1] " ") && a[2] ~ /^[0-9]+$/) {
                    print label "." a[1] "=" a[2]; seen=1
                }
            }
        }
        END {if(!seen) {print label "=unavailable";exit 1}}'
    }
    read_fields lan 'mode link_status phy_duplex' ./onu lanpsg 0
    read_fields lan 'rx_frames tx_frames rx_fcs_err tx_drop_events tx_mac_err' ./onu lantcg 0
    read_fields pon curr_state ./onu ploamsg
    read_fields gtc 'alarm counter_overflow sig_fail sig_degrade loss_of_signal' ./onu gtcag
    read_fields gtc 'hec_error_corr hec_error_uncorr bip fec_words_uncorr fec_words_total' ./onu gtctcg
    read_fields optic 'loss_of_signal loss_of_lock tx_threshold_high rx_threshold_low laser_overload' ./optic bosaasg
    ;;
*) echo "Usage: sh snapshot.sh udm|nokia" >&2; exit 2;;
esac
