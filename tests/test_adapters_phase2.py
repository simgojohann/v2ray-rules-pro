import json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.mihomo.compiler import compile_mrs
from adapters.singbox.compiler import compile_srs, compile_singbox_route

class Phase2AdapterTests(unittest.TestCase):
    def test_mihomo_and_singbox_compile_invocations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); bin_dir = root / "bin"; bin_dir.mkdir()
            # Fake CLIs make deterministic non-empty output while tests assert adapter wiring.
            # The fake mihomo also copies its YAML source next to the
            # target, so the test can assert the source format: the
            # old "DOMAIN,..." / "IP-CIDR,..." payloads passed a fake
            # CLI that ignored its input, but real Mihomo v1.19.34
            # rejects IP-CIDR entries and compiles DOMAIN entries as
            # literal domains. See test_phase31 / MRS format fix.
            mihomo = bin_dir / "mihomo"
            mihomo.write_text('#!/usr/bin/env python3\nimport pathlib,shutil,sys\nshutil.copy(sys.argv[-2], sys.argv[-1] + ".src.yaml")\npathlib.Path(sys.argv[-1]).write_bytes(b"MRS")\n', encoding="utf-8")
            sing = bin_dir / "sing-box"
            sing.write_text('#!/usr/bin/env python3\nimport pathlib,sys\npathlib.Path(sys.argv[sys.argv.index("--output")+1]).write_bytes(b"SRS")\n', encoding="utf-8")
            mihomo.chmod(0o755); sing.chmod(0o755)
            old = os.environ.get("PATH", "")
            os.environ["PATH"] = str(bin_dir) + os.pathsep + old
            try:
                ir = {"defaults":{"fallback":"proxy"},"rules":[{"id":"sample","action":"ai","domains":[],"ips":[],"domain_sets":["sample"],"ip_sets":["zz"]}]}
                config = {"outbounds":{"ai":"AI","proxy":"PROXY"}}
                expanded = {"sample":{"domain":["example.com"],"domain_suffix":["example.org"],"domain_keyword":[],"domain_regex":[],"ip_cidr":["192.0.2.0/24"]}}
                mr = compile_mrs(ir, expanded, config, root/"mihomo")
                sr = compile_srs(ir, expanded, root/"sing-box")
                self.assertEqual(len(mr["compiled"]), 2)
                self.assertEqual(len(sr["compiled"]), 2)
                route = compile_singbox_route(ir, config, expanded)
                self.assertEqual(len(route["route"]["rule_set"]), 2)
                self.assertEqual(route["route"]["final"], "PROXY")
                domain_src = (root/"mihomo"/"rules"/"vrp-sample-domain.mrs.src.yaml").read_text(encoding="utf-8")
                self.assertIn("example.com", domain_src)
                self.assertIn("+.example.org", domain_src)
                self.assertNotIn("DOMAIN,", domain_src)
                ip_src = (root/"mihomo"/"rules"/"vrp-sample-ip.mrs.src.yaml").read_text(encoding="utf-8")
                self.assertIn("192.0.2.0/24", ip_src)
                self.assertNotIn("IP-CIDR,", ip_src)
            finally:
                os.environ["PATH"] = old

if __name__ == "__main__": unittest.main()
