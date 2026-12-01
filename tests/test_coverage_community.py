import tempfile
import unittest
import hashlib
import json
from pathlib import Path
from engine.community import parse_domain_blocklist, load_anti_ad, CommunitySourceError
from engine.coverage import build_coverage_report, audit_semantic_overlaps

class CoverageCommunityTests(unittest.TestCase):
    def test_parse_hosts_and_domain_lines(self):
        domains, stats = parse_domain_blocklist("# comment\n0.0.0.0 ads.example.com\ntracker.example.net\nlocalhost\n||bad.example.org^\n")
        self.assertEqual(domains, ["ads.example.com", "bad.example.org", "tracker.example.net"])
        self.assertEqual(stats["unique_domain_count"], 3)

    def test_manifest_checksum_required(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(CommunitySourceError):
                load_anti_ad(Path(td))

    def test_manifest_checksum_validates_downloaded_snapshot(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); folder = root / "sources/community/anti-ad"; folder.mkdir(parents=True)
            body = ("\n".join(f"ad{i}.example.com" for i in range(1100)) + "\n").encode()
            (folder / "anti-ad-domains.txt").write_bytes(body)
            (folder / "manifest.json").write_text(json.dumps({"sha256": hashlib.sha256(body).hexdigest()}))
            domains, manifest = load_anti_ad(root)
            self.assertEqual(len(domains), 1100)
            self.assertTrue(manifest["loaded"]["unique_domain_count"] == 1100)
            (folder / "anti-ad-domains.txt").write_text("tampered.example.com\n")
            with self.assertRaises(CommunitySourceError):
                load_anti_ad(root)

    def test_coverage_counts_selected_tags(self):
        rules = [{"id":"r1","category":"ai","action":"proxy","priority":1,"domain_sets":["ai"],"ip_sets":[]}]
        expanded = {"r1":{"domain_suffix":["example.com"],"ip_cidr":[]}}
        report = build_coverage_report(rules, expanded, {"ai":[{"type":2,"value":"example.com"}],"cn":[]}, {"cn":[]})
        self.assertEqual(report["selected"]["geosite_tag_count"], 1)
        self.assertEqual(report["rules_by_category"]["ai"], 1)

    def test_suffix_and_cidr_semantic_conflicts(self):
        rules = [
            {"id":"a","action":"direct","priority":10},
            {"id":"b","action":"proxy","priority":20},
        ]
        expanded = {
            "a":{"domain_suffix":["example.com"],"ip_cidr":["10.0.0.0/8"]},
            "b":{"domain":["api.example.com"],"ip_cidr":["10.1.0.0/16"]},
        }
        report = audit_semantic_overlaps(rules, expanded)
        self.assertEqual(report["domain_conflict_count"], 1)
        self.assertEqual(report["ip_cidr_conflict_count"], 1)
        self.assertEqual(report["domain_conflicts"][0]["winner"], "a")

    def test_ipv6_cidr_overlap(self):
        rules = [{"id":"v6a","action":"direct","priority":1},{"id":"v6b","action":"proxy","priority":2}]
        expanded = {"v6a":{"ip_cidr":["2001:db8::/32"]},"v6b":{"ip_cidr":["2001:db8:1::/48"]}}
        report = audit_semantic_overlaps(rules, expanded)
        self.assertEqual(report["ip_cidr_conflict_count"], 1)

if __name__ == "__main__": unittest.main()
