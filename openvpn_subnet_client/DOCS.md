# OpenVPN Subnet Client

Experimental split-tunnel OpenVPN client for HAOS. First test manually and use an independent recovery connection.

## Options

| Option | Purpose |
| --- | --- |
| profile_file | A trusted UTF-8 .ovpn file, with inline CA, cert and key, in this app's config folder. Simple filename only. |
| routes | Explicit private IPv4 CIDRs; no default route, public networks or overlapping configured routes. |
| allow_legacy_aes_cbc | Enable AES-128-CBC / AES-256-CBC compatibility when the profile requests it. Default off. |
| allow_legacy_lzo_receive | Explicitly enable legacy LZO framing and inbound decompression (OpenVPN 2.6 asymmetric mode). Client never compresses outbound traffic. Default off; inbound compression has residual security risks. |

The app ignores profile routing, redirect, DNS and verbosity options and generates its own restricted runtime configuration. It does not accept arbitrary script/plugin options or file references. It requires TLS ≥1.2 and server-certificate role verification. Compression is disabled by default. Optional compatibility forces LZO framing, allows inbound decompression only, disables DCO, and ignores server-pushed compression mode changes. Prefer upgrading or disabling compression on the server; never use this mode unless needed for a trusted legacy server.

## Access and credentials

The app's public configuration folder is accessible to administrators and possibly other privileged apps. Treat .ovpn profiles, including backups, as secrets. Never include them in repository source. The generated private runtime file is stored in a container-local temporary directory with restrictive permissions. OpenVPN's normal log can contain network addresses and certificate metadata; redact them before publicly sharing logs.

## Update from 0.1.0

Stop the app. Replace the local source files, not your private config folder. Refresh the app store and install the 0.1.1 update. Check the saved options and leave the new compatibility switch off unless your trusted legacy server requires LZO framing. No need to uncomment the old profile compression directive when the switch is on. Confirm remote service reachability before changing any Tailscale route.

## Operation

The app uses the HAOS host network namespace, TUN, and NET_ADMIN. It checks configured CIDRs against existing IPv4 networks/routes at launch, but cannot prevent conflicts introduced later. It relies on OpenVPN to install and remove its own routes, and reconnect; it does not change global forwarding or write firewall rules. Its host-network permissions are inherently sensitive.

Only the destination networks listed in routes should be added via the tunnel; the VPN peer also supplies tunnel addressing. Use a trusted server and non-overlapping VPN tunnel addresses.

## Tailscale

Optional: retain existing Tailscale advertised LAN routes and add the remote LAN only after successful direct testing. A supported kernel-mode Tailscale subnet router must forward packets; LAN access also depends on server-side routing/NAT/firewall and return paths. Source NAT in Tailscale often simplifies return routing. Approval of the additional Tailscale route and applicable access policy are separate.

Avoid accepting the same route on the bridge from another Tailscale router; route selection can otherwise make it use the wrong path. Avoid testing with a shared profile if the VPN server only allows one concurrent connection per certificate. Stop this app and restore the previous route/profile on failure.

There is no automatic Tailscale route withdrawal during an OpenVPN outage. Do not rely on this alpha as the only remote-management path.

See the repository's README.ru.md for a Russian walkthrough.
