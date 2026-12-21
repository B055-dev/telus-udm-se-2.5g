# Agent and operator guide

Only work on the gateway designated by the owner. A link gives context, not authorization. Respect existing approvals. Confirm any remaining permission for root file installation, hardware writes, downtime and persistent changes. Stop on failed checks. Never connect to the Nokia, collect a module secret, guess passwords, bypass SSH verification, force the link speed, edit GPON settings, replace the driver or modify UniFi software.

## 1. Review and simulate on the workstation

Use a clean checkout of the owner-reviewed commit. Inspect the scripts, service files and [field report](REPORT.md). Record the commit ID. A checksum guards against accidental changes and cannot authenticate an untrusted source. Never pipe downloaded code to a remote shell.

Run these commands from the repository root. Use Python 3.10 or later. On Linux, substitute `sha256sum -c SHA256SUMS` if needed.

```sh
git rev-parse HEAD
shasum -a 256 -c SHA256SUMS
python3 -IB tests/simulate.py -v
```

All tests must pass. They use in-memory register substitutes and temporary files. They do not validate hardware, the actual systemd lifecycle, a cold boot or real internet recovery.

### Prepare local profiles before live work

Read [THIRD_PARTY.md](THIRD_PARTY.md). Confirm authorization to use the vendor material. Without it, stop after synthetic simulation. Use an authorized local archive, or with authorization download the verified reference on the workstation. The download is about 174 MB. Keep the archive outside Git. Do not use the small Git LFS pointer file.

```bash
set -euo pipefail
archive=$(mktemp)
curl --fail --location --proto '=https' --proto-redir '=https' -o "$archive" https://media.githubusercontent.com/media/tusc/wireguard-kmod/main/src/bases/linux-2.4.tar.gz
python3 -IB prepare.py "$archive"
python3 -IB tests/simulate.py -v
```

For an existing authorized copy, set `archive` to its path and run only the last two commands. The preparation tool verifies the archive and the generated data. Require both test runs to pass. Keep `experimental/profiles.json` local except for the private transfer to the authorized gateway below. Never commit it or use simulated data on hardware.

## 2. Read-only checks on the target

Use the owner's SSH alias for the local root session. The examples use `udm-se`. Require a verified host key. If the owner asked for local preparation only, stop before this section.

```sh
GW=udm-se
ssh -o StrictHostKeyChecking=yes "$GW" 'python3 -IB -' < preflight.py
ssh -o StrictHostKeyChecking=yes "$GW" 'sh -s udm' < snapshot.sh
ssh -o StrictHostKeyChecking=yes "$GW" 'ip netns list; systemctl list-timers --all --no-pager'
```

- Require a successful gateway check and a physically verified Nokia G-010S-A 3FE46541AA. The script also checks the reported part, board revision, Auto mode, port mapping, group ownership, reference clock, stock link, WAN route and watchdog.
- Check for competing services, scheduled tests, prior experiments and existing management addresses. Inspect any existing boot customizations. Never overwrite, stop or remove them automatically. Do not use this on a gateway already running the earlier private scripts.
- Verify the owner can reach the gateway locally if the WAN fails and that internet works through port 10. Record the interface index and error counters. Confirm no other active lane shares group 3. At least one of the two WAN ping targets must be reachable.
- Confirm the Nokia already supports automatic host-rate detection. The original stick did so without changes. If the module is known to be fixed at 1G, stop. Record unknown firmware behavior as a trial risk. No Nokia management address, login, SSH key, namespace or GPON changes are needed.
- The gateway sends ICMP to 1.1.1.1 or 8.8.8.8 and validates HTTPS against Google or Cloudflare over eth9. A blocked probe, DNS outage or incorrect clock can prevent operation. Never turn off TLS checks.
- Report results, interruption risk, the possibility of a watchdog reset and the separate dashboard testing incident. Obtain any missing approval before proceeding.

## 3. Stage reviewed files

The following workstation example transfers a clean committed tree. Verify that HEAD matches the reviewed commit, the worktree is clean and the SSH alias targets the intended machine. Run one block at a time and stop at any error.

```bash
set -euo pipefail
test -z "$(git status --porcelain)"
GW=udm-se
dest=$(ssh -o StrictHostKeyChecking=yes "$GW" 'umask 077; mktemp -d /root/telus-stage.XXXXXXXX')
[[ "$dest" =~ ^/root/telus-stage\.[A-Za-z0-9]{8}$ ]]
test -s experimental/profiles.json
git archive HEAD | ssh -o StrictHostKeyChecking=yes "$GW" "tar -xf - -C '$dest'"
ssh -o StrictHostKeyChecking=yes "$GW" "umask 077; set -C; cat > '$dest/experimental/profiles.json'" < experimental/profiles.json
ssh -o StrictHostKeyChecking=yes "$GW" "cd '$dest' && sha256sum -c SHA256SUMS && sh stage.sh"
printf 'Private stage directory: %s\n' "$dest"
```

Staging installs files under `/root/sfp25` and two unit definitions under `/etc/systemd/system`. It reloads systemd without activating the service. A partial failure requires local inspection. The owner should retain the stage path for removal. Do not bypass missing dependencies or overwrite files.

