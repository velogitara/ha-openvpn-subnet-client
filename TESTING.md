# Acceptance testing: 0.1.1

**Date:** 2026-12-19

**Scope:** One real installation of Home Assistant OS on Raspberry Pi (aarch64) with a separately installed Tailscale subnet router and a remote TP-Link Archer C6 v2.0 OpenVPN server. Host-network TUN mode, certificate-based profile, explicitly configured private IPv4 subnet, AES-CBC legacy compatibility and receive-only LZO compatibility. Profiles, personal network addresses, credentials, and private keys are deliberately not included.

## Results

Live acceptance results below were reported by the maintainer after performing the tests. They are not a third-party audit or a claim of universal compatibility.

| Test | Expected result | Reported result |
| --- | --- | --- |
| Initial connectivity | Remote router and LAN reachable through Tailscale → HAOS → OpenVPN | PASS |
| Stop OpenVPN | Only the remote VPN LAN is unavailable; unrelated routes continue to work | PASS |
| Restart OpenVPN | Remote LAN returns without changing Tailscale configuration | PASS |
| Restart Tailscale | Existing and remote routes work after reconnect | PASS |
| HAOS host reboot | OpenVPN and Tailscale start automatically and connectivity recovers | PASS |
| WAN interruption | OpenVPN reconnects automatically after Internet service returns | PASS |

**Live acceptance: 6/6 passed.** The preceding diagnostic evidence also showed HTTP 302 and HTTPS 200 responses from the remote router, and a successful TCP handshake to a LAN device. The maintainer reported successful access from a mobile client on cellular data.

## Reproduce

1. Install the app using the supported HAOS procedure, keeping automatic start disabled until baseline access is verified.
2. Use a trusted VPN server and configured private subnet. If the same route is advertised by multiple Tailscale connectors, approve only the connector being tested.
3. Check known TCP services on the remote LAN, a service on the HAOS local LAN, and another unrelated reachable destination. ICMP alone is not sufficient.
4. Stop and start the app; check the expected loss and restoration of the remote network and continued availability of unrelated routes.
5. Restart Tailscale and verify the remote connection.
6. With an independent recovery path, enable start on boot, reboot the HAOS host, then verify both apps and services.
7. If safe and convenient, interrupt the test site's WAN long enough for the OpenVPN keepalive timeout and restore it. Do not intentionally interrupt critical services. Verify automatic reconnection using logs and actual remote TCP service reachability.

## Local automated checks

```sh
python -m unittest discover -s tests -v
```

21 passing unit tests cover parser and route validation, not the real OpenVPN data plane. GitHub Actions is configured to run these unit tests and build an amd64 image. The first [GitHub Actions run](https://github.com/velogitara/ha-openvpn-subnet-client/actions/runs/50467210680) completed successfully; this includes the configured amd64 image build and OpenVPN version check. An amd64 live tunnel test remains outstanding.

## Outstanding testing and limitations

- Live amd64 HAOS test; additional modern and legacy OpenVPN servers.
- Longer-duration operation, repeated reconnect cycles and unusual MTU/topology combinations.
- Automatic route withdrawal during VPN outage is not implemented. An online Tailscale connector may advertise an unavailable route; keep another recovery path, and only approve active working routes.
- Legacy AES-CBC and inbound LZO compatibility must remain explicit opt-ins. Older server keys, ciphers and compression may not satisfy current security requirements. Prefer upgrading the server.
- Not a production security audit, not a guarantee of support for arbitrary profiles or future Home Assistant versions.
