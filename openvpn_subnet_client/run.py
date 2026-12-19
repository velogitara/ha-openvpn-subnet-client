"""Validate a certificate-based OpenVPN profile and launch in split-tunnel mode."""
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile

TUN = "tun-havpn"
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
INLINE = {"ca", "cert", "key", "tls-auth", "tls-crypt", "tls-crypt-v2"}
# The imported profile is data, not unrestricted root-level OpenVPN config.
ALLOWED = {
    "remote", "proto", "port", "remote-random", "float", "nobind",
    "connect-timeout",
    "remote-cert-tls", "verify-x509-name", "peer-fingerprint",
    "cipher", "data-ciphers", "auth", "tls-version-min", "tls-version-max",
    "tls-cipher", "tls-ciphersuites", "key-direction", "reneg-sec",
    "explicit-exit-notify", "tun-mtu", "mssfix", "sndbuf", "rcvbuf",
    "mute", "hand-window",
    "tran-window", "tls-timeout", "persist-key",
}
MANAGED = {
    "client", "tls-client", "pull", "persist-tun", "route", "route-ipv6",
    "route-nopull", "redirect-gateway", "redirect-private", "dhcp-option",
    "block-outside-dns", "pull-filter", "verb", "auth-nocache",
    "resolv-retry", "connect-retry", "connect-retry-max", "ping", "ping-restart", "keepalive",
}
PROTOCOLS = {"udp", "udp4", "tcp-client", "tcp4-client"}
MODERN = ["AES-256-GCM", "AES-128-GCM", "CHACHA20-POLY1305"]
LEGACY = {"AES-128-CBC", "AES-256-CBC"}
PROFILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.ovpn\Z")
MAX_PROFILE = 1024 * 1024


class ConfigError(Exception):
    """An expected, safe-to-log configuration error."""


def validate_routes(value):
    if not isinstance(value, list) or not value or len(value) > 32:
        raise ConfigError("Set routes to a list of 1-32 explicit IPv4 CIDR networks.")
    networks = []
    for item in value:
        if not isinstance(item, str) or "/" not in item:
            raise ConfigError("Each route must be an IPv4 CIDR, e.g. 192.168.50.0/24.")
        try:
            net = ipaddress.IPv4Network(item, strict=True)
        except ValueError:
            raise ConfigError("Invalid or non-canonical IPv4 CIDR in routes.") from None
        if not any(net.subnet_of(p) for p in PRIVATE):
            raise ConfigError("Only RFC1918 private IPv4 routes are supported.")
        if any(net.overlaps(previous) for previous in networks):
            raise ConfigError("Duplicate or overlapping configured routes.")
        networks.append(net)
    return networks


def check_conflicts(networks, route_rows, addr_rows, link_rows):
    if any(row.get("ifname") == TUN for row in link_rows):
        raise ConfigError("Tunnel interface already exists. Stop the other instance first.")
    existing = set()
    for row in route_rows:
        dst = row.get("dst")
        if dst and dst != "default":
            try:
                net = ipaddress.IPv4Network(dst, strict=False)
                if net.prefixlen:
                    existing.add(net)
            except ValueError:
                raise ConfigError("Could not interpret an existing host IPv4 route.") from None
    for row in addr_rows:
        for entry in row.get("addr_info", []):
            if entry.get("family") == "inet":
                existing.add(ipaddress.IPv4Interface(
                    f"{entry['local']}/{entry['prefixlen']}"
                ).network)
    for net in networks:
        for used in sorted(existing):
            if net.overlaps(used):
                raise ConfigError(f"Requested route {net} overlaps an existing host network {used}.")


