# Validation and release checklist

The public package remains experimental. No live test was performed for this release. Only the original private implementation produced the field measurements.

## Offline checks

Run `sh checks.sh` from the checkout. This verifies the executable manifest, shell syntax and simulations. The suite uses synthetic data when the local profile is absent. After authorized preparation, repeat with the verified actual data and simulated hardware. No root access or network device is needed. The executable manifest excludes Markdown so a prose edit does not require hash changes. Regenerate after reviewing code changes with `sh checks.sh --refresh`. A trusted commit remains essential.

Tests cover the transition and trial approval, interrupted starts, repeated register reads, slow polling, SIGTERM while the watchdog is mocked, recovery failure, DHCP targeting, the independent UP timer and a failed DOWN command. They cannot prove exclusive register access or hardware recovery.

## Hardware evidence still needed

Use a supervised maintenance window with independent LAN access, a backup and an on-site operator. Do not deliberately interrupt a production WAN for these checks. Follow AGENTS.md first. On a separate matching test setup record the following without publishing subscriber information.

| Check | Evidence required |
|---|---|
| Trial and return | Matching register snapshots, 100 ms polling, watchdog inactive, two working WAN checks and LAN internet |
| Sustained transfer | At least 30 seconds, payload rate, eth9 rate, errors and elapsed time. Keep a shorter run labeled as a burst. |
| Monitored stop and clean boot | Correct timer activation, single controller, successful restoration and fresh 1G baseline on restart |
| DHCP and link recovery | On a test circuit observe renewal, one bounded eth9 cycle if needed, independent UP, lease, route, HTTPS, ping and LAN recovery |
| Persistent failure | Trial permission invalidated, recovery markers retained, no automatic retry after unverified recovery |

Stop on any unexplained reset or failed restoration. Keep the logs and document which steps were actually observed. A passing simulation cannot certify a production installation.
