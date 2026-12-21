"""Read-only. Run directly on a stock UDM SE. No register or credential access."""

from pathlib import Path
import json, os, shutil, subprocess, sys


def require(condition, label):
    if not condition:
        raise RuntimeError("STOP: " + label)


def output(*cmd):
    return subprocess.check_output(cmd, timeout=5).decode().strip()


def verify_device(info, interfaces):
    require(
        all(
            info.get(k) == v
            for k, v in {
                "shortname": "UDMPROSE",
                "systemid": "ea2c",
                "boardrevision": "26",
            }.items()
        ),
        "requires UDM SE EA2C revision 26",
    )
    port = next(
        (d for d in interfaces if d.get("identification", {}).get("id") == "eth9"), {}
    )
    require(port.get("status", {}).get("speed") == "auto", "leave eth9 on Auto")
    require(
        port.get("ethernet", {}).get("sfp", {}).get("part", "").strip() == "3FE46541AA",
        "Nokia part mismatch",
    )


def route_ok():
    addr = output("ip", "-4", "-o", "addr", "show", "dev", "eth9", "scope", "global")
    routes = output("ip", "-4", "route", "show", "table", "202.eth9")
    return " inet " in addr and any(
        line.startswith("default ") and "dev eth9" in line
        for line in routes.splitlines()
    )


def check():
    require(os.geteuid() == 0, "run on gateway as root")
    for tool in (
        "ip",
        "ubios-udapi-client",
        "sha256sum",
        "systemd-analyze",
        "curl",
        "systemd-run",
        "ping",
        "systemctl",
        "ethtool",
        "ubnt-device-info",
    ):
        require(shutil.which(tool), "missing " + tool)
    require(output("ubnt-device-info", "model") == "UniFi Dream Machine SE", "model")
    require(output("ubnt-device-info", "firmware") == "6.0.19", "firmware")
    require(os.uname().release == "4.19.152-ui-alpine", "kernel")
    info = {}
    for line in Path("/proc/ubnthal/system.info").read_text().splitlines():
        k, _, v = line.partition("=")
        if k in ("systemid", "boardrevision", "shortname"):
            info[k] = v.strip()
    verify_device(
        info, json.loads(output("ubios-udapi-client", "-r", "GET", "/interfaces"))
    )
    require(
        route_ok(), "working IPv4 eth9 and default route in table 202.eth9 required"
    )
    net = Path("/sys/class/net/eth9")
    require((net / "device").resolve().name == "0000:00:00.0", "PCI mapping")
    driver = output("ethtool", "-i", "eth9").splitlines()
    require("driver: al_eth" in driver and "version: 3.5.3" in driver, "driver")
    for field, want in {
        "device/vendor": "0x1c36",
        "device/device": "0x0002",
        "device/link_poll_interval": "100",
        "device/force_1000_base_x": "1",
        "speed": "1000",
        "carrier": "1",
    }.items():
        require((net / field).read_text().strip() == want, field)
    dt = Path("/proc/device-tree/soc")
    require(
        (dt / "serdes/reg").read_bytes()
        == bytes.fromhex("00000000fd8c00000000000000002400"),
        "SerDes mapping",
    )
    board = dt / "board-cfg"
    for field, value in [
        ("ethernet/port0/serdes-grp", 3),
        ("ethernet/port0/serdes-lane", 2),
        ("serdes/group3/active-lanes", 2),
    ]:
        require((board / field).read_bytes() == value.to_bytes(4, "big"), field)
    require(
        (board / "serdes/group3/ref-clock").read_bytes() == b"156.25Mhz\0",
        "reference clock",
    )
    for f in board.glob("ethernet/port*/serdes-grp"):
        require(
            f.parent.name == "port0" or int.from_bytes(f.read_bytes(), "big") != 3,
            "shared group",
        )
    wd = Path("/sys/class/watchdog/watchdog1")
    require(
        [
            (wd / k).read_text().strip()
            for k in ("state", "identity", "timeout", "nowayout")
        ]
        == ["inactive", "sp805-wdt", "17", "0"],
        "watchdog",
    )
    require(
        (dt / "reboot/wdt-parent").read_bytes() == (dt / "wdt0/phandle").read_bytes(),
        "reset path",
    )
    for f in ["/dev/mem", "/dev/watchdog1"]:
        require(Path(f).is_char_device(), f)
    for f in [
        "/run/telus-session/pending",
        "/root/wan25",
        "/root/p10",
        "/run/netns/codex-sfp",
        "/etc/systemd/system/p10-stage2.service",
        "/run/clockcheck/pending",
        "/etc/systemd/system/wan25-boot.service",
        "/root/sfp25/interrupted",
        "/run/sfp25/pending",
    ]:
        require(not Path(f).exists(), "conflict or pending recovery " + f)
    print(
        "Gateway checks passed. Verify module, 1G connectivity and local recovery separately."
    )


if __name__ == "__main__":
    try:
        check()
    except Exception as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
