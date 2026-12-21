# TELUS 2.5G on UDM SE with a Nokia G-010S-A

Use the TELUS GPON stick directly in SFP+ port 10. **Only the UDM SE needs SSH access.** The software changes the gateway clock, checks receiver lock and tests the WAN. It never signs in to the Nokia, stores a module password or changes GPON settings.

One short router-only burst transferred 300 MB in 2.039 seconds, averaging **1.18 Gbps**. UniFi can still display 1 Gbps. The [field report](REPORT.md) explains the original measurements and outage.

> [!WARNING]
> Experimental hardware writes via /dev/mem reset a four-lane SerDes group. They can interrupt the WAN or hang the gateway. The only reported manual power cycle for this issue occurred during separate UniFi dashboard integration testing. This packaged version has passed offline simulations only. Use a backup, an independent local LAN connection and someone on site who can recover the gateway. Recovery cannot be guaranteed.

## Reliability update

The owner reports that the recurring 10–15 minute drops stopped after removing the earlier scripts Claude had installed. The only reported outage of this kind requiring a power cycle occurred during separate UniFi dashboard integration testing. The logs do not isolate the trigger. This project leaves UniFi dashboard code alone.

## Paste into your AI agent

Use a terminal-capable agent with local access to the gateway. Replace the SSH alias if needed. A browser-only assistant can review the project and guide you through the steps.

> Help me set up https://github.com/B055-dev/telus-udm-se-2.5g on my UDM SE. Read AGENTS.md, README.md and REPORT.md. Use only my authorized gateway SSH alias udm-se. Never access the Nokia management interface. Review THIRD_PARTY.md, prepare the pinned profiles locally only if authorized, run offline tests and perform read-only checks first. Stop on any mismatch. Explain the risk and confirm my authorization for WAN interruption before installing and running the self-reverting trial. Verify internet recovery from both the gateway and LAN. After a successful trial, help me enable monitored mode, measure throughput and optionally enable boot startup. Do not request passwords in chat.

## Exact target

- UDM SE EA2C revision 26, UniFi OS 6.0.19, kernel 4.19.152-ui-alpine and al_eth 3.5.3.
- TELUS-provisioned Nokia G-010S-A, part 3FE46541AA, already capable of automatic host-rate detection. The software cannot configure or directly verify that capability.
- Working IPv4 internet at 1G on port 10 (eth9) set to Auto. A plan above 1 Gbps is needed to demonstrate higher throughput.
- An authorized copy of the [reference source](THIRD_PARTY.md) for local preparation. The agent guide includes the download and verification steps. No Nokia login is involved. Simulations can run without this archive.
- Clean stock configuration. Existing experiments, including the original private installation, are incompatible. Never install two clock controllers.

## How it works

Follow [AGENTS.md](AGENTS.md) for the actual commands. A link alone never runs code.

| Phase | Result |
|---|---|
| [Inspect](preflight.py) | Check the supported board, driver, WAN, module part, lane assignment and watchdog |
| [Stage](stage.sh) | Install reviewed files and inactive systemd units |
| [Trial](trial.sh) | Try 2.5G, always return to 1G and verify service twice before allowing monitored operation |
| [Monitor](experimental/boot.py) | Check carrier, receiver lock, clock, ping and periodic HTTPS |
| [Measure](throughput.py) | Optional 300 MB burst or 30-second test capped at 12 GB on eth9 |
| [Boot](experimental/sfp25.timer) | Optional single attempt about two minutes after startup |

Polling slows to 2,000 ms before reading the baseline and during restoration. The script tries up to three pairs of reads, returns polling to 100 ms and stops on persistent mismatches. Slower polling cannot exclude concurrent driver activity. During the short hardware watchdog section, SIGTERM and SIGINT are deferred until the disarm and close attempt. A hung process, forced kill or disarm failure may still reset the gateway.

The main process has a 28-second startup timeout. Detected runtime failures trigger rollback after at least 18 seconds since the last healthy sample. HTTPS is checked about once a minute and when ping fails. During monitoring, HTTPS failure alone is logged while ping still works. Startup and recovery require both. These intervals do not bound total downtime.

Systemd runs recovery locally even if the SSH session drops. The [helper](experimental/p10.py) restores the 1G profile. The supervisor verifies 151 saved register values, the interface identity, address, route, ping and HTTPS. When both external probes fail it can request DHCP renewal, then cycle only eth9 once with a separate timer to bring it back up. An unverified recovery blocks further attempts. The hardware watchdog can reset the router during a transition.

## Stop and recover

On the gateway, for this installation only, run

```sh
systemctl disable --now sfp25.timer
systemctl stop sfp25@keep.service sfp25@trial.service
journalctl -b -u sfp25@keep.service -u sfp25@trial.service -n 60 --no-pager
```

Look for `1G_RECOVERED` in the latest run and test from a LAN client. If offline, follow [local recovery](AGENTS.md#recovery-and-removal). Never clear an interruption marker to force a retry.

This independent experiment adapts a private helper. See the [research sources and limitations](REPORT.md). Keep subscriber details, addresses, serial numbers and credentials out of issues.


## License and validation

[MIT](LICENSE) covers original contributions only. Read [third-party notices](THIRD_PARTY.md) before preparing the two vendor profiles. Generated profile files are excluded from version control. See [validation](VALIDATION.md) for offline tests and outstanding hardware checks.
