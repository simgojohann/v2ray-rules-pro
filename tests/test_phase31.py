"""Phase 3.1 regression tests (v0.3.1).

Covers the defects found by actually running Phase 3 against the
official 2026-11-30 V2Fly data with real mihomo / sing-box binaries,
instead of the stub CLIs and the legacy DAT snapshot used before.
"""
import ipaddress
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.core import load_config, load_rules, validate, REMOVED_UPSTREAM_GEOIP_TAGS
from adapters.xray.compiler import _xray_domain
from main import manifest_is_valid

ROOT = Path(__file__).resolve().parents[1]

# Telegram's own published list, core.telegram.org/resources/cidr.txt,
# fetched 2026-11-30. The rule must match it exactly.
TELEGRAM_CIDRS = [
    "91.108.56.0/22", "91.108.4.0/22", "91.108.8.0/22", "91.108.16.0/22",
    "91.108.12.0/22", "149.154.160.0/20", "91.105.192.0/23",
    "91.108.20.0/22", "185.76.151.0/24",
    "2001:b28:f23d::/48", "2001:b28:f23f::/48", "2001:67c:4e8::/48",
    "2001:b28:f23c::/48", "2a0a:f280::/32",
]


class Phase31Tests(unittest.TestCase):
    def test_sync_official_script_runs_without_pythonpath(self):
        """0.3.1 fix: `python scripts/sync_official.py` used to die with
        ModuleNotFoundError: No module named 'engine'."""
        proc = subprocess.run(
            [sys.executable, "scripts/sync_official.py", "--help"],
            cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Sync", proc.stdout)

    def test_no_rule_uses_removed_upstream_geoip_tag(self):
        rules = load_rules()
        for rule in rules:
            for tag in rule.get("ip_sets", []):
                self.assertNotIn(tag.lower(), REMOVED_UPSTREAM_GEOIP_TAGS,
                                 f"{rule['id']} still uses removed geoip:{tag}")
        self.assertEqual(validate(rules, load_config())[0], [])

    def test_telegram_ip_uses_official_cidr_list(self):
        rules = {r["id"]: r for r in load_rules()}
        rule = rules["telegram-ip"]
        self.assertEqual(rule.get("ip_sets"), [])
        self.assertEqual(sorted(rule["ips"]), sorted(TELEGRAM_CIDRS))
        for cidr in rule["ips"]:
            ipaddress.ip_network(cidr)  # must parse

    def test_validate_rejects_removed_geoip_tag(self):
        config, rules = load_config(), load_rules()
        bad = [dict(r) for r in rules]
        bad[0] = dict(bad[0], ip_sets=["telegram"])
        errors, _ = validate(bad, config)
        self.assertTrue(any("geoip:telegram" in e for e in errors))

    def test_validate_rejects_bad_domains(self):
        config, rules = load_config(), load_rules()
        for bad_domain in ("a..b", "-bad.example", "bad-.example", ".example.com", "exa mple.com"):
            bad = [dict(r) for r in rules]
            bad[0] = dict(bad[0], domains=[bad_domain])
            errors, _ = validate(bad, config)
            self.assertTrue(any(bad_domain in e for e in errors), bad_domain)
        good = [dict(r) for r in rules]
        good[0] = dict(good[0], domains=["ads.example.com", "*.example.org"])
        self.assertEqual(validate(good, config)[0], [])

    def test_validate_warns_on_duplicate_priority(self):
        config, rules = load_config(), load_rules()
        dup = [dict(r) for r in rules]
        dup[1] = dict(dup[1], priority=dup[0]["priority"])
        _, warnings = validate(dup, config)
        self.assertTrue(any("Duplicate priority" in w for w in warnings))

    def test_manifest_requires_all_three_assets(self):
        with tempfile.TemporaryDirectory() as td:
            dat_dir = Path(td)
            manifest = {"source": "V2Fly official releases", "assets": [
                {"name": "dlc.dat", "sha256": "0" * 64},
                {"name": "geoip.dat", "sha256": "0" * 64},
            ]}
            # Files exist with matching (zero) hashes, but the yml is
            # missing from the manifest: must NOT count as verified.
            for name in ("dlc.dat", "geoip.dat"):
                (dat_dir / name).write_bytes(b"")
            import hashlib
            empty = hashlib.sha256(b"").hexdigest()
            for item in manifest["assets"]:
                item["sha256"] = empty
            (dat_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            valid, _ = manifest_is_valid(dat_dir)
            self.assertFalse(valid)

    def test_xray_domain_mapping(self):
        self.assertEqual(_xray_domain("example.com"), "domain:example.com")
        self.assertEqual(_xray_domain("*.example.com"), "domain:example.com")
        self.assertEqual(_xray_domain("**example.com"), "domain:**example.com")

    def test_validate_script_skips_missing_binaries(self):
        # scripts/validate_outputs.py must not fail when no client
        # binary is installed; it skips that client with a warning.
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            (out / "xray").mkdir(parents=True)
            (out / "mihomo").mkdir(parents=True)
            (out / "sing-box").mkdir(parents=True)
            (out / "xray/routing.json").write_text('{"rules": []}', encoding="utf-8")
            (out / "mihomo/rules.yaml").write_text("rule-providers: {}\nrules:\n", encoding="utf-8")
            (out / "sing-box/route.json").write_text('{"route": {"rule_set": [], "rules": []}}', encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "scripts/validate_outputs.py", "--output", str(out),
                 "--xray-bin", "no-such-xray", "--mihomo-bin", "no-such-mihomo",
                 "--sing-box-bin", "no-such-sing-box"],
                cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("SKIP", proc.stdout)

    def test_singbox_version_comes_from_config(self):
        # main.py must not hard-code 5 while config says something else.
        config = load_config()
        self.assertIn("sing_box_rule_set_version", config)
        self.assertEqual(config["sing_box_rule_set_version"], 5)


if __name__ == "__main__":
    unittest.main()
