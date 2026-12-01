"""Verified upstream asset synchronizer.

Downloads are staged, SHA-256 checked, then atomically promoted. A failed
update never overwrites the last known-good asset.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TIMEOUT = 45
MAX_ASSET_BYTES = 512 * 1024 * 1024

class SourceSyncError(RuntimeError):
    pass


def _download(url: str, destination: Path, timeout: int = DEFAULT_TIMEOUT) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "V2Ray-Rules-Pro/0.2 (+https://github.com/)"})
    digest = hashlib.sha256()
    total = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=destination.name + ".", suffix=".part", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as output, urllib.request.urlopen(request, timeout=timeout) as response:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ASSET_BYTES:
                    raise SourceSyncError(f"Asset exceeds size limit: {url}")
                digest.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if total == 0:
            raise SourceSyncError(f"Empty response: {url}")
        os.replace(tmp_name, destination)
        return digest.hexdigest()
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def _expected_sha256(text: str) -> str:
    match = re.search(r"\b([a-fA-F0-9]{64})\b", text)
    if not match:
        raise SourceSyncError("Checksum response does not contain a SHA-256 digest")
    return match.group(1).lower()


def sync_asset(name: str, asset_url: str, checksum_url: str, target: Path) -> dict:
    """Fetch checksum first, then asset, verify and atomically keep the asset."""
    with urllib.request.urlopen(urllib.request.Request(checksum_url, headers={"User-Agent": "V2Ray-Rules-Pro/0.2"}), timeout=DEFAULT_TIMEOUT) as response:
        checksum_text = response.read(4096).decode("utf-8", errors="replace")
    expected = _expected_sha256(checksum_text)

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, staged_name = tempfile.mkstemp(prefix=target.name + ".verify.", dir=target.parent)
    os.close(fd)
    staged = Path(staged_name)
    try:
        actual = _download(asset_url, staged)
        if actual != expected:
            raise SourceSyncError(f"SHA-256 mismatch for {name}: expected {expected}, got {actual}")
        os.replace(staged, target)
        os.chmod(target, 0o644)
    finally:
        staged.unlink(missing_ok=True)
    return {"name": name, "url": asset_url, "sha256": actual, "bytes": target.stat().st_size}


def sync_official_assets(output_dir: Path | None = None) -> dict:
    """Synchronize all official assets transactionally.

    Every asset is downloaded to a staging file and verified before any of
    the previous known-good files are replaced.
    """
    output_dir = output_dir or (ROOT / "sources/upstream/v2fly")
    assets = [
        ("dlc.dat", "https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat", "https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat.sha256sum"),
        ("dlc.dat_plain.yml", "https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat_plain.yml", "https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat_plain.yml.sha256sum"),
        ("geoip.dat", "https://github.com/v2fly/geoip/releases/latest/download/geoip.dat", "https://github.com/v2fly/geoip/releases/latest/download/geoip.dat.sha256sum"),
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    staged_files, results = [], []
    try:
        for filename, url, checksum_url in assets:
            with urllib.request.urlopen(urllib.request.Request(checksum_url, headers={"User-Agent": "V2Ray-Rules-Pro/0.2"}), timeout=DEFAULT_TIMEOUT) as response:
                checksum_text = response.read(4096).decode("utf-8", errors="replace")
            expected = _expected_sha256(checksum_text)
            fd, staged_name = tempfile.mkstemp(prefix=filename + ".stage.", dir=output_dir)
            os.close(fd)
            staged = Path(staged_name)
            staged_files.append((staged, output_dir / filename))
            actual = _download(url, staged)
            if actual != expected:
                raise SourceSyncError(f"SHA-256 mismatch for {filename}: expected {expected}, got {actual}")
            results.append({"name": filename, "url": url, "sha256": actual, "bytes": staged.stat().st_size})
        # Promote only after all three downloads and checksums have succeeded.
        for staged, target in staged_files:
            os.replace(staged, target)
            # mkstemp creates 0600 files; promoted assets should be readable.
            os.chmod(target, 0o644)
    except SourceSyncError:
        raise
    except Exception as exc:
        raise SourceSyncError(f"Official V2Fly sync failed: {exc}") from exc
    finally:
        for staged, _ in staged_files:
            staged.unlink(missing_ok=True)
    manifest = {
        "schema_version": 1,
        "source": "V2Fly official releases",
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "assets": results,
    }
    manifest_path = output_dir / "manifest.json"
    fd, temp_name = tempfile.mkstemp(prefix="manifest.", dir=output_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temp_name, manifest_path)
        os.chmod(manifest_path, 0o644)
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return manifest
