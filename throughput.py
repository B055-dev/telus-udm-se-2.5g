"""Optional eth9 download. Does not read or write hardware registers."""

import subprocess
import sys
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor


def download(_):
    try:
        result = subprocess.run(
            [
                "curl",
                "-q",
                "--noproxy",
                "*",
                "--interface",
                "eth9",
                "-4",
                "--max-time",
                "12",
                "-fsS",
                "-w",
                "%{size_download}",
                "-o",
                "/dev/null",
                "https://speed.cloudflare.com/__down?bytes=50000000",
            ],
            stdout=subprocess.PIPE,
            timeout=15,
            check=True,
        )
        size = int(result.stdout)
        return size if size == 50_000_000 else 0
    except (subprocess.SubprocessError, ValueError):
        return 0


if __name__ == "__main__":
    options = {"--accept-300MB": (1, 0), "--accept-12GB": (40, 30)}
    if len(sys.argv) != 2 or sys.argv[1] not in options:
        sys.exit("Choose --accept-300MB or --accept-12GB for the 30s test")
    batches, duration = options[sys.argv[1]]

    def active():
        subprocess.run(
            ["systemctl", "is-active", "--quiet", "sfp25@keep.service"], check=True
        )

    active()
    counter = Path("/sys/class/net/eth9/statistics/rx_bytes")
    before = int(counter.read_text())
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=6) as pool:
        size = 0
        for batch in range(batches):
            received = sum(pool.map(download, range(6)))
            size += received
            if not received:
                break
            if time.monotonic() - start >= duration:
                break
            active()
    elapsed = time.monotonic() - start
    delta = int(counter.read_text()) - before
    active()
    payload = size * 8 / elapsed / 1e6
    wan = delta * 8 / elapsed / 1e6
    print(
        f"{size} bytes over {elapsed:.3f}s, payload {payload:.1f} Mbps, eth9 {wan:.1f} Mbps"
    )
    if elapsed < duration:
        sys.exit("Inconclusive. Download cap or request failure before 30 seconds.")
    if min(payload, wan) <= 1010:
        sys.exit("Inconclusive. No proof of throughput above 1 Gbps.")
    print("Observed traffic above 1 Gbps. Exact ONT link rate unavailable.")
