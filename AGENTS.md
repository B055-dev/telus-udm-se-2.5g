# Agent and operator guide

Only work on the gateway designated by the owner. A link gives context, not authorization. Respect existing approvals. Confirm any remaining permission for root file installation, the stored ONT secret, hardware writes, downtime and persistent changes. Stop on failed checks. Do not guess passwords, bypass SSH verification, force the link speed, edit GPON settings, replace the driver or modify UniFi software.

## 1. Review and simulate on the workstation

Use a clean checkout of the owner-reviewed commit. Inspect the scripts, service files and [field report](REPORT.md). Record the commit ID. A checksum guards against accidental changes and cannot authenticate an untrusted source. Never pipe downloaded code to a remote shell.

Run these commands from the repository root. Use Python 3.10 or later. On Linux, substitute `sha256sum -c SHA256SUMS` if needed.

```sh
git rev-parse HEAD
shasum -a 256 -c SHA256SUMS
python3 -IB tests/simulate.py -v
```

All tests must pass. They use in-memory register substitutes and temporary files. They do not validate hardware, the actual systemd lifecycle, a cold boot or real internet recovery.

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
- Require an independently verified Nokia SSH host key and an existing authorized login on 192.168.1.10. If either is missing, stop. Do not enroll an unverified key. A previously trusted OpenSSH known_hosts file containing only the module entry is suitable.
- Report results, interruption risk, the possibility of a watchdog reset and the unresolved outage. Obtain any missing approval before proceeding.

## 3. Stage reviewed files

The following workstation example transfers a clean committed tree. Verify that HEAD matches the reviewed commit, the worktree is clean and the SSH alias targets the intended machine. Run one block at a time and stop at any error.

```bash
set -euo pipefail
test -z "$(git status --porcelain)"
GW=udm-se
dest=$(ssh -o StrictHostKeyChecking=yes "$GW" 'umask 077; mktemp -d /root/telus-stage.XXXXXXXX')
[[ "$dest" =~ ^/root/telus-stage\.[A-Za-z0-9]{8}$ ]]
git archive HEAD | ssh -o StrictHostKeyChecking=yes "$GW" "tar -xf - -C '$dest'"
ssh -o StrictHostKeyChecking=yes "$GW" "cd '$dest' && sha256sum -c SHA256SUMS && sh stage.sh"
printf 'Private stage directory: %s\n' "$dest"
```

Staging installs files under `/root/sfp25` and two unit definitions under `/etc/systemd/system`. It reloads systemd without activating the service. A partial failure requires local inspection. The owner should retain the stage path for removal. Do not bypass missing dependencies or overwrite files.

## 4. Provision private files

Copy only the owner's verified Nokia OpenSSH known_hosts entry into `/root/sfp25/known_hosts`. This example expects a local **single-entry** file named by the owner in the variable `NOKIA_HOSTS`, outside the checkout.

```sh
ssh-keygen -F 192.168.1.10 -f "$NOKIA_HOSTS" >/dev/null &&
ssh -o StrictHostKeyChecking=yes "$GW" 'umask 077; set -C; cat > /root/sfp25/known_hosts' < "$NOKIA_HOSTS"
```

After physical verification, the owner can enter the password in a private interactive Bash session on the gateway. Do not record the session or pass the password as a command argument. The service uses a root-only file containing the password in plaintext. Keep it out of backups shared with others.

```bash
set +x
umask 077
cd /root/sfp25 || exit 1
set -C
printf '%s\n' 'G-010S-A 3FE46541AA' > module
read -rs -p 'Nokia password: ' pw && test -n "$pw" && printf '%s\n' "$pw" > ont
unset pw
printf '\n'
chmod 600 module known_hosts ont
```

The service temporarily adds an isolated macvlan on eth9 with address 192.168.1.2/24. Its SSH options apply only to the ONT session. It opens no dashboard listener and adds no main routing table entry.

