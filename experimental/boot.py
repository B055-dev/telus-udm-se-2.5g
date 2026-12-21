import os, sys, time, json, subprocess
from contextlib import contextmanager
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


base = [p.GROUP_RUN, 1, 0, 1, [0, 0, 3, 0], [p.CLOCK_1G] * 4]


def normal_poll():
    poll.write_text("100\n")
    check(poll.read_text().strip() == "100", "polling restoration failed")


@contextmanager
def slow_poll():
    # Reduces overlap with the kernel, but cannot exclude driver access.
    try:
        poll.write_text("2000\n")
        check(poll.read_text().strip() == "2000", "polling did not slow")
        time.sleep(0.6)
        yield
    finally:
        normal_poll()


def stable_snapshot():
    for attempt in range(3):
        a = snapshot()
        if len(a) == 151 and a == snapshot():
            return a
        print("SNAPSHOT_UNSTABLE", attempt + 1)
        time.sleep(0.05)
    raise RuntimeError("unstable register snapshot")


def restore():
    if not pending.exists():
        return
    with slow_poll():
        saved = json.loads(pending.read_text())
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
        # Re-read transient mismatches without blindly repeating a hardware reset.
        for attempt in range(3):
            time.sleep(0.15)
            if state() == base and snapshot() == saved and snapshot() == saved:
                break
            print("RESTORE_RECHECK", attempt + 1)
        else:
            raise RuntimeError("1G register verification failed")
    check(state() == base, "clock changed after restoring polling")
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
            category = {
                6: "DNS",
                7: "connect",
                28: "timeout",
                35: "TLS",
                60: "certificate",
            }.get(r.returncode, "HTTP/transport")
            print("HTTPS_PROBE_FAILED", category, r.returncode, r.stdout[:3])
        except subprocess.TimeoutExpired:
            print("HTTPS_PROBE_TIMEOUT")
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
        == "e2703765d2416626d519f80cbbd3adf3f51d8a9463dc733db06f7f8db49c07b5"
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


# Group lane window + lane 2 stride + OCTL_MULTI output status.
RX_STATUS = 0x200 + 2 * 0x80 + 0x50
RX_REQUIRED = (1 << 0) | (1 << 2) | (1 << 7)  # CDR lock, ready, signal detect


def synced():
    return (
        (net / "carrier").read_text().strip() == "1"
        and p.l_r(2, "ictl_multi") == p.CLOCK_2G5
        and p.g_r("synthready") == 1
        and p.ser().r(p.GOFF + RX_STATUS) & RX_REQUIRED == RX_REQUIRED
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
    elif lock.exists() and poll.read_text().strip() == "2000":
        # Killed while collecting the baseline, before publication of pending.
        normal_poll()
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
        link = synced()
        icmp = link and ping()
        now = time.monotonic()
        https = None
        if link and (not icmp or now - last_web >= 60):
            https = web()
            last_web = now
            if not https and icmp:
                print("HTTPS_DEGRADED ping still works")
        if link and (icmp or https):
            last = time.monotonic()
        else:
            elapsed = time.monotonic() - last
            print(
                "WAN_CHECK_FAILED",
                round(elapsed, 1),
                "carrier",
                (net / "carrier").read_text().strip(),
                "clock",
                hex(p.l_r(2, "ictl_multi")),
                "receiver",
                hex(p.ser().r(p.GOFF + RX_STATUS)),
                "ping",
                icmp,
                "https",
                https,
            )
            if elapsed >= 18:
                raise RuntimeError("WAN_OR_CLOCK_LOST initiating fallback")
        time.sleep(4)


@contextmanager
def transition_watchdog():
    # Defer TERM until the descriptor has been magic-closed. A stuck
    # process still gets hardware reset protection. No network calls here.
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGINT})
    try:
        fd = os.open("/dev/watchdog1", os.O_WRONLY)
        try:
            check((wd / "state").read_text().strip() == "active", "watchdog not armed")
            yield
        finally:
            try:
                check(os.write(fd, b"V") == 1, "watchdog disarm write failed")
            finally:
                os.close(fd)
            check(
                (wd / "state").read_text().strip() == "inactive",
                "watchdog still active",
            )
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)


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
    lock.touch(exist_ok=False)
    os.sync()
    with slow_poll():
        saved = stable_snapshot()
        check(state() == base, "baseline changed during snapshot")
        pending.with_suffix(".tmp").write_text(json.dumps(saved))
        with transition_watchdog():
            check(poll.read_text().strip() == "2000")
            pending.with_suffix(".tmp").rename(pending)
            p.serdes_mode_set("sgmii25")
            time.sleep(1)
    time.sleep(6)
    check(synced() and web(), "receiver or HTTPS failure")
    for i in range(3):
        check(synced() and ping())
        time.sleep(0.6)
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
    p.load_profiles()
    main(sys.argv[1])
