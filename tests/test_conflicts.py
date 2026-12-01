import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.conflicts import audit_exact_overlaps

class ConflictAuditTests(unittest.TestCase):
    def test_priority_resolves_cross_action_overlap(self):
        rules = [
            {"id":"direct-cn", "action":"direct", "priority":20},
            {"id":"proxy-world", "action":"proxy", "priority":900},
        ]
        expanded = {
            "direct-cn":{"domain_suffix":["example.com"],"ip_cidr":["192.0.2.0/24"]},
            "proxy-world":{"domain_suffix":["example.com"],"ip_cidr":["192.0.2.0/24"]},
        }
        report = audit_exact_overlaps(rules, expanded)
        self.assertEqual(report["domains"]["cross_action_conflict_count"], 1)
        self.assertEqual(report["domains"]["samples"][0]["first_match_winner"], "direct-cn")
        self.assertEqual(report["ip_cidr"]["cross_action_conflict_count"], 1)

if __name__ == "__main__": unittest.main()
