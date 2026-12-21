import os, sys, time, json, subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p10 as p

net = Path("/sys/class/net/eth9")
poll = net / "device/link_poll_interval"
wd = Path("/sys/class/watchdog/watchdog1")
pending = Path("/run/sfp25/pending")


def check(b, reason="precondition failed"):
    if not b:
        raise RuntimeError(reason)


def locations():
    regs = {(i, p.PROG["polarity_rx_reg"]) for i in range(4)}
    for key in ["sgmii", "sgmii25", "common"]:
        for a, b, *_ in (p.PROG[key] if key == "common" else p.PROG[key]["pma"]):
            for i in range(4) if a == 7 else [a]:
                regs.add((i, b))
    return sorted(regs)


def snapshot():
    return [[i, b, p.pma_r(i, b)] for i, b in locations()]


def state():
    return [
        p.g_r("irst"),
        p.g_r("synthready"),
        p.g_r("ictl_pcs"),
        p.g_r("ipd_multi_synth"),
        [p.l_r(i, "ipd_multi") for i in range(4)],
        [p.l_r(i, "ictl_multi") for i in range(4)],
    ]


base = [0x11F0, 1, 0, 1, [0, 0, 3, 0], [0x10110010] * 4]


def restore():
    if not pending.exists():
        return
    saved = json.loads(pending.read_text())
    try:
        check(
            [(i, b) for i, b, v in saved] == locations()
            and all(type(v) is int and 0 <= v <= 255 for i, b, v in saved),
            "Invalid recovery snapshot",
        )
        p.serdes_mode_set("sgmii")
        # A mid-transition crash can leave the helper seeing transient lane
        # power values. Restore the exclusive baseline checked before trial.
        for i, power in enumerate(base[4]):
            if p.l_r(i, "ipd_multi") != power:
                p.l_w(i, "ipd_multi", power)
        for i, b, v in saved:
            if p.pma_r(i, b) != v:
                p.pma_w(i, b, v)
    finally:
        poll.write_text("100\n")
    time.sleep(0.3)
    print("restore", state(), poll.read_text().strip())
    check(state() == base and snapshot() == saved and poll.read_text().strip() == "100")
    pending.unlink()
    print("saved registers verified")


import socket, hashlib

lock = Path("/root/sfp25/interrupted")


def notify(msg):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.connect(os.environ["NOTIFY_SOCKET"].replace("@", chr(0), 1))
        s.sendall(msg.encode())


