import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.core import load_config, load_rules, validate, build_ir
from adapters.xray.compiler import compile_xray
from adapters.mihomo.compiler import compile_mihomo
from adapters.singbox.compiler import compile_singbox_route

class EngineTests(unittest.TestCase):
    def setUp(self): self.config, self.rules = load_config(), load_rules()
    def test_rules_validate(self): self.assertEqual(validate(self.rules, self.config)[0], [])
    def test_ads_disabled_by_default(self):
        rules = self.rules + [{"id":"ad-test","category":"advertising","action":"reject","priority":1,"domains":["ads.example"],"enabled":True}]
        self.assertNotIn("ad-test", [r["id"] for r in build_ir(rules, self.config)["rules"]])
    def test_priority_specific_before_fallback(self):
        ir = build_ir(self.rules, self.config)
        self.assertLess(next(i for i,r in enumerate(ir["rules"]) if r["id"] == "ai-openai"), next(i for i,r in enumerate(ir["rules"]) if r["id"] == "foreign-domain"))
    def test_fallback_proxy(self):
        ir = build_ir(self.rules, self.config)
        self.assertEqual(ir["defaults"]["fallback"], "proxy")
    def test_three_adapters_emit(self):
        ir = build_ir(self.rules, self.config)
        xr = compile_xray(ir, self.config)
        self.assertTrue(xr["rules"])
        self.assertEqual(xr["rules"][-1]["outboundTag"], "proxy")
        mh = compile_mihomo(ir, self.config)
        self.assertIn("GEOSITE,openai,ai", mh)
        self.assertIn("MATCH,proxy", mh)
        sb = compile_singbox_route(ir, self.config)
        self.assertIn("route", sb)
        self.assertEqual(sb["route"]["final"], "proxy")

if __name__ == "__main__": unittest.main()
