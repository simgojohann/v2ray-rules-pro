from __future__ import annotations
import json, shutil, subprocess
from pathlib import Path

class SingBoxCompileError(RuntimeError):
    pass


def compile_singbox_route(ir, config, expanded=None):
    """Build route fragment and local rule-set declarations for generated SRS."""
    route_rules, declarations = [], []
    expanded = expanded or {}
    for r in ir["rules"]:
        selectors = expanded.get(r["id"], {})
        refs = []
        has_domains = any(selectors.get(k) for k in ("domain", "domain_suffix", "domain_keyword", "domain_regex"))
        has_ips = bool(selectors.get("ip_cidr"))
        if not expanded:
            has_domains = bool(r.get("domain_sets") or r.get("domains"))
            has_ips = bool(r.get("ip_sets") or r.get("ips"))
        if has_domains:
            tag = "vrp-" + r["id"] + "-domain"
            refs.append(tag)
            declarations.append({"type": "local", "tag": tag, "format": "binary", "path": f"./rules/{tag}.srs"})
        if has_ips:
            tag = "vrp-" + r["id"] + "-ip"
            refs.append(tag)
            declarations.append({"type": "local", "tag": tag, "format": "binary", "path": f"./rules/{tag}.srs"})
        if refs:
            route_rules.append({"rule_set": refs, "outbound": config["outbounds"][r["action"]]})
    return {"route": {"rule_set": declarations, "rules": route_rules,
                       "final": config["outbounds"][ir["defaults"]["fallback"]]}}


def _source_rule(selectors: dict) -> dict:
    rule = {}
    for key in ("domain", "domain_suffix", "domain_keyword", "domain_regex", "ip_cidr"):
        values = selectors.get(key, [])
        if values:
            rule[key] = sorted(set(values))
    return rule


def compile_srs(ir, expanded: dict, output_dir: Path, sing_box_bin: str = "sing-box", version: int = 5) -> dict:
    """Compile per-rule domain/IP source sets to .srs using official sing-box CLI."""
    binary = shutil.which(sing_box_bin)
    if not binary:
        raise SingBoxCompileError(f"sing-box CLI not found: {sing_box_bin}")
    rules_dir = output_dir / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    result = {"compiled": [], "binary": binary, "rule_set_version": version, "dropped_empty_rules": []}
    for rule in ir["rules"]:
        selectors = expanded.get(rule["id"])
        if selectors is None:
            raise SingBoxCompileError(f"No expanded DAT selectors for rule {rule['id']}")
        if not any(selectors.get(k) for k in ("domain", "domain_suffix", "domain_keyword", "domain_regex", "ip_cidr")):
            result["dropped_empty_rules"].append(rule["id"])
            continue
        for kind, suffix in (("domain", "domain"), ("ip_cidr", "ip")):
            source_rule = _source_rule({kind: selectors.get(kind, [])} if kind == "ip_cidr" else selectors)
            # Keep IP and domain rule sets separate; a source rule set may contain only one family.
            if kind == "domain":
                source_rule = {k: v for k, v in source_rule.items() if k != "ip_cidr"}
            if not source_rule:
                continue
            tag = f"vrp-{rule['id']}-{suffix}"
            source = rules_dir / f"{tag}.json"
            target = rules_dir / f"{tag}.srs"
            source.write_text(json.dumps({"version": version, "rules": [source_rule]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            proc = subprocess.run([binary, "rule-set", "compile", "--output", str(target), str(source)], capture_output=True, text=True)
            if proc.returncode != 0 or not target.exists() or target.stat().st_size == 0:
                raise SingBoxCompileError(f"SRS compile failed for {tag}: {proc.stderr.strip() or proc.stdout.strip()}")
            result["compiled"].append({"tag": tag, "source": str(source), "path": str(target), "bytes": target.stat().st_size})
    return result
