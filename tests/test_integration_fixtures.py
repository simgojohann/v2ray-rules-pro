import json
import unittest
from pathlib import Path
from engine.core import ROOT, load_config, load_rules, build_ir
from adapters.xray.compiler import compile_xray
from adapters.mihomo.compiler import compile_mihomo
from adapters.singbox.compiler import compile_singbox_route

class IntegrationFixtureTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.rules = load_rules()
        self.ir = build_ir(self.rules, self.config)

    def test_xray_fragment_integrates_with_fixture_outbounds(self):
        base = json.loads((ROOT / "fixtures/xray-base.json").read_text())
        fragment = compile_xray(self.ir, self.config)
        known = {x["tag"] for x in base["outbounds"]}
        self.assertTrue(all(r["outboundTag"] in known for r in fragment["rules"]))
        base["routing"] = fragment
        self.assertEqual(base["routing"]["rules"][-1]["outboundTag"], "proxy")

    def test_mihomo_fragment_targets_declared_proxies(self):
        base = (ROOT / "fixtures/mihomo-base.yaml").read_text()
        fragment = compile_mihomo(self.ir, self.config)
        declared = {line.split("name:",1)[1].split(",",1)[0].strip().strip("}") for line in base.splitlines() if "name:" in line}
        # The fixture includes every configured policy name.
        for policy in self.config["outbounds"].values(): self.assertIn(policy, declared)
        self.assertIn("MATCH,proxy", fragment)

    def test_singbox_fragment_integrates_with_fixture_outbounds(self):
        base = json.loads((ROOT / "fixtures/sing-box-base.json").read_text())
        fragment = compile_singbox_route(self.ir, self.config)
        known = {x["tag"] for x in base["outbounds"]}
        self.assertTrue(all(r["outbound"] in known for r in fragment["route"]["rules"]))
        base["route"] = fragment["route"]
        self.assertEqual(base["route"]["final"], "proxy")

    def test_optional_ads_rule_not_in_default_ir(self):
        self.assertFalse(self.config["defaults"]["ads_enabled"])
        self.assertNotIn("ads-anti-ad", {r["id"] for r in self.ir["rules"]})

if __name__ == "__main__": unittest.main()
