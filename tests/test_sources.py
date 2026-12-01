import hashlib, sys, tempfile, unittest
from pathlib import Path
from urllib.parse import urljoin
from engine.sources import sync_asset, SourceSyncError

class SourceSyncTests(unittest.TestCase):
    def test_verified_asset_promoted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            payload = b"official-data-test"
            digest = hashlib.sha256(payload).hexdigest()
            asset = root / "asset.bin"
            checksum = root / "asset.sha256sum"
            asset.write_bytes(payload)
            checksum.write_text(f"{digest}  asset.bin\n", encoding="utf-8")
            target = root / "out" / "asset.bin"
            result = sync_asset("asset.bin", asset.as_uri(), checksum.as_uri(), target)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(result["sha256"], digest)

    def test_bad_checksum_does_not_overwrite_previous_asset(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            asset = root / "asset.bin"; asset.write_bytes(b"new-content")
            checksum = root / "asset.sha256sum"; checksum.write_text("0" * 64, encoding="utf-8")
            target = root / "out" / "asset.bin"; target.parent.mkdir(); target.write_bytes(b"last-known-good")
            with self.assertRaises(SourceSyncError):
                sync_asset("asset.bin", asset.as_uri(), checksum.as_uri(), target)
            self.assertEqual(target.read_bytes(), b"last-known-good")

if __name__ == "__main__": unittest.main()
