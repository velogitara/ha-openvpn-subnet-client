<p align="center">
  <img src="openvpn_subnet_client/icon.png" width="128" alt="OpenVPN Subnet Client">
</p>

# OpenVPN Subnet Client for Home Assistant OS

**English 🇬🇧 · [Русская версия / Russian 🇷🇺](README.ru.md)**

[![GitHub Actions](https://github.com/velogitara/ha-openvpn-subnet-client/actions/workflows/check.yml/badge.svg)](https://github.com/velogitara/ha-openvpn-subnet-client/actions/workflows/check.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**0.1.1 — tested experimental preview.** A small OpenVPN client for remote LAN access from Home Assistant OS and, optionally, an existing Tailscale subnet router.

Rather than route all Internet traffic through a VPN, this app installs only explicitly configured private IPv4 destinations. It uses a host-network TUN interface so other host-network services can use the same routing table. It does not install or configure Tailscale.

[Configuration and troubleshooting](openvpn_subnet_client/DOCS.md) · [Acceptance tests](TESTING.md)

## Status

- aarch64 and amd64 build targets. Version 0.1.1 passed all six maintainer-reported live acceptance tests on one Raspberry Pi HAOS installation using a TP-Link Archer C6 v2.0 OpenVPN server. See [TESTING.md](TESTING.md). Other servers and amd64 still need live verification.
- Certificate-based OpenVPN profiles with embedded CA, certificate and key.
- Explicit split routes; checks for existing overlapping host routes/interfaces at startup.
- No automatic VPN-dependent Tailscale route withdrawal (planned; keep a recovery path).
- No default gateway, DNS, public ingress, firewall or global IP-forwarding changes by this app.
- Start on boot is off by default. No credentials included.
- Does not support TAP, external certificate files, password-only authentication, outgoing compression, IPv6 subnet routing or full-tunnel operation. Optional inbound legacy LZO compatibility is off by default and carries residual compression security risks.

## Installation via GitHub

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fvelogitara%2Fha-openvpn-subnet-client)

Or open the Home Assistant app/add-on store, choose Repositories from the menu, and add:

```text
https://github.com/velogitara/ha-openvpn-subnet-client
```

Select OpenVPN Subnet Client and install it. The app builds locally. After installation, put the trusted certificate-based profile in the installed app's own configuration folder under the Samba `addon_configs` (or `app_configs`) share. Find the directory ending in `_openvpn_subnet_client`; the prefix depends on installation source. Follow the configuration steps below.

If migrating from a locally installed app, back up its private profile and options first. Do not start both instances simultaneously. Verify the new instance before removing the old one.

## Local installation

1. Copy the directory `openvpn_subnet_client` into the Home Assistant local apps/add-ons directory (the Samba `addons` share, or `/addons` from a terminal with access to it).
2. In Settings → Apps (Add-ons) → Install app (Add-on Store), refresh/check for updates; select **OpenVPN Subnet Client** under local apps and install it.
3. Copy a trusted exported profile to the app's own configuration share (commonly `addon_configs/local_openvpn_subnet_client/client.ovpn`). Never put a real profile in this source repository.
4. Configure the app with your actual destination:

```yaml
profile_file: client.ovpn
routes:
  - 192.168.50.0/24
allow_legacy_aes_cbc: false
allow_legacy_lzo_receive: false
```

5. Start manually. Inspect the log for `Initialization Sequence Completed` and verify the remote service and the normal local connection before enabling boot.
6. If integrating Tailscale, follow DOCS.md, verify host routing first, and approve only the intended subnet. The OpenVPN server must allow access to the LAN, and forwarding/return traffic must work.

The app needs host networking, NET_ADMIN and /dev/net/tun. Keep protection on unless a specific, understood permission problem requires a change. Do not experiment with remote-only machines without an independent recovery path.

## Development

```sh
python -m unittest discover -s tests -v
docker build -t ha-openvpn-subnet-client:dev openvpn_subnet_client
docker run --rm --entrypoint openvpn ha-openvpn-subnet-client:dev --version
```

The 21 unit tests check Python profile/route validation and generated compatibility options; they do not validate real OpenVPN negotiation or HAOS networking. The initial [GitHub Actions run](https://github.com/velogitara/ha-openvpn-subnet-client/actions/runs/50467210680) completed successfully, covering these unit tests, an amd64 image build and an OpenVPN version check. Live testing on a Raspberry Pi passed. Broader compatibility and an amd64 live test are still pending.

## Support and roadmap

Planned improvements include tunnel monitoring, Home Assistant status sensors, VPN-dependent Tailscale route withdrawal, and support for multiple profiles.

Report issues with redacted logs, configuration option names and the router model; never post private keys, complete OpenVPN profiles, credentials or public-facing VPN endpoints.

## References

- [Home Assistant app configuration](https://developers.home-assistant.io/docs/apps/configuration/)
- [Home Assistant app repository](https://developers.home-assistant.io/docs/apps/repository/)
- [OpenVPN 2.6 reference](https://openvpn.net/community-resources/reference-manual-for-openvpn-2-6/)
- [Tailscale subnet routers](https://tailscale.com/kb/1019/subnets)

MIT license for the original code in this repository. OpenVPN and other packages retain their own licenses.
