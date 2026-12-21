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


PROG = {
    "sgmii": {
        "ictl": 269549584,
        "pma": [
            [7, 101, 183],
            [7, 102, 183],
            [7, 103, 12],
            [7, 104, 12],
            [7, 105, 26],
            [7, 106, 26],
            [7, 107, 2],
            [7, 108, 2],
            [7, 109, 17],
            [7, 110, 13],
            [4, 101, 153],
            [4, 102, 0],
            [4, 103, 108],
            [4, 104, 183],
            [4, 105, 183],
            [4, 106, 12],
            [4, 107, 12],
            [4, 108, 26],
            [4, 109, 26],
            [4, 110, 7],
            [4, 111, 12],
            [4, 112, 8],
            [4, 113, 0],
            [4, 114, 8],
            [4, 115, 0],
            [4, 116, 255],
            [4, 117, 179],
            [4, 118, 246],
            [4, 119, 208],
            [4, 120, 239],
            [4, 121, 251],
            [4, 122, 255],
            [4, 123, 255],
            [4, 124, 255],
            [4, 125, 255],
            [4, 126, 255],
            [4, 127, 211],
            [4, 128, 211],
            [4, 129, 226],
            [4, 130, 239],
            [4, 131, 251],
            [4, 132, 251],
            [4, 133, 255],
            [4, 134, 239],
            [4, 135, 255],
            [4, 136, 255],
            [4, 137, 211],
            [4, 138, 211],
            [4, 139, 226],
            [4, 140, 239],
            [4, 141, 251],
            [4, 142, 251],
            [4, 143, 255],
            [4, 144, 239],
            [4, 145, 255],
            [4, 146, 255],
            [4, 147, 251],
            [4, 148, 255],
            [4, 149, 63],
            [4, 150, 0],
            [4, 151, 100],
            [4, 152, 0],
            [4, 153, 4],
            [4, 154, 2],
            [4, 155, 5],
            [4, 156, 5],
            [4, 157, 4],
            [4, 158, 0],
            [4, 159, 0],
            [4, 160, 8],
            [4, 161, 4],
            [4, 162, 0],
            [4, 163, 0],
            [4, 164, 4],
            [0, 7, 0],
            [1, 7, 0],
            [2, 7, 0],
            [3, 7, 0],
            [4, 13, 16],
            [4, 48, 0],
            [4, 49, 0],
            [4, 54, 0],
            [4, 55, 180],
            [4, 93, 2],
            [4, 165, 3],
            [7, 41, 6],
            [4, 354, 3],
            [4, 355, 58],
            [4, 356, 9],
            [4, 357, 3],
            [4, 358, 62],
            [4, 359, 12],
            [7, 701, 0],
            [7, 87, 31],
        ],
    },
    "sgmii25": {
        "ictl": 270663696,
        "pma": [
            [7, 101, 191],
            [7, 102, 191],
            [7, 103, 10],
            [7, 104, 10],
            [7, 105, 14],
            [7, 106, 14],
            [7, 107, 1],
            [7, 108, 1],
            [7, 109, 34],
            [7, 110, 13],
            [4, 101, 170],
            [4, 102, 0],
            [4, 103, 108],
            [4, 104, 191],
            [4, 105, 191],
            [4, 106, 10],
            [4, 107, 10],
            [4, 108, 14],
            [4, 109, 14],
            [4, 110, 7],
            [4, 111, 12],
            [4, 112, 16],
            [4, 113, 0],
            [4, 114, 16],
            [4, 115, 0],
            [4, 116, 255],
            [4, 117, 179],
            [4, 118, 246],
            [4, 119, 208],
            [4, 120, 239],
            [4, 121, 251],
            [4, 122, 255],
            [4, 123, 255],
            [4, 124, 255],
            [4, 125, 255],
            [4, 126, 255],
            [4, 127, 211],
            [4, 128, 211],
            [4, 129, 226],
            [4, 130, 239],
            [4, 131, 251],
            [4, 132, 251],
            [4, 133, 255],
            [4, 134, 239],
            [4, 135, 255],
            [4, 136, 255],
            [4, 137, 211],
            [4, 138, 211],
            [4, 139, 226],
            [4, 140, 239],
            [4, 141, 251],
            [4, 142, 251],
            [4, 143, 255],
            [4, 144, 239],
            [4, 145, 255],
            [4, 146, 255],
            [4, 147, 251],
            [4, 148, 255],
            [4, 149, 63],
            [4, 150, 0],
            [4, 151, 100],
            [4, 152, 0],
            [4, 153, 2],
            [4, 154, 1],
            [4, 155, 5],
            [4, 156, 5],
            [4, 157, 4],
            [4, 158, 0],
            [4, 159, 0],
            [4, 160, 8],
            [4, 161, 4],
            [4, 162, 0],
            [4, 163, 0],
            [4, 164, 4],
            [0, 7, 0],
            [1, 7, 0],
            [2, 7, 0],
            [3, 7, 0],
            [4, 13, 16],
            [4, 48, 0],
            [4, 49, 0],
            [4, 54, 0],
            [4, 55, 156],
            [4, 93, 2],
            [4, 165, 3],
            [7, 41, 6],
            [4, 354, 3],
            [4, 355, 58],
            [4, 356, 9],
            [4, 357, 3],
            [4, 358, 62],
            [4, 359, 12],
            [7, 701, 0],
            [7, 87, 31],
        ],
    },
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
    g_w("irst", 0x11F0)
    us(500)
    time.sleep(0.05)
    say("mode_set %s done" % mode)