def ping():
    return any(
        subprocess.call(
            ["ping", "-I", "eth9", "-c", "1", "-W", "1", h],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        == 0
        for h in ("1.1.1.1", "8.8.8.8")
    )


import signal


def web():
    for url, code in [
        ("https://www.google.com/generate_204", b"204"),
        ("https://www.cloudflare.com/cdn-cgi/trace", b"200"),
    ]:
        try:
            r = subprocess.run(
                [
                    "curl",
                    "-q",
                    "--noproxy",
                    "*",
                    "--interface",
                    "eth9",
                    "-4",
                    "-s",
                    "--max-time",
                    "2",
                    "-o",
                    "/dev/null",
                    "-w",
                    "%{http_code}",
                    url,
                ],
                stdout=subprocess.PIPE,
                timeout=3,
            )
            if r.returncode == 0 and r.stdout == code:
                return True
        except subprocess.TimeoutExpired:
            pass
    return False


def shutdown():
    return subprocess.run(
        ["systemctl", "is-system-running"], stdout=subprocess.PIPE, timeout=3
    ).stdout.strip() in (b"stopping", b"offline")


def client():
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = path.read_bytes().split(b"\0")
            if args[:4] == [
                b"/usr/bin/busybox-legacy/udhcpc",
                b"--foreground",
                b"--interface",
                b"eth9",
            ]:
                return int(path.parent.name)
        except OSError:
            pass


def renew():
    pid = client()
    if pid and client() == pid:
        print("requesting eth9 DHCP renewal")
        try:
            os.kill(pid, signal.SIGUSR1)
        except ProcessLookupError:
            pass


def cycle():
    # Arm an independent UP before sending DOWN in case the worker dies.
    subprocess.run(
        [
            "systemd-run",
            "--on-active=5s",
            "--timer-property=AccuracySec=1s",
            "/usr/sbin/ip",
            "link",
            "set",
            "dev",
            "eth9",
            "up",
        ],
        check=True,
        timeout=4,
    )
    print("cycling eth9 once")
    try:
        subprocess.run(
            ["ip", "link", "set", "dev", "eth9", "down"], timeout=3, check=True
        )
        time.sleep(2)
    finally:
        subprocess.run(
            ["ip", "link", "set", "dev", "eth9", "up"], timeout=3, check=True
        )


def platform_check():
    check(os.uname().release == "4.19.152-ui-alpine")
    check(
        subprocess.check_output(["ubnt-device-info", "firmware"], timeout=4).strip()
        == b"6.0.19"
    )
    check((net / "device").resolve().name == "0000:00:00.0")
    check("DRIVER=al_eth" in (net / "device/uevent").read_text())
    check(
        hashlib.sha256(Path("p10.py").read_bytes()).hexdigest()
        == "a753dd949dccd093f26e5adee8a85737ba794b0a3ac5bf4cc81fa568f550a9c0"
    )


verified = Path("/root/sfp25/verified")
passed = pending.parent / "trial-2g5"
indexfile = pending.parent / "ifindex"


def wan():
    return (
        (net / "carrier").read_text().strip() == "1"
        and (net / "ifindex").read_text() == indexfile.read_text()
        and preflight.route_ok()
        and ping()
        and web()
    )


def synced():
    return (
        (net / "carrier").read_text().strip() == "1"
        and p.l_r(2, "ictl_multi") == 0x10220010
        and p.g_r("synthready") == 1
        and p.ser().r(p.GOFF + 0x350) & 0x85 == 0x85
        and poll.read_text().strip() == "100"
    )


def verified_wan(seconds):
    end = time.monotonic() + seconds
    good = 0
    while time.monotonic() < end:
        try:
            good = (
                good + 1
                if wan() and (net / "speed").read_text().strip() == "1000"
                else 0
            )
        except (OSError, subprocess.SubprocessError):
            good = 0
        if good >= 2 and state() == base and poll.read_text().strip() == "100":
            return True
        time.sleep(2)
    return False


def offline():
    check(
        (net / "ifindex").read_text() == indexfile.read_text() and state() == base,
        "WAN identity or clock changed",
    )
    return not shutdown() and not ping() and not web()


def reconnect():
    if verified_wan(12):
        return True
    if offline():
        renew()
    if verified_wan(20):
        return True
    if offline():
        cycle()
        time.sleep(6)
        if offline():
            renew()
    return verified_wan(42)


def recover():
    if pending.exists():
        restore()
    if not lock.exists():
        return
    check(not pending.exists() and state() == base, "Clock recovery unverified")
    if shutdown():
        print("Shutdown after clock restoration. Next boot requires fresh WAN checks.")
        if mode == "keep" and os.environ.get("SERVICE_RESULT") == "success":
            lock.unlink()
        return
    check(reconnect(), "1G WAN did not recover")
    print("1G_RECOVERED route, ping and HTTPS verified twice")
    lock.unlink()
    if (
        mode == "trial"
        and passed.exists()
        and os.environ.get("SERVICE_RESULT") == "success"
    ):
        verified.write_text("trial-and-recovery-passed\n")
        print("TRIAL_VERIFIED")


def monitor():
    last = last_web = time.monotonic()
    while True:
        notify("WATCHDOG=1")
        good = synced() and (ping() or web())
        if good and time.monotonic() - last_web >= 60:
            good = web()
            if good:
                last_web = time.monotonic()
        if good:
            last = time.monotonic()
        else:
            elapsed = time.monotonic() - last
            print("WAN_CHECK_FAILED seconds_since_good", round(elapsed, 1))
            if elapsed >= 18:
                raise RuntimeError("WAN_OR_CLOCK_LOST initiating fallback")
        time.sleep(4)


def run():
    pending.parent.mkdir(mode=0o700, exist_ok=True)
    check(not pending.exists() and not lock.exists())
    check(state() == base and poll.read_text().strip() == "100")
    check(
        (net / "carrier").read_text().strip() == "1"
        and (net / "speed").read_text().strip() == "1000"
    )
    check(
        [
            (wd / k).read_text().strip()
            for k in ["state", "identity", "timeout", "nowayout"]
        ]
        == ["inactive", "sp805-wdt", "17", "0"]
    )
    indexfile.write_text((net / "ifindex").read_text())
    check(wan(), "1G baseline failed")
    saved = snapshot()
    check(len(saved) == 151 and saved == snapshot())
    print("preflight", len(saved))
    pending.with_suffix(".tmp").write_text(json.dumps(saved))
    lock.touch(exist_ok=False)
    os.sync()
    fd = os.open("/dev/watchdog1", os.O_WRONLY)
    try:
        check((wd / "state").read_text().strip() == "active")
        pending.with_suffix(".tmp").rename(pending)
        poll.write_text("2000\n")
        check(poll.read_text().strip() == "2000")
        time.sleep(0.6)
        p.serdes_mode_set("sgmii25")
        time.sleep(1)
        poll.write_text("100\n")
        time.sleep(6)
        os.write(fd, b".")
        check(synced() and web(), "receiver or HTTPS failure")
        os.write(fd, b".")
        for i in range(3):
            check(synced() and ping())
            check(
                state()[1] == 1
                and state()[-1][2] == 0x10220010
                and poll.read_text().strip() == "100"
            )
            os.write(fd, b".")
            time.sleep(0.6)

    finally:
        os.write(fd, b"V")
        os.close(fd)
    check(synced() and wan(), "WAN lost after transition")
    notify("READY=1\nSTATUS=2.5G clock and WAN verified")
    print("2G5_READY clock=2.5G receiver=locked WAN=up")
    if mode == "trial":
        time.sleep(3)
        check(synced() and wan(), "trial lost WAN")
        passed.touch(exist_ok=False)
        print("Trial complete. Returning to 1G.")
        return
    monitor()


import preflight

owner = pending.parent / "owner"


def main(action):
    global mode
    check("INVOCATION_ID" in os.environ, "use systemd units only")
    mode = action.split("-")[-1]
    check(mode in ("trial", "keep"))
    token = mode + ":" + os.environ["INVOCATION_ID"]
    if action == "prepare-" + mode:
        platform_check()
        preflight.check()
        if mode == "keep":
            check(
                verified.read_text() == "trial-and-recovery-passed\n",
                "Complete a reversible trial first",
            )
        check(ping() and web(), "baseline internet unavailable")
        pending.parent.mkdir(mode=0o700, exist_ok=True)
        with owner.open("x") as f:
            f.write(token)
        if mode == "trial":
            verified.unlink(missing_ok=True)
        passed.unlink(missing_ok=True)
    elif action == "cleanup-" + mode:
        if not owner.exists() or owner.read_text() != token:
            return
        try:
            recover()
        except BaseException:
            verified.unlink(missing_ok=True)
            print("RECOVERY_UNVERIFIED keep the timer disabled and use local recovery")
            raise
        finally:
            if os.environ.get("SERVICE_RESULT") != "success":
                verified.unlink(missing_ok=True)
            owner.unlink()
    elif action == mode:
        check(
            owner.read_text() == token
            and "NOTIFY_SOCKET" in os.environ
            and "INVOCATION_ID" in os.environ
        )
        platform_check()
        preflight.check()
        run()
    else:
        raise RuntimeError("invalid action")


if __name__ == "__main__":
    main(sys.argv[1])
