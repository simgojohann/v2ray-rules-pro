import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.protobuf_dat import read_geosite, read_geoip, expand_selectors, DatFormatError


def vi(n):
    out = bytearray()
    while n > 0x7f:
        out.append((n & 0x7f) | 0x80); n >>= 7
    out.append(n)
    return bytes(out)

def fld(n, wire, value):
    key = vi((n << 3) | wire)
    if wire == 0: return key + vi(value)
    if wire == 2: return key + vi(len(value)) + value
    raise ValueError

def geosite_fixture():
    # GeoSite(code="sample", Domain(type=Domain, value="example.com"))
    domain = fld(1, 0, 2) + fld(2, 2, b"example.com")
    entry = fld(1, 2, b"sample") + fld(2, 2, domain)
    return fld(1, 2, entry)

def geoip_fixture():
    # GeoIP(country_code="zz", CIDR(ip=192.0.2.0, prefix=24))
    cidr = fld(1, 2, bytes([192, 0, 2, 0])) + fld(2, 0, 24)
    entry = fld(1, 2, b"zz") + fld(2, 2, cidr)
    return fld(1, 2, entry)

class ProtobufDatTests(unittest.TestCase):
    def test_read_geosite_and_geoip(self):
        with tempfile.TemporaryDirectory() as td:
            gs, gi = Path(td)/"geosite.dat", Path(td)/"geoip.dat"
            gs.write_bytes(geosite_fixture()); gi.write_bytes(geoip_fixture())
            self.assertEqual(read_geosite(gs)["sample"][0], {"type": 2, "value": "example.com"})
            self.assertEqual(read_geoip(gi)["zz"], ["192.0.2.0/24"])

    def test_expand_tag_selectors(self):
        rules = [{"id":"test", "domain_sets":["sample"], "ip_sets":["zz"], "domains":[], "ips":[]}]
        expanded = expand_selectors(rules, {"sample":[{"type":2,"value":"example.com"}]}, {"zz":["192.0.2.0/24"]})
        self.assertEqual(expanded["test"]["domain_suffix"], ["example.com"])
        self.assertEqual(expanded["test"]["ip_cidr"], ["192.0.2.0/24"])

    def test_missing_tag_fails_closed(self):
        with self.assertRaises(DatFormatError):
            expand_selectors([{"id":"x","domain_sets":["missing"]}], {}, {})

if __name__ == "__main__": unittest.main()
