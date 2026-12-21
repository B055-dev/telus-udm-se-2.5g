# TELUS GPON at 2.5G on the UDM SE with a Nokia G-010S-A

**Experimental · One original installation · No hardware changes**

The original gateway received **525 MB in 3.26 seconds** with the Nokia directly in port 10. The ONT reported a 2.5 Gbps host link and the transfer averaged 1.29 Gbps. UniFi continued to show 1 Gbps. [Read the measurements and limitations](REPORT.md).

> [!WARNING]
> A later internet outage required a manual power cycle. The cause is unresolved. These scripts use privileged hardware writes to reset a four-lane SerDes group. A failed attempt can interrupt the WAN or hang the gateway. Have a current backup and someone on site who can recover the router. The revised package has only been tested in simulation. No one has established that it can guarantee recovery within 30 seconds.

## Give this repository to an AI agent

Paste the GitHub URL and this prompt into a terminal-capable agent. A chat assistant without access to your local network can explain the steps but cannot operate the gateway.

> Read README.md, AGENTS.md and REPORT.md at this repository. Review the code and run the offline tests first. Use my authorized local SSH connection for read-only compatibility checks. Stop on any mismatch or existing experiment. Explain the risks and get my approval before staging, storing a credential or changing port 10. Run the self-reverting trial first. Verify Nokia status 5 and a working return to status 4. Only after I approve, start monitored 2.5G. Leave boot activation off unless I request it. Never ask for secrets in chat.

## What this requires

- **Gateway** — UDM SE EA2C revision 26, UniFi OS 6.0.19, kernel 4.19.152-ui-alpine and al_eth 3.5.3. Only this configuration is targeted.
- **Module** — A TELUS-provisioned Nokia G-010S-A, part 3FE46541AA, with TBI autodetect already enabled, a working authorized ONTUSER login and a trusted host key.
- **Baseline** — Internet already works at 1 Gbps with the stick directly in port 10, link speed on Auto. The scripts do not provision TELUS service or repair an offline ONT.
- **Recovery** — Local management through a separate LAN connection, root SSH, physical access and a maintenance window. Avoid running from the WAN.

The change affects the electrical connection between the Nokia and the gateway. It leaves TELUS credentials, optical power, GPON registration and the module's boot settings alone. It does not add a native 2.5G dropdown.

## Installation and rollback

Follow the [step-by-step guide](AGENTS.md) in order. There is no remote one-line installer.

| Phase | What runs | Expected outcome |
|---|---|---|
| Inspect | [Simulator](tests/simulate.py), [preflight](preflight.py) and [snapshots](snapshot.sh) | No speed changes |
| Stage | [stage.sh](stage.sh) | Installs the reviewed files. Starts no clock service. |
| Test | [trial.sh](trial.sh) | Brief 2.5G test, then automatic return to 1G even on success |
| Keep | [systemd service](experimental/sfp25@.service) | Requires successful trial and recovery. Monitors the WAN while active. |
| Boot | [Optional timer](experimental/sfp25.timer) | One attempt about two minutes after boot if explicitly enabled |

The [supervisor](experimental/boot.py) checks the Nokia over a [temporary network namespace](experimental/management.sh). The [clock helper](experimental/p10.py) applies the profile while leaving the WAN interface attached. Systemd runs the restore handler even if the monitor exits. A persistent marker blocks a fresh start after an interrupted transition or unverified recovery.

The original experiment saved 147 register values. This revision adds four receiver polarity values and checks all 151 during restoration. It records loss of the monitored WAN as a failure even when recovery succeeds. The restore check also requires Nokia status 4, an unchanged interface index, the WAN address and route, and a successful external ping before recording recovery.

The main process has a **28-second startup timeout**. While running, persistent ping, carrier or lane-clock failure triggers fallback after about 18–25 seconds under normal scheduling. These times describe when rollback starts. The link can take longer to recover. A hardware watchdog can reset the gateway during the transition. The running monitor depends on a responsive OS.

## If connectivity fails

From a local gateway shell, disable future attempts and stop the installed service. If this installation is absent, leave other services alone.

```sh
systemctl disable --now sfp25.timer
systemctl stop sfp25@keep.service sfp25@trial.service
journalctl -b -u sfp25@keep.service -u sfp25@trial.service -n 60 --no-pager
```

Look for `1G_RECOVERED`, then confirm internet access from a LAN client. A successful stop alone is insufficient. Follow [recovery guidance](AGENTS.md#recovery-and-removal) if the WAN is still down. Never erase the interruption marker to force another attempt.

## Scope and provenance

The package is an adaptation of a private experiment. The [report](REPORT.md) identifies the older Annapurna code used for research. Clock parameters and sequencing were adapted from a local helper. Review their provenance and redistribution rights before publishing or licensing the code. The diagnostic output and issue reports should omit credentials, addresses, serial numbers and subscriber data.
