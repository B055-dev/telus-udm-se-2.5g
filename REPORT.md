# Beyond 1 Gbps on TELUS GPON with a Nokia G-010S-A and UniFi Dream Machine SE

A TELUS-supplied Nokia G-010S-A connected directly to SFP+ port 10 of a UDM SE established a **2.5 Gbps full-duplex link** to the gateway. During a short download test, the gateway received **525 MB in 3.26 seconds**, averaging **1.29 Gbps**. UniFi continued to display 1 Gbps.

> [!WARNING]
> **Experimental result from one installation.** The only reported power cycle for the outage under review occurred during separate UniFi dashboard integration testing. Logs did not identify the trigger. Automatic recovery worked in controlled tests, but a 30-second timeout did not establish a guarantee of service recovery. The commands on this page are read-only. The separate experimental scripts change gateway hardware state. See [the installation guide](AGENTS.md) before considering them.

## What was unlocked

The TELUS plan provided 1.5 Gbps downstream. The original Nokia module was already registered on the TELUS fiber network. When moved from the TELUS gateway to the UDM SE, the module initially connected to the UDM at 1 Gbps. That electrical link limited how much of the plan the gateway could use.

```text
TELUS fiber ── GPON ── Nokia G-010S-A ── electrical host link ── UDM SE port 10
                       optical terminal       1G → 2.5G
```

The experiment changed the clock profile on the **UDM side of the electrical link**. The Nokia was already set to detect the host rate automatically. Its serial number, subscriber credentials, optical settings and TELUS provisioning were left unchanged. The setup used the original module directly, without an external converter, switch, custom kernel or replacement driver.

## Tested equipment

| Component | Observed configuration |
|---|---|
| Internet service | TELUS GPON, 1.5 Gbps downstream |
| Optical network terminal (ONT) | Nokia G-010S-A, part number `3FE46541AA` |
| Nokia diagnostic utilities | Lantiq ONU and optic 7.5.1.0 |
| Gateway | UniFi Dream Machine SE, board revision 26, AL324 |
| Software | UniFi OS 6.0.19, Network 11.1.61, kernel `4.19.152-ui-alpine`, driver `al_eth` 3.5.3 |
| WAN interface | Port 10, `eth9`, PCI `0000:00:00.0` |
| Serializer/deserializer (SerDes) | Group 3, lane 2, 156.25 MHz reference clock. Lane 2 was the only active lane in the group. |

