from __future__ import annotations
import json, ipaddress, re
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]

class BuildError(Exception):
    pass

def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"Cannot read {path}: {exc}") from exc

def load_config():
    return load_json(ROOT / "config/project.json")

def load_rules():
    data = load_json(ROOT / "rules/rules.json")
    if data.get("schema_version") != 1 or not isinstance(data.get("rules"), list):
        raise BuildError("Unsupported rules schema")
    return data["rules"]

def normalize_rule(rule):
    r = dict(rule)
    r.setdefault("domain_sets", []); r.setdefault("ip_sets", [])
    r.setdefault("domains", []); r.setdefault("ips", [])
    r.setdefault("enabled", True)
    return r

# A domain label is 1-63 chars, alphanumerics/hyphen, never starting or
# ending with a hyphen; labels are dot-joined, no empty labels ("a..b"),
# no leading/trailing dot. The old pattern allowed ".." and "-x" labels.
_DOMAIN_RE = re.compile(r"(?i)(?:\*\.)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))*\Z")

# Upstream geoip tags that V2Fly removed: the official geoip.dat
# (2026-11-30, 253 tags) is country codes + private only. Any rule still
# referencing one of these fails closed at DAT load; catch it earlier here.
REMOVED_UPSTREAM_GEOIP_TAGS = frozenset({
    "cloudflare", "cloudfront", "facebook", "fastly", "google",
    "netflix", "telegram", "tor", "twitter",
})


def validate(rules, config, check_catalog=True):
    errors, warnings = [], []
    ids, domain_owners, ip_owners = set(), defaultdict(list), defaultdict(list)
    catalog = config.get("tag_catalog", {})
    seen_priorities = {}
    for raw in rules:
        r = normalize_rule(raw)
        rid = r.get("id")
        if not rid or rid in ids: errors.append(f"Missing or duplicate rule id: {rid}")
        ids.add(rid)
        if r.get("action") not in config.get("outbounds", {}): errors.append(f"{rid}: unknown action {r.get('action')}")
        priority = r.get("priority", 500)
        if not isinstance(priority, int) or isinstance(priority, bool):
            errors.append(f"{rid}: priority must be an integer, got {priority!r}")
        elif priority in seen_priorities:
            warnings.append(f"Duplicate priority {priority}: {seen_priorities[priority]} and {rid} (tie broken by rule id)")
        else:
            seen_priorities[priority] = rid
        for tag in r["domain_sets"]:
            if check_catalog and tag not in catalog.get("geosite", []): errors.append(f"{rid}: unknown geosite tag in static catalog: {tag}")
            domain_owners[tag].append((rid, r.get("action")))
        for tag in r["ip_sets"]:
            if check_catalog and tag not in catalog.get("geoip", []): errors.append(f"{rid}: unknown geoip tag in static catalog: {tag}")
            if tag.lower() in REMOVED_UPSTREAM_GEOIP_TAGS:
                errors.append(f"{rid}: geoip:{tag} was removed from official V2Fly geoip.dat; use explicit CIDRs instead")
            ip_owners[tag].append((rid, r.get("action")))
        for domain in r["domains"]:
            if not isinstance(domain, str) or not _DOMAIN_RE.fullmatch(domain):
                errors.append(f"{rid}: invalid domain: {domain}")
        for ip in r["ips"]:
            try: ipaddress.ip_network(ip, strict=False)
            except ValueError: errors.append(f"{rid}: invalid IP/CIDR: {ip}")
    # Fix (0.3.1): the old ``{**domain_owners, **ip_owners}`` merge silently
    # dropped one side when the same tag name (e.g. "cn", "private")
    # appeared in both geosite and geoip. Check each namespace separately.
    for namespace, owners_map in (("geosite", domain_owners), ("geoip", ip_owners)):
        for tag, owners in owners_map.items():
            actions = {a for _, a in owners}
            if len(actions) > 1: warnings.append(f"{namespace} selector '{tag}' has conflicting actions: {', '.join(sorted(actions))}")
    priorities = [normalize_rule(r).get("priority", 500) for r in rules if normalize_rule(r)["enabled"]]
    if priorities != sorted(priorities): warnings.append("Rules are not ordered by ascending priority; compiler will sort them")
    return errors, warnings

def enabled_rules(rules, config):
    ads_enabled = bool(config.get("defaults", {}).get("ads_enabled", False))
    return sorted([normalize_rule(r) for r in rules if r.get("enabled", True) and (r.get("category") != "advertising" or ads_enabled)], key=lambda x: (x.get("priority", 500), x["id"]))

def build_ir(rules, config):
    return {"schema_version": 1, "project": config["project"], "version": config["version"],
            "defaults": config["defaults"], "rules": enabled_rules(rules, config)}
