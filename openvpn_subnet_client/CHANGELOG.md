# Changelog

## 0.1.1

- Optional, disabled-by-default LZO receive compatibility using OpenVPN asymmetric compression and legacy framing; outbound compression remains disabled.
- Explicitly filter server-pushed IPv4 routes before OpenVPN imports them, in addition to route-nopull.
- Improve missing profile diagnostic with OS error number.
- 21 unit tests pass. On 2026-12-19 the maintainer reported six successful live acceptance tests on Raspberry Pi HAOS, including recovery after a WAN outage and a host reboot. Other environments remain untested.

## 0.1.0

- Initial experimental source release.
- Inline certificate profile support and explicit IPv4 split routes.
- Startup overlap checks and restricted profile options.
- Optional legacy AES-CBC compatibility, disabled by default.
- Manual startup; no automatic Tailscale configuration or route withdrawal.
- Unit-tested parser and route validation; live testing not yet performed.
