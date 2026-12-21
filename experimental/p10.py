"""Group 3 only. No command line interface. See AGENTS.md before use."""

import mmap, os, ctypes, sys, time, json

SER_PHYS = 0xFD8C0000  # "annapurna-labs,al-serdes" reg base (device tree)
GOFF = 0xC00  # SerDes group 3 = port 10
GEN = {
    "reg_addr": 0x110,
    "reg_data": 0x114,
    "ictl_pcs": 0x124,
    "ictl_pma": 0x128,
    "ipd_multi_synth": 0x130,
    "irst": 0x134,
    "synthready": 0x138,
    "synthstatus": 0x13C,
}
LANE = {"octl_pma": 0x10, "ictl_multi_lb": 0x18, "ictl_multi": 0x24, "ipd_multi": 0x48}


def say(*a):
    print(*a)
    sys.stdout.flush()


class Win:
    def __init__(self, path, length, offset=0):
        self.fd = os.open(path, os.O_RDWR | os.O_SYNC)
        self.m = mmap.mmap(
            self.fd,
            length,
            mmap.MAP_SHARED,
            mmap.PROT_READ | mmap.PROT_WRITE,
            offset=offset,
        )

    def r(self, off):
        return ctypes.c_uint32.from_buffer(self.m, off).value

    def w(self, off, val):
        ctypes.c_uint32.from_buffer(self.m, off).value = val & 0xFFFFFFFF


_ser = None


def ser():
    global _ser
    if _ser is None:
        _ser = Win("/dev/mem", 0x1000, SER_PHYS)
    return _ser


def g_r(name):
    return ser().r(GOFF + GEN[name])


def g_w(name, v):
    ser().w(GOFF + GEN[name], v)


def l_r(n, name):
    return ser().r(GOFF + 0x200 + 0x80 * n + LANE[name])


def l_w(n, name, v):
    ser().w(GOFF + 0x200 + 0x80 * n + LANE[name], v)


def pma_r(page, off):
    g_w("reg_addr", (page << 13) | off)
    return g_r("reg_data") & 0xFF


def pma_w(page, off, val):
    g_w("reg_addr", (page << 13) | off)
    g_w("reg_data", val & 0xFF)


def pma_mw(page, off, mask, data):
    for p in ([0, 1, 2, 3] if page == 7 else [page]):
        v = pma_r(p, off)
        pma_w(p, off, (v & ~mask & 0xFF) | data)


def us(n):
    time.sleep(max(n, 50) / 1e6)


from pathlib import Path
import hashlib

# Lane clock words for this reference clock only.
CLOCK_1G = 0x10110010
CLOCK_2G5 = 0x10220010
# Final group reset control word from the tested power-up sequence.
GROUP_RUN = 0x11F0
PROFILE_SHA256 = "526f8e1f584f7f64fdec06556ea9cbb332e87a17dbaf5d72d84ad29402139c59"
PROG = {
    "sgmii": {"ictl": CLOCK_1G},
    "sgmii25": {"ictl": CLOCK_2G5},
    "common": [
        [4, 36, 255, 1],
        [4, 37, 7, 0],
        [4, 32, 255, 2],
        [4, 33, 1, 0],
        [4, 33, 62, 2],
        [4, 30, 127, 1],
        [4, 34, 255, 240],
        [4, 35, 1, 0],
        [4, 35, 62, 2],
        [4, 31, 127, 8],
        [4, 623, 255, 0],
        [4, 624, 255, 100],
        [4, 627, 127, 3],
        [4, 628, 127, 1],
        [4, 629, 15, 3],
        [4, 630, 15, 1],
        [4, 150, 255, 12],
        [4, 151, 255, 204],
    ],
    "polarity_rx_reg": 46,
}


def load_profiles(path=None):
    # Local data only. Reject even a single changed byte before touching hardware.
    raw = (path or Path(__file__).with_name("profiles.json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PROFILE_SHA256:
        raise ValueError("Unsupported SerDes profile data")
    data = json.loads(raw)
    for mode in ("sgmii", "sgmii25"):
        # Last write clears the TX driver override bit on all lanes.
        PROG[mode]["pma"] = data[mode] + [[7, 87, 0x1F]]


def serdes_mode_set(mode):
    p = PROG[mode]
    irst = g_r("irst")
    restore = bool(irst & (1 << 12))
    inv = []
    ipd = []
    if restore:
        for i in range(4):
            inv.append(pma_r(i, PROG["polarity_rx_reg"]))
            ipd.append(l_r(i, "ipd_multi"))
    say("mode_set %s: saved irst=%06x inv=%s ipd=%s" % (mode, irst, inv, ipd))
    g_w("irst", 0)
    for i in range(4):
        l_w(i, "ictl_multi", p["ictl"])
    g_w("ipd_multi_synth", 1)
    for i in range(4):
        l_w(i, "ipd_multi", 3)
    g_w("ictl_pcs", 0)
    g_w("irst", 0x1000)
    us(800)
    g_w("irst", 0)
    us(500)
    g_w("irst", 0x1000)
    us(500)
    for page, off, val in p["pma"]:
        pma_w(page, off, val)
    for page, off, mask, data in PROG["common"]:
        pma_mw(page, off, mask, data)
    if restore:
        for i in range(4):
            pma_w(i, PROG["polarity_rx_reg"], inv[i])
            l_w(i, "ipd_multi", ipd[i])
            m = ((1 << 19) >> i) | ((1 << 3) >> i)
            g_w("irst", (g_r("irst") & ~m) | (irst & m))
    g_w("irst", GROUP_RUN)
    us(500)
    time.sleep(0.05)
    say("mode_set %s done" % mode)