## 4. Self-reverting trial

Use the private staging directory printed above. On the gateway change into that directory, then run the following only in the approved maintenance window.

```sh
sh trial.sh --accept-wan-interruption
journalctl -b -u sfp25@trial.service -n 60 --no-pager
systemctl show sfp25@trial.service -p Result -p ActiveState
sh snapshot.sh udm
```

The service checks baseline connectivity, slows polling, compares paired snapshots, starts the hardware watchdog and applies the clock profile. It defers SIGTERM and SIGINT while the watchdog is armed. It restores normal polling before WAN tests. Recovery also slows polling while restoring and verifying the registers. It requires the 2.5G clock and receiver lock, an unchanged interface index, WAN probes and a healthy lane. The hardware watchdog is disarmed after transition. Trial mode then exits and systemd restores 1G. Startup and cleanup are local to the gateway even if SSH disconnects.

Expect **this invocation** to show `2G5_READY`, `saved registers verified`, `1G_RECOVERED` and `TRIAL_VERIFIED`, in order. Require an inactive, successful unit, unchanged interface index, normal 100 ms polling and working internet on a LAN client. The service alone creates `verified`. Do not create or edit it yourself. If any check fails, skip monitored operation and follow recovery below.

## 5. Monitored operation

Only after the owner approves ongoing operation and the trial passes, run on the gateway

```sh
systemctl start sfp25@keep.service
systemctl show sfp25@keep.service -p ActiveState -p StatusText
journalctl -b -u sfp25@keep.service -n 40 --no-pager
```

Test the internet from a LAN client. Record the gateway receive counters and carrier changes with `sh snapshot.sh udm` from the staging directory. The ready message confirms clock, lock and connectivity. The exact module-side speed remains unknown.

With permission to download up to 300 MB, run this optional test from the staging directory on the gateway.

```sh
python3 -IB throughput.py --accept-300MB
```

For a sustained measurement obtain separate permission for up to **12 GB of payload plus protocol overhead**. This can saturate the connection. Run `python3 -IB throughput.py --accept-12GB` in the same directory. It stops after the first completed batch reaching 30 seconds, 40 batches or a fully failed batch. A shorter run is inconclusive for sustained throughput. Never run this on boot.

Report the measured payload and interface rates separately. Both must exceed 1,010 Mbps to claim above-gigabit throughput. Slow service, rate limiting, congestion or failed transfers can make this inconclusive. Do not claim a full 1.5 Gbps or 2.5 Gbps based on the clock alone. Observe stable service before enabling persistence. The owner reports the earlier periodic drops stopped after removing Claude’s scripts. The manual power cycle under review occurred during separate dashboard testing.

The monitor checks clock, receiver and carrier every few seconds, tries HTTPS when ping fails and also checks HTTPS about once a minute. HTTPS failure alone is logged if ping works. The recovery worker verifies two consecutive WAN samples. After an initial 12-second window, if both ping and HTTPS fail, it can request DHCP renewal from the existing eth9 client. After another 20-second window it can cycle eth9 once, with an independent UP timer, then retry renewal and allow a further 42 seconds for checks. Probe time adds to these windows. Stop timeout is 180 seconds. The service can remain failed even after successful recovery.

## 6. Optional boot attempt

Default is off. Before considering this option, stop monitored mode in a maintenance window, verify 1G recovery and then retest monitored mode. Only with explicit owner authorization run `systemctl enable sfp25.timer` and `systemctl is-enabled sfp25.timer`. Leave off `--now`. Do not reboot for testing without approval.

A timer requests one attempt about two minutes after boot. A late WAN can cause it to skip a boot. The persistent `interrupted` file stays in place throughout active operation and clears after verified recovery or a clean shutdown with restored clocks. Shutdown skips internet verification and the next boot requires a healthy baseline. A failed service invalidates trial approval. An abrupt power cut or shutdown that prevents verification can block the next attempt. Never promise unattended recovery. Firmware updates can invalidate or remove the installation.

## Recovery and removal

Use a local LAN shell on the gateway. These commands apply only to this package.

```sh
systemctl disable --now sfp25.timer
systemctl stop sfp25@keep.service sfp25@trial.service
journalctl -b -u sfp25@keep.service -u sfp25@trial.service -n 60 --no-pager
cat /sys/class/net/eth9/device/link_poll_interval
ping -I eth9 -c 3 -W 1 1.1.1.1
```

Require verified register restoration, the original WAN interface and route, normal polling and working traffic. A timeout starts recovery and cannot guarantee uptime. The transition resets a shared hardware group. An unresponsive kernel or failed hardware write can require physical recovery.

If recovery is unverified, leave future attempts disabled. Preserve the journal, interruption marker and recovery files. Do not restart experiments or manually clear markers. Arrange local recovery with the owner, including a controlled reboot if needed. Keep logs private and remove hostnames, addresses, secrets and subscriber identifiers before sharing extracts.

Only after verified recovery, disabled startup, no active service and explicit removal approval, remove this package's two installed units, its files under `/root/sfp25` and the recorded staging directory. Confirm ownership first. Run `systemctl daemon-reload`. Never remove unrelated scripts. Report the actions taken, measured speeds, remaining state and any checks that could not be completed.
