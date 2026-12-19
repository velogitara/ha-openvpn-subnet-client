import importlib.util
import ipaddress
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("vpn", Path(__file__).resolve().parents[1] / "openvpn_subnet_client/run.py")
vpn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vpn)

# Non-secret placeholders; no actual key material is included.
BASE = """client
dev tun
proto udp
remote vpn.example.invalid 1194
nobind
persist-key
persist-tun
<ca>
CA_PLACEHOLDER
</ca>
<cert>
CERT_PLACEHOLDER
</cert>
<key>
KEY_PLACEHOLDER
</key>
"""


class RouteTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(str(vpn.validate_routes(["192.168.50.0/24"])[0]), "192.168.50.0/24")

    def test_reject_invalid_routes(self):
        for value in ([], "192.168.50.0/24", ["0.0.0.0/0"], ["8.8.8.0/24"], ["100.64.0.0/10"],
                      ["2001:db8::/32"], ["192.168.50.1/24"], ["192.168.50.0"], ["192.168.50.0/24", "192.168.50.2/32"]):
            with self.subTest(value=value), self.assertRaises(vpn.ConfigError):
                vpn.validate_routes(value)

    def test_default_not_conflict(self):
        vpn.check_conflicts(vpn.validate_routes(["192.168.50.0/24"]), [{"dst":"default"}], [], [])

    def test_existing_network_overlap(self):
        with self.assertRaises(vpn.ConfigError):
            vpn.check_conflicts(vpn.validate_routes(["192.168.50.0/24"]), [{"dst":"192.168.0.0/16", "table":52}], [], [])

    def test_interface_address_overlap(self):
        with self.assertRaises(vpn.ConfigError):
            vpn.check_conflicts(vpn.validate_routes(["192.168.50.0/24"]), [], [{"addr_info":[{"family":"inet","local":"192.168.50.3","prefixlen":24}]}], [])

    def test_tunnel_exists(self):
        with self.assertRaises(vpn.ConfigError):
            vpn.check_conflicts(vpn.validate_routes(["192.168.50.0/24"]), [], [], [{"ifname":vpn.TUN}])


class ProfileTests(unittest.TestCase):
    def render(self, suffix="", legacy=False, base=BASE, lzo=False):
        return vpn.build_config(base + suffix, [ipaddress.IPv4Network("192.168.50.0/24")], legacy, lzo)

    def test_routes_and_certificates(self):
        config, ignored = self.render("redirect-gateway def1\nroute 10.7.0.0 255.255.0.0\ndhcp-option DNS 1.1.1.1\n")
        self.assertIn("route 192.168.50.0 255.255.255.0 vpn_gateway", config)
        self.assertIn("route-nopull", config)
        self.assertIn("<key>\nKEY_PLACEHOLDER\n</key>", config)
        self.assertIn("remote-cert-tls server", config)
        self.assertNotIn("redirect-gateway def1", config)
        self.assertNotIn("route 10.7.0.0", config)
        self.assertNotIn("persist-tun\n", config)
        self.assertNotIn("1.1.1.1", config)
        self.assertIn("redirect-gateway", ignored)

    def test_reject_unapproved_directives(self):
        for directive in ("up /tmp/x", "plugin x", "config x", "auth-user-pass file", "ca /tmp/x",
                          "management 0.0.0.0 1234", "script-security 3", "dev tap", "proto tcp-server",
                          "comp-lzo", "compress lz4", "remote-cert-tls client", "tls-version-min 1.0"):
            with self.subTest(directive=directive), self.assertRaises(vpn.ConfigError):
                self.render(directive + "\n")

    def test_compression_disabled_by_default(self):
        config, _ = self.render()
        self.assertIn("allow-compression no\n", config)
        self.assertNotIn("comp-lzo adaptive\n", config)
        self.assertIn('pull-filter ignore "route "', config)
        for directive in ("comp-lzo", "comp-lzo no", "comp-lzo adaptive", "allow-compression asym"):
            with self.subTest(directive=directive), self.assertRaises(vpn.ConfigError):
                self.render(directive + "\n")

    def test_legacy_receive_mode_for_unedited_or_commented_profile(self):
        for directive in ("comp-lzo", "comp-lzo adaptive", "comp-lzo yes", "comp-lzo no", "#comp-lzo adaptive"):
            with self.subTest(directive=directive):
                config, _ = self.render(directive + "\n", lzo=True)
                self.assertIn("allow-compression asym\n", config)
                self.assertIn("comp-lzo adaptive\n", config)
                self.assertIn("disable-dco\n", config)
                self.assertNotIn("allow-compression yes\n", config)
                self.assertNotIn("comp-lzo yes\n", config)

    def test_no_full_compression_even_in_legacy_mode(self):
        for directive in ("allow-compression yes", "compress lz4", "compress lzo", "comp-lzo unknown"):
            with self.subTest(directive=directive), self.assertRaises(vpn.ConfigError):
                self.render(directive + "\n", lzo=True)

    def test_legacy_cbc_and_lzo_can_be_enabled_independently(self):
        config, _ = self.render("cipher AES-128-CBC\ncomp-lzo\n", legacy=True, lzo=True)
        self.assertIn("data-ciphers-fallback AES-128-CBC", config)
        self.assertIn("allow-compression asym", config)
        with self.assertRaises(vpn.ConfigError):
            self.render("cipher AES-128-CBC\ncomp-lzo\n", lzo=True)

    def test_legacy_requires_opt_in(self):
        with self.assertRaises(vpn.ConfigError):
            self.render("cipher AES-128-CBC\n")
        config, _ = self.render("cipher AES-128-CBC\n", legacy=True)
        self.assertIn("data-ciphers-fallback AES-128-CBC", config)

    def test_modern_default(self):
        config, _ = self.render("cipher AES-256-GCM\n")
        self.assertNotIn("data-ciphers-fallback", config)
        self.assertIn("data-ciphers AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305", config)

    def test_stronger_tls_preserved(self):
        config, _ = self.render("tls-version-min 1.3\n")
        self.assertIn("tls-version-min 1.3", config)
        self.assertNotIn("tls-version-min 1.2", config)

    def test_missing_remote(self):
        with self.assertRaises(vpn.ConfigError):
            self.render(base=BASE.replace("remote vpn.example.invalid 1194\n", ""))

    def test_missing_key(self):
        with self.assertRaises(vpn.ConfigError):
            self.render(base=BASE.replace("<key>\nKEY_PLACEHOLDER\n</key>", ""))

    def test_unclosed_inline_block(self):
        with self.assertRaises(vpn.ConfigError):
            self.render("<tls-auth>\nX\n")

    def test_filename(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            (root / "client.ovpn").write_text(BASE)
            (root / "link.ovpn").symlink_to(root / "client.ovpn")
            self.assertEqual(vpn.read_profile(root, "client.ovpn"), BASE)
            for filename in ("../client.ovpn", "/client.ovpn", "link.ovpn", "bad.txt"):
                with self.subTest(filename=filename), self.assertRaises(vpn.ConfigError):
                    vpn.read_profile(root, filename)

    def test_profile_comments_and_quoted_name(self):
        config, _ = self.render('verify-x509-name "VPN server name" name # comment\n')
        self.assertIn('verify-x509-name "VPN server name" name', config)

    def test_no_secret_in_error(self):
        with self.assertRaises(vpn.ConfigError) as err:
            self.render("unknown-secret-placeholder\n")
        self.assertNotIn("unknown-secret-placeholder", str(err.exception))


if __name__ == "__main__":
    unittest.main()