[Ubiquiti lists the UDM SE SFP+ ports at 1G and 10G](https://techspecs.ui.com/unifi/cloud-gateways/udm-se). The 2.5G result below applies to this particular combination of board, firmware and module. The [Nokia G-010S-A community reference](https://hack-gpon.org/ont-nokia-g-010s-a/) describes the module's host interface options.

## How the link reached 2.5 Gbps

The successful experiment kept the existing WAN interface attached and preserved its working 1000BASE-X framing. A temporary helper applied the Annapurna Labs 2.5G SerDes clock profile while the Nokia remained in TBI autodetect mode.

1. **Establish a baseline.** The Nokia reported `mode=15` and `link_status=4`. The gateway had a working WAN address, route and internet access. The helper recorded 147 physical-layer register values for restoration.
2. **Change the clock profile.** The helper temporarily slowed link polling, applied the 156.25 MHz reference-clock variant of the SGMII 2.5G profile, then restored the normal 100 ms polling interval. The WAN interface retained its original index.
3. **Verify both ends.** The Nokia reported `link_status=5` on five consecutive samples. Traffic passed through the WAN. A timed return to 1G restored the saved register values and the Nokia reported `link_status=4` again.
4. **Repeat under load.** A subsequent run held 2.5G with normal polling enabled. Parallel downloads to the gateway exceeded 1 Gbps.

The helper used privileged physical-memory writes. The profile reinitializes a group of four lanes. Slowing polling does not prevent the driver from accessing that group concurrently. A mismatched board or clock profile could disrupt other interfaces or leave the gateway unresponsive.

## Router-only follow-up

During separate dashboard integration testing, a previous boot log showed the old monitor detecting a fault and restoring the saved 1G registers. WAN health then remained down until power cycling. The old service could exit successfully without testing internet recovery. The log did not isolate the original trigger. On the next boot a module SSH host-key mismatch prevented the older startup script from running. That separate event explains the missed startup.

A subsequent router-only run applied the profile without a Nokia login. The gateway reported the expected lane clock and receiver lock. Concurrent HTTPS transfers delivered 300,000,000 bytes in 2.039 seconds, about **1,177 Mbps** of payload. The eth9 counter measured about 1,232 Mbps. This independently demonstrated above-gigabit throughput on that setup. The exact module-side speed was unavailable in that run.

The packaged implementation adds a reversible trial, 151-value snapshot, double WAN confirmation, conditional DHCP renewal and a bounded eth9 reset. It is adapted from the private router implementation. The public package has only been exercised in simulation. Its boot and recovery behavior still need hardware validation.

## How to verify throughput

Use [the optional gateway test](throughput.py) as described in [AGENTS.md](AGENTS.md). Historical Nokia readings in this report came from the original experiment. The current workflow uses gateway measurements alone.

On the **UDM SE**, the following commands show the driver's view and the interface counters. The interface name below is specific to the tested unit.

```sh
ethtool eth9
ip -s link show dev eth9
cat /sys/class/net/eth9/carrier_down_count
```

Linux and UniFi both continued to report 1000 Mbps after the switch. The working explanation is that the driver retained its original speed setting while the physical clock changed underneath it. The Nokia's live reading and the measured transfer rate provide independent evidence of the faster link.

## Performance and limitations

| Measurement | Result |
|---|---:|
| Nokia host link | 2.5 Gbps full duplex |
| Successful HTTPS payload | 525 MB |
| Elapsed time | 3.26 seconds |
| Average payload rate | 1.29 Gbps |
| Highest one-second WAN receive-counter sample | 1.59 Gbps |

The average uses decimal units, calculated as `525 × 8 ÷ 3.26 ≈ 1,288 Mbps`. Some Cloudflare requests were rate-limited with HTTP 429. The one-second peak measures interface traffic, while the average measures successful download payload. The test demonstrated throughput above 1 Gbps. It did not establish sustained 1.5 Gbps service, upload speed or the throughput of a connected client.

## Approaches that failed

| Attempt | Observed result |
|---|---|
| Select 10G on port 10 | No usable link with this module. |
| Force 2500 Mbps through `ethtool` | The WAN dropped. Recovery took longer than the rollback interval. |
| Detach and reattach the PCI driver | DHCP offers appeared in captures, but UniFi did not resume normal WAN service until a reboot. |
| Use a static 2.5G MAC configuration | Carrier appeared up while no inbound frames arrived. |

An [older UDM kernel source archive](https://github.com/tusc/wireguard-kmod/blob/main/src/bases/linux-2.4.tar.gz) offers a possible explanation. Under `drivers/net/ethernet/al/`, the optical path in `al_mod_init_eth_lm.c` groups forced rates above 1 Gbps into a 10G branch. Separately, `al_mod_hal_serdes_hssp_init.c` contains a dedicated 2.5G group initializer with two reference-clock variants. The archive is from a different build, so these findings cannot establish the exact behavior of the installed firmware.

## Reliability and recovery

### Recurring drops resolved on the original installation

The owner reports that the 10–15 minute drops stopped once the earlier scripts installed by Claude were removed. The owner has not reported that pattern returning with the standalone host-clock setup. The observation establishes the sequence of events without identifying a specific offending command.

### Power cycle during dashboard testing

So far the owner has seen the outage requiring a manual power cycle only while testing integration into the UniFi dashboard. The standalone package contains no dashboard integration. The log records the old rollback and continued WAN failure. It does not identify the initiating fault. The PCI detach experiment listed above was a separate driver test and is also outside this package.

A controlled rollback restored 1G in the earlier private experiment. Pings were lost during speed transitions. These observations do not validate the new public supervisor. See the [test plan](VALIDATION.md) for the remaining work.