def quote(token):
    if re.fullmatch(r"[A-Za-z0-9_./:@+,-]+", token):
        return token
    return '"' + token.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_config(profile, networks, allow_legacy=False, allow_legacy_lzo_receive=False):
    if "\x00" in profile:
        raise ConfigError("Profile contains an invalid NUL character.")
    lines = []
    seen = set()
    managed = set()
    block = None
    block_has_content = False
    cipher = None
    explicit_ciphers = None
    has_remote = False
    min_tls = "1.2"
    for number, raw in enumerate(profile.splitlines(), 1):
        line = raw.strip()
        if block:
            if line == f"</{block}>":
                if not block_has_content:
                    raise ConfigError(f"Empty inline block on line {number}.")
                lines.append(line)
                block = None
            elif line.startswith("<"):
                raise ConfigError(f"Unexpected inline markup on line {number}.")
            else:
                lines.append(raw)
                block_has_content |= bool(line)
            continue
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("<"):
            match = re.fullmatch(r"<([a-z0-9-]+)>", line)
            if not match or match[1] not in INLINE or match[1] in seen:
                raise ConfigError(f"Unsupported or duplicate inline block on line {number}.")
            block = match[1]
            block_has_content = False
            seen.add(block)
            lines.append(line)
            continue
        if line.endswith("\\"):
            raise ConfigError(f"Line continuations are unsupported (line {number}).")
        try:
            lexer = shlex.shlex(line, posix=True)
            lexer.whitespace_split = True
            lexer.commenters = "#;"
            tokens = list(lexer)
        except ValueError:
            raise ConfigError(f"Invalid profile syntax on line {number}.") from None
        if not tokens or any(any(ord(c) < 32 for c in token) for token in tokens):
            raise ConfigError(f"Invalid profile syntax on line {number}.")
        key, args = tokens[0].removeprefix("--"), tokens[1:]
        if key in MANAGED:
            managed.add(key)
            continue
        if key in {"dev", "dev-type"}:
            if args != ["tun"]:
                raise ConfigError("Only dev tun (routed layer 3 VPN) is supported.")
            managed.add(key)
            continue
        if key in {"comp-lzo", "compress", "allow-compression"}:
            if key == "allow-compression" and (args == ["no"] or
                    (args == ["asym"] and allow_legacy_lzo_receive)):
                managed.add(key)
                continue
            if key == "comp-lzo" and args in ([], ["no"], ["yes"], ["adaptive"]):
                if not allow_legacy_lzo_receive:
                    raise ConfigError("Legacy LZO framing requested. Prefer disabling compression on the server; for a trusted legacy server, explicitly enable allow_legacy_lzo_receive.")
                managed.add(key)
                continue
            raise ConfigError("Unsupported compression directive. Outgoing compression and other compression formats are not supported.")
        if key == "data-ciphers-fallback":
            if len(args) != 1 or args[0] not in LEGACY or not allow_legacy:
                raise ConfigError("Legacy cipher fallback requires explicit allow_legacy_aes_cbc and AES-128-CBC or AES-256-CBC.")
            cipher = args[0]
            managed.add(key)
            continue
        if key not in ALLOWED:
            # Don't echo unknown input: a stray key/password can be mistaken for a directive.
            raise ConfigError(f"Unsupported directive on line {number}. Only share non-secret directive names for troubleshooting.")
        if key == "remote":
            if not 1 <= len(args) <= 3 or not args[0] or (len(args) == 3 and args[2] not in PROTOCOLS):
                raise ConfigError(f"Invalid or unsupported remote directive on line {number}.")
            has_remote = True
        elif key == "proto" and (len(args) != 1 or args[0] not in PROTOCOLS):
            raise ConfigError("Only IPv4 UDP or TCP client protocol is supported.")
        elif key == "remote-cert-tls" and args != ["server"]:
            raise ConfigError("The peer must be verified as a VPN server.")
        elif key == "cipher":
            if len(args) != 1 or args[0] not in set(MODERN) | LEGACY:
                raise ConfigError("Unsupported cipher. Use modern AEAD or explicitly enabled AES-CBC.")
            if args[0] in LEGACY:
                cipher = args[0]
            # The cipher is set centrally later; modern negotiation remains enabled.
            managed.add(key)
            continue
        elif key == "data-ciphers":
            if len(args) != 1:
                raise ConfigError("Invalid data-ciphers list.")
            explicit_ciphers = args[0].split(":")
            if not explicit_ciphers or any(c not in set(MODERN) | (LEGACY if allow_legacy else set()) for c in explicit_ciphers):
                raise ConfigError("Unsupported or disabled cipher in data-ciphers.")
            managed.add(key)
            continue
        elif key == "tls-version-min":
            if args not in (["1.2"], ["1.3"]):
                raise ConfigError("TLS 1.2 or higher is required.")
            min_tls = max(min_tls, args[0])
            managed.add(key)
            continue
        lines.append(" ".join(quote(t) for t in [key, *args]))
    if block:
        raise ConfigError("Unclosed inline certificate/key block.")
    if not has_remote:
        raise ConfigError("The OpenVPN profile has no remote directive.")
    if not {"ca", "cert", "key"}.issubset(seen):
        raise ConfigError("Expected inline CA, client certificate and private key (ca/cert/key).")
    if cipher and not allow_legacy:
        raise ConfigError("Profile specifies legacy AES-CBC. Review the server and enable allow_legacy_aes_cbc only if needed.")
    ciphers = explicit_ciphers or MODERN.copy()
    if allow_legacy and cipher and cipher not in ciphers:
        ciphers.append(cipher)
    lines.extend([
        "client", "dev " + TUN, "dev-type tun", "route-nopull",
        'pull-filter ignore "redirect-gateway"',
        'pull-filter ignore "redirect-private"',
        'pull-filter ignore "route "',
        'pull-filter ignore "route-ipv6"',
        'pull-filter ignore "ifconfig-ipv6"',
        'pull-filter ignore "block-ipv6"',
        'pull-filter ignore "client-nat"',
        'pull-filter ignore "dhcp-option"',
        'pull-filter ignore "dns"',
        'pull-filter ignore "register-dns"',
        "remote-cert-tls server", "tls-version-min " + min_tls,
        'pull-filter ignore "allow-compression"',
        'pull-filter ignore "compress"',
        'pull-filter ignore "comp-lzo"',
        "allow-compression " + ("asym" if allow_legacy_lzo_receive else "no"),
        "auth-nocache", "script-security 1",
        "verb 3", "resolv-retry infinite", "connect-retry 5 60",
        "ping 10", "ping-restart 60",
        "data-ciphers " + ":".join(ciphers),
    ])
    if allow_legacy_lzo_receive:
        # OpenVPN 2.6 asym accepts compressed inbound LZO packets but never compresses
        # outbound packets. Legacy framing is necessary even for uncompressed data.
        # No unrestricted compression setting is carried over from the profile.
        lines.extend(["comp-lzo adaptive", "disable-dco"])
    if allow_legacy and cipher:
        lines.append("data-ciphers-fallback " + cipher)
    lines.extend(f"route {net.network_address} {net.netmask} vpn_gateway" for net in networks)
    return "\n".join(lines) + "\n", sorted(managed)


