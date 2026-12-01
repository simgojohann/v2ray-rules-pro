"""Phase 3.2 tests: region groups, AI-extended rule, full configs."""
import json, re, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.core import load_config, load_rules, validate, build_ir
from engine.groups import (
    load_groups, validate_groups, build_mihomo_proxy_groups,
    build_singbox_groups, build_xray_balancers, other_regions_exclude_filter,
)
from engine.fullconfig import (
    build_mihomo_full_config, build_singbox_full_config, build_xray_full_config,
)

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is present in CI/sandbox
    yaml = None


class Phase32Tests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.rules = load_rules()
        self.ir = build_ir(self.rules, self.config)
        self.groups = load_groups()

    # -- region groups -------------------------------------------------
    def test_groups_validate_clean(self):
        self.assertEqual(validate_groups(self.groups), [])
        self.assertEqual(len(self.groups["regions"]), 6)
        self.assertEqual([r["id"] for r in self.groups["regions"]],
                         ["hk", "jp", "sg", "us", "tw", "kr"])

    def test_group_filters_are_re2_safe(self):
        # No lookahead / backreference: Go RE2 (Mihomo) cannot compile them.
        for region in self.groups["regions"]:
            self.assertNotIn("(?!", region["filter"])
            self.assertNotIn("(?=", region["filter"])
            re.compile(region["filter"])
        self.assertNotIn("(?!", self.groups["exclude_filter"])

    def test_other_regions_excludes_named_regions(self):
        pattern = other_regions_exclude_filter(self.groups)
        rx = re.compile(pattern)
        # A node named after a region is excluded from "other regions".
        self.assertTrue(rx.search("香港节点 01"))
        self.assertTrue(rx.search("US-Los Angeles 02"))
        # An unnamed-region node is not excluded.
        self.assertFalse(rx.search("德国节点 01"))
        # Subscription-info nodes are excluded too.
        self.assertTrue(rx.search("剩余流量"))

    def test_mihomo_groups_reference_regions_and_services(self):
        text = build_mihomo_proxy_groups(self.groups)
        self.assertIn("🇭🇰 香港节点", text)
        self.assertIn("♻️ 自动选择", text)
        self.assertIn("🌍 其他地区", text)
        self.assertIn("🌐 全部节点", text)
        self.assertIn("🤖 AI 服务", text)
        self.assertIn("exclude-filter", text)
        # Other-regions must use exclude-filter, never a lookahead filter.
        # (Split on the group definition, not the member references.)
        other = text.split('  - name: "🌍 其他地区"')[1]
        self.assertNotIn("(?!", other)
        self.assertIn("exclude-filter", other)
        if yaml is not None:
            parsed = yaml.safe_load(text)
            names = [g["name"] for g in parsed["proxy-groups"]]
            self.assertIn("🇭🇰 香港节点", names)
            self.assertIn("🤖 AI 服务", names)

    def test_singbox_groups_are_valid_outbounds(self):
        groups = build_singbox_groups(self.groups)
        tags = [g["tag"] for g in groups]
        self.assertIn("🇭🇰 香港节点", tags)
        self.assertIn("♻️ 自动选择", tags)
        self.assertIn("🤖 AI 服务", tags)
        # sing-box has no name filter: region groups carry a placeholder
        # member the user replaces with node tags — assert the shape,
        # and that every referenced tag exists in the same list.
        for group in groups:
            for member in group["outbounds"]:
                self.assertIn(member, tags + ["direct", "proxy", "block"])

    def test_xray_balancers_use_random_and_prefix(self):
        balancers = build_xray_balancers(self.groups)
        self.assertEqual(len(balancers), 6)
        for balancer, region in zip(balancers, self.groups["regions"]):
            self.assertEqual(balancer["tag"], f"{region['id']}-balancer")
            self.assertEqual(balancer["selector"], [region["xray_prefix"]])
            # leastPing needs an observatory and fails `run -test`
            # without one; random was verified against Xray 26.11.9.
            self.assertEqual(balancer["strategy"]["type"], "random")

    # -- AI-extended rule ----------------------------------------------
    def test_ai_extended_rule(self):
        rule = next(r for r in self.rules if r["id"] == "ai-extended")
        self.assertEqual(rule["priority"], 103)
        self.assertEqual(rule["action"], "ai")
        self.assertIn("grok.com", rule["domains"])
        self.assertIn("perplexity.ai", rule["domains"])
        self.assertIn("openrouter.ai", rule["domains"])
        self.assertIn("copilot.microsoft.com", rule["domains"])
        self.assertIn("smoot.apple.com", rule["domains"])
        # Domestic AI services are deliberately NOT proxied.
        for domestic in ("deepseek.com", "kimi.com", "doubao.com"):
            self.assertNotIn(domestic, rule["domains"])

    def test_rules_still_validate(self):
        errors, _warnings = validate(self.rules, self.config, check_catalog=False)
        self.assertEqual(errors, [])
        self.assertEqual(len(self.ir["rules"]), 14)  # 13 before + ai-extended

    # -- full configs ----------------------------------------------------
    def test_mihomo_full_config(self):
        text = build_mihomo_full_config(self.ir, self.config, self.groups)
        self.assertIn("fake-ip-range: 198.18.0.1/16", text)
        self.assertIn("https://doh.pub/dns-query", text)
        self.assertIn("tun:", text)
        self.assertIn("🤖 AI 服务", text)
        # Rules point at service groups, not bare outbound tags
        # (legacy mode here, so GEOSITE / DOMAIN-SUFFIX lines).
        self.assertIn("GEOSITE,openai,🤖 AI 服务", text)
        self.assertIn("DOMAIN-SUFFIX,grok.com,🤖 AI 服务", text)
        if yaml is not None:
            parsed = yaml.safe_load(text)
            self.assertFalse(parsed["ipv6"])
            self.assertTrue(parsed["tun"]["enable"])

    def test_singbox_full_config(self):
        from adapters.singbox.compiler import compile_singbox_route
        route = compile_singbox_route(self.ir, self.config)
        cfg = build_singbox_full_config(self.ir, self.config, self.groups, route)
        self.assertEqual(cfg["dns"]["strategy"], "ipv4_only")
        # Typed server format (1.12+): Fake-IP is a server, not a
        # top-level block — the legacy form is rejected by 1.14.0.
        fakeip = [s for s in cfg["dns"]["servers"] if s.get("type") == "fakeip"]
        self.assertEqual(len(fakeip), 1)
        self.assertEqual(fakeip[0]["inet4_range"], "198.18.0.0/15")
        self.assertNotIn("fakeip", cfg["dns"])
        self.assertEqual(cfg["inbounds"][0]["type"], "tun")
        tags = [o["tag"] for o in cfg["outbounds"]]
        self.assertIn("🇭🇰 香港节点", tags)
        self.assertIn("🤖 AI 服务", tags)
        # Every route target must be a declared outbound.
        for rule in cfg["route"]["rules"]:
            self.assertIn(rule["outbound"], tags)
        self.assertIn(cfg["route"]["final"], tags)

    def test_xray_full_config(self):
        from adapters.xray.compiler import compile_xray
        routing = compile_xray(self.ir, self.config)
        cfg = build_xray_full_config(self.ir, self.config, self.groups, routing)
        self.assertEqual(len(cfg["routing"]["balancers"]), 6)
        self.assertEqual(cfg["dns"]["queryStrategy"], "UseIP")
        self.assertTrue(any(i["protocol"] == "socks" for i in cfg["inbounds"]))


if __name__ == "__main__":
    unittest.main()
