"""Workstation only. Build the local data file from an authorized source copy."""

from pathlib import Path
import hashlib, json, re, sys, tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent / "experimental"))
import p10

ARCHIVE = "9d1a90640f3a302817466e42bf4232bc4965641db1d442438e59d5086d91349e"
PREFIX = "linux-arm64-dream-udm-4.19.152-ui-alpine-udm/drivers/soc/alpine/HAL/drivers/serdes/al_hal_serdes_hssp_xtra_cfg_sgmii"


def build(source):
    data = {}
    with source.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
        if h.hexdigest() != ARCHIVE:
            raise ValueError("Unexpected source archive")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:gz") as archive:
            for mode, suffix in (("sgmii", "_156.h"), ("sgmii25", "_2_5g_156.h")):
                header = archive.extractfile(PREFIX + suffix).read().decode()
                writes = re.findall(
                    r"AL_SRDS_REG_PAGE_(\d+)_\w+,\s*AL_SRDS_REG_TYPE_PMA,\s*(\d+),\s*(\d+)\)",
                    header,
                )
                data[mode] = [
                    [7 if a == "0123" else int(a), int(b), int(c)] for a, b, c in writes
                ]
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != p10.PROFILE_SHA256:
        raise ValueError("Profile mismatch")
    return raw


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 -IB prepare.py /path/to/authorized-archive.tar.gz")
    data = build(Path(sys.argv[1]))
    target = Path(p10.__file__).with_name("profiles.json")
    if not target.exists():
        with target.open("xb") as f:
            f.write(data)
    p10.load_profiles(target)
    print("Local profile verified. Keep this file out of Git.")
