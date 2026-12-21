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


def nokia(speed):
    with open("ont", "rb") as pw:
        r = subprocess.run(
            [
                "ip",
                "netns",
                "exec",
                "sfp25",
                "sshpass",
                "-d",
                "0",
                "ssh",
                "-F",
                "/dev/null",
                "-o",
                "NumberOfPasswordPrompts=1",
                "-o",
                "ConnectTimeout=4",
                "-o",
                "KexAlgorithms=+diffie-hellman-group14-sha1",
                "-o",
                "HostKeyAlgorithms=+ssh-rsa",
                "-o",
                "UserKnownHostsFile=/root/sfp25/known_hosts",
                "-o",
                "StrictHostKeyChecking=yes",
                "ONTUSER@192.168.1.10",
                "/opt/lantiq/bin/onu lanpsg 0",
            ],
            stdin=pw,
            stdout=subprocess.PIPE,
            timeout=8,
            check=True,
        )
    check(
        any(
            {
                "errorcode=0",
                "mode=15",
                "pport=0",
                "phy_duplex=1",
                "link_status=" + str(speed),
            }
            <= set(line.split())
            for line in r.stdout.decode().splitlines()
        )
    )
    print("Nokia confirmed", speed)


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
    )


def recover():
    # Run only from ExecStopPost, after the writer exits. A successful write
    # does not establish a working 1G WAN.
    if pending.exists():
        restore()
    if not lock.exists():
        return
    check(not pending.exists() and state() == base, "Clock recovery unverified")
    time.sleep(6)
    nokia(4)
    check(
        wan() and (net / "speed").read_text().strip() == "1000",
        "1G WAN did not recover",
    )
    print("1G_RECOVERED Nokia=4 WAN=up ifindex=unchanged")
    lock.unlink()
    if (
        mode == "trial"
        and passed.exists()
        and os.environ.get("SERVICE_RESULT") == "success"
    ):
        verified.write_text("trial-and-recovery-passed\n")
        print("TRIAL_VERIFIED")


def monitor():
    last = time.monotonic()
    while True:
        notify("WATCHDOG=1")
        good = (
            (net / "carrier").read_text().strip() == "1"
            and p.l_r(2, "ictl_multi") == 0x10220010
            and ping()
        )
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
        nokia(5)
        os.write(fd, b".")
        for i in range(3):
            check(ping() and (net / "carrier").read_text().strip() == "1")
            check(
                state()[1] == 1
                and state()[-1][2] == 0x10220010
                and poll.read_text().strip() == "100"
            )
            os.write(fd, b".")
            time.sleep(0.6)
        check(wan(), "WAN lost after transition")
        os.write(fd, b".")
        notify("READY=1\nSTATUS=2.5G verified at startup")
        print("2G5_READY Nokia=5 WAN=up")
    except BaseException:
        os.write(fd, b".")
        if pending.exists():
            restore()
        raise
    finally:
        os.write(fd, b"V")
        os.close(fd)
    if mode == "trial":
        time.sleep(3)
        check(wan(), "trial lost WAN")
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
        for f in ("known_hosts", "ont", "module"):
            path = Path(f)
            check(
                path.is_file()
                and not path.is_symlink()
                and path.stat().st_uid == 0
                and path.stat().st_mode & 0o077 == 0
            )
        check(Path("module").read_text().strip() == "G-010S-A 3FE46541AA")
        if mode == "keep":
            check(
                verified.read_text() == "trial-and-recovery-passed\n",
                "Complete a reversible trial first",
            )
        check(ping())
        pending.parent.mkdir(mode=0o700, exist_ok=True)
        with owner.open("x") as f:
            f.write(token)
        if mode == "trial":
            verified.unlink(missing_ok=True)
        passed.unlink(missing_ok=True)
        subprocess.run(["/bin/sh", "management.sh", "up"], check=True)
        nokia(4)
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
            subprocess.run(["/bin/sh", "management.sh", "down"], check=True)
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
