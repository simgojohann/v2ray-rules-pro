from __future__ import annotations
import hashlib
import ipaddress
import json
import re
import urllib.request
from pathlib import Path

ANTI_AD_API = "https://api.github.com/repos/privacy-protection-tools/anti-AD/commits?path=anti-ad-domains.txt&per_page=1"
ANTI_AD_RAW = "https://raw.githubusercontent.com/privacy-protection-tools/anti-AD/{revision}/anti-ad-domains.txt"
DOMAIN_RE = re.compile(r"(?i)^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))+$")

class CommunitySourceError(RuntimeError):
    pass


def parse_domain_blocklist(text: str) -> tuple[list[str], dict]:
    """Parse plain domain/hosts entries. Unsupported syntax is counted, not guessed."""
    domains, skipped = set(), 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!", "[")): continue
        line = line.split("#", 1)[0].strip()
        if not line: continue
        fields = line.split()
        candidate = fields[-1] if len(fields) > 1 and fields[0] in ("0.0.0.0", "127.0.0.1", "::", "::1") else fields[0]
        candidate = candidate.lower().rstrip(".")
        if candidate.startswith("||") and candidate.endswith("^"):
            candidate = candidate[2:-1]
        if candidate.startswith("@@") or "*" in candidate or "/" in candidate:
            skipped += 1; continue
        try:
            ipaddress.ip_address(candidate)
            skipped += 1; continue
        except ValueError:
            pass
        if DOMAIN_RE.fullmatch(candidate): domains.add(candidate)
        else: skipped += 1
    result = sorted(domains)
    return result, {"unique_domain_count": len(result), "skipped_line_count": skipped, "input_line_count": len(text.splitlines())}


def sync_anti_ad(root: Path, url: str | None = None, timeout: int = 45) -> dict:
    revision = None
    if url is None:
        api_request = urllib.request.Request(ANTI_AD_API, headers={"User-Agent": "V2Ray-Rules-Pro/0.3", "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(api_request, timeout=timeout) as response:
                commits = json.loads(response.read().decode("utf-8"))
            if not commits or not isinstance(commits, list) or not commits[0].get("sha"):
                raise CommunitySourceError("GitHub API returned no anti-AD revision")
            revision = commits[0]["sha"]
        except CommunitySourceError:
            raise
        except Exception as exc:
            raise CommunitySourceError(f"cannot resolve anti-AD revision: {exc}") from exc
        url = ANTI_AD_RAW.format(revision=revision)
    request = urllib.request.Request(url, headers={"User-Agent": "V2Ray-Rules-Pro/0.3"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            final_url = response.geturl()
    except Exception as exc:
        raise CommunitySourceError(f"anti-AD download failed: {exc}") from exc
    if not body or len(body) > 20 * 1024 * 1024:
        raise CommunitySourceError("anti-AD response is empty or exceeds 20 MiB safety limit")
    try: decoded = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc: raise CommunitySourceError("anti-AD list is not UTF-8") from exc
    domains, stats = parse_domain_blocklist(decoded)
    if len(domains) < 1000:
        raise CommunitySourceError(f"anti-AD list unexpectedly small ({len(domains)} domains); refusing promotion")
    target = root / "sources/community/anti-ad"
    target.mkdir(parents=True, exist_ok=True)
    data_path = target / "anti-ad-domains.txt"
    temp = data_path.with_suffix(".txt.tmp")
    temp.write_bytes(body); temp.replace(data_path)
    manifest = {"source": "privacy-protection-tools/anti-AD", "license": "MIT", "revision": revision, "url": final_url,
                "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "parser": "plain-domain-hosts-v1", **stats}
    manifest_path = target / "manifest.json"
    tmp_manifest = manifest_path.with_suffix(".json.tmp")
    tmp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_manifest.replace(manifest_path)
    return manifest


def load_anti_ad(root: Path) -> tuple[list[str], dict]:
    target = root / "sources/community/anti-ad"
    data_path, manifest_path = target / "anti-ad-domains.txt", target / "manifest.json"
    if not data_path.exists() or not manifest_path.exists():
        raise CommunitySourceError("ads are enabled but anti-AD data is missing; run with --sync-community")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    body = data_path.read_bytes()
    if hashlib.sha256(body).hexdigest() != manifest.get("sha256"):
        raise CommunitySourceError("anti-AD checksum mismatch; refusing to use modified data")
    domains, stats = parse_domain_blocklist(body.decode("utf-8-sig"))
    if len(domains) < 1000: raise CommunitySourceError("anti-AD data failed minimum-size validation")
    return domains, {**manifest, "loaded": stats}