def read_profile(root, filename):
    if not isinstance(filename, str) or not PROFILE_NAME.fullmatch(filename):
        raise ConfigError("profile_file must be a simple .ovpn filename, without directories.")
    try:
        fd = os.open(root / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ConfigError("The profile must be a regular file.")
            raw = stream.read(MAX_PROFILE + 1)
    except OSError as exc:
        raise ConfigError(f"Cannot read profile_file from the app configuration folder (errno={exc.errno}).") from None
    if len(raw) > MAX_PROFILE:
        raise ConfigError("The profile exceeds 1 MiB.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError:
        raise ConfigError("The profile must be UTF-8 text.") from None


def ip_json(*args):
    try:
        return json.loads(subprocess.check_output(["ip", "-j", *args], stderr=subprocess.DEVNULL, timeout=10))
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ConfigError("Unable to inspect host network; refusing to start.") from None


def main():
    os.umask(0o077)
    try:
        options = json.loads(Path("/data/options.json").read_text())
        if not isinstance(options, dict):
            raise ConfigError("Invalid app options.")
        routes = validate_routes(options.get("routes"))
        legacy = options.get("allow_legacy_aes_cbc", False)
        if not isinstance(legacy, bool):
            raise ConfigError("allow_legacy_aes_cbc must be boolean.")
        lzo_receive = options.get("allow_legacy_lzo_receive", False)
        if not isinstance(lzo_receive, bool):
            raise ConfigError("allow_legacy_lzo_receive must be boolean.")
        profile = read_profile(Path("/config"), options.get("profile_file", "client.ovpn"))
        config, managed = build_config(profile, routes, legacy, lzo_receive)
        check_conflicts(routes, ip_json("-4", "route", "show", "table", "all"),
                        ip_json("-4", "addr", "show"), ip_json("link", "show"))
        # Do not alter forwarding, firewall, Tailscale or the DNS configuration.
        # Separate private directory prevents config/key exposure through the public folder.
        work = Path(tempfile.mkdtemp(prefix="havpn-"))
        target = work / "client.conf"
        target.write_text(config, encoding="utf-8")
        print("[subnet-vpn] Requested routes: " + ", ".join(map(str, routes)), flush=True)
        if lzo_receive:
            print("[subnet-vpn] WARNING: legacy LZO receive compatibility enabled. Outbound compression disabled; inbound compression still has security risks.", flush=True)
        if managed:
            print("[subnet-vpn] Managed profile directives: " + ", ".join(managed), flush=True)
        print("[subnet-vpn] Starting OpenVPN; wait for Initialization Sequence Completed.", flush=True)
        os.execvp("openvpn", ["openvpn", "--config", str(target)])
    except ConfigError as exc:
        print(f"[subnet-vpn] Configuration error: {exc}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError):
        print("[subnet-vpn] Startup failed; check options and app permissions.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