## 5. Self-reverting trial

Use the private staging directory printed above. On the gateway change into that directory, then run the following only in the approved maintenance window.

```sh
sh trial.sh --accept-wan-interruption
journalctl -b -u sfp25@trial.service -n 60 --no-pager
systemctl show sfp25@trial.service -p Result -p ActiveState
sh snapshot.sh udm
```

The service checks Nokia status 4, saves the clock state and starts the hardware watchdog. It temporarily changes link polling and applies the clock profile. It requires status 5, an unchanged interface index, WAN probes and a healthy lane. The hardware watchdog is disarmed after transition. Trial mode then exits and systemd restores 1G. Startup and cleanup are local to the gateway even if SSH disconnects.

Expect **this invocation** to show `2G5_READY`, `saved registers verified`, `1G_RECOVERED` and `TRIAL_VERIFIED`, in order. Require an inactive, successful unit, unchanged interface index, normal 100 ms polling and working internet on a LAN client. The service alone creates `verified`. Do not create or edit it yourself. If any check fails, skip monitored operation and follow recovery below.

## 6. Monitored operation

Only after the owner approves ongoing operation and the trial passes, run on the gateway

```sh
systemctl start sfp25@keep.service
systemctl show sfp25@keep.service -p ActiveState -p StatusText
journalctl -b -u sfp25@keep.service -n 40 --no-pager
```

Verify a fresh Nokia reading while the service is active. This checks the module without writing clock registers.

```sh
cd /root/sfp25 && python3 -IB -c 'import sys; sys.path.insert(0,"/root/sfp25"); import boot; boot.nokia(5)'
```

Check WAN traffic and internet from a LAN client. The service's ready message reflects the startup check. The ongoing monitor samples carrier, the lane clock and a ping to either 1.1.1.1 or 8.8.8.8. It does not continuously query the ONT. ICMP filtering or an ISP outage can trigger rollback. If the monitor reports failure, recovery can succeed while the service remains failed. Investigate before retrying.

## 7. Optional boot attempt

Default is off. Before considering this option, stop monitored mode in a maintenance window, verify 1G recovery and then retest monitored mode. Only with explicit owner authorization run `systemctl enable sfp25.timer` and `systemctl is-enabled sfp25.timer`. Leave off `--now`. Do not reboot for testing without approval.

A timer requests one attempt about two minutes after boot. A late WAN can cause it to skip a boot. The persistent `interrupted` file stays in place throughout active operation and clears only after verified recovery. An abrupt power cut or shutdown that prevents verification can block the next attempt. Never promise unattended recovery. Firmware updates can invalidate or remove the installation.

## Recovery and removal

Use a local LAN shell on the gateway. These commands apply only to this package.

```sh
systemctl disable --now sfp25.timer
systemctl stop sfp25@keep.service sfp25@trial.service
journalctl -b -u sfp25@keep.service -u sfp25@trial.service -n 60 --no-pager
cat /sys/class/net/eth9/device/link_poll_interval
ping -I eth9 -c 3 -W 1 1.1.1.1
```

Require verified register restoration, Nokia 4, the original WAN interface and route, normal polling and working traffic. A timeout starts recovery and cannot guarantee uptime. The transition resets a shared hardware group. An unresponsive kernel or failed hardware write can require physical recovery.

If recovery is unverified, leave future attempts disabled. Preserve the journal, interruption marker and recovery files. Do not restart experiments or manually clear markers. Arrange local recovery with the owner, including a controlled reboot if needed. Keep logs private and remove hostnames, addresses, secrets and subscriber identifiers before sharing extracts.

Only after verified recovery, disabled startup, no active service and explicit removal approval, remove this package's two installed units, its files under `/root/sfp25` including the stored password and the recorded staging directory. Confirm ownership first. Run `systemctl daemon-reload`. Never remove unrelated scripts. Report the actions taken, measured speeds, remaining state and any checks that could not be completed.
