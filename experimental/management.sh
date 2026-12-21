#!/bin/sh
# Namespace scoped to this service. Never adds a route to the main namespace.
set -eu
case "$1" in
up)
    test ! -e /run/netns/sfp25
    ip netns add sfp25
    touch /run/sfp25/owned
    ip link add link eth9 name sfp25mv netns sfp25 type macvlan mode bridge
    ip -n sfp25 addr add 192.168.1.2/24 dev sfp25mv
    ip -n sfp25 link set lo up
    ip -n sfp25 link set sfp25mv up
    ;;
down)
    if test -f /run/sfp25/owned; then
        ip netns del sfp25
        rm /run/sfp25/owned
    fi;;
*) exit 2;;
esac
