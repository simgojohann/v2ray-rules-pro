from __future__ import annotations
import json, shutil, subprocess, tempfile
from pathlib import Path

class MihomoCompileError(RuntimeError):
    pass


def compile_mihomo(ir, config):
    """Generate Mihomo rules using V2Fly geodata mode (fallback / legacy)."""
    lines = []
    for r in ir["rules"]:
        policy = config["outbounds"][r["action"]]
        for tag in r["domain_sets"]: lines.append(f"  - GEOSITE,{tag},{policy}")
        for domain in r["domains"]: lines.append(f"  - DOMAIN-SUFFIX,{domain.removeprefix('*.')},{policy}")
        for tag in r["ip_sets"]: lines.append(f"  - GEOIP,{tag},{policy}")
        for ip in r["ips"]: lines.append(f"  - IP-CIDR,{ip},{policy},no-resolve")
    lines.append(f"  - MATCH,{config['outbounds'][ir['defaults']['fallback']]}")
    return "# Legacy geodata-mode rules section\nrules:\n" + "\n".join(lines) + "\n"


def _run_mrs(binary, source, target, behavior):
    proc = subprocess.run([binary, "convert-ruleset", behavior, "yaml", str(source), str(target)], capture_output=True, text=True)
    if proc.returncode != 0 or not target.exists() or target.stat().st_size == 0:
        raise MihomoCompileError(f"MRS compile failed for {target.name}: {proc.stderr.strip() or proc.stdout.strip()}")
    # Mihomo only warns ("invalid Ipcidr: [...]") for entries it drops
    # and can still exit 0, so a warning here means the .mrs is
    # silently incomplete. Fail closed instead.
    if "invalid" in proc.stderr.lower():
        raise MihomoCompileError(f"MRS compile dropped entries for {target.name}: {proc.stderr.strip()}")


def compile_mrs(ir, expanded: dict, config: dict, output_dir: Path, mihomo_bin: str = "mihomo") -> dict:
    """Compile expanded official DAT selectors into MRS and classical YAML."""
    binary = shutil.which(mihomo_bin)
    if not binary:
        raise MihomoCompileError(f"Mihomo CLI not found: {mihomo_bin}")
    rules_dir = output_dir / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    providers, references, compiled, dropped_empty = {}, [], [], []
    with tempfile.TemporaryDirectory(prefix="vrp-mihomo-") as temp:
        temp_dir = Path(temp)
        for rule in ir["rules"]:
            selectors = expanded.get(rule["id"])
            if selectors is None:
                raise MihomoCompileError(f"No expanded DAT selectors for rule {rule['id']}")
            # A rule whose selectors expand to nothing used to vanish
            # silently (no provider, no reference). Record it so the
            # build report can warn instead of pretending it shipped.
            if not any(selectors.get(k) for k in ("domain", "domain_suffix", "domain_keyword", "domain_regex", "ip_cidr")):
                dropped_empty.append(rule["id"])
                continue
            policy = config["outbounds"][rule["action"]]
            names = []
            # MRS source format is NOT the same as Mihomo's `rules:`
            # section. Verified against real Mihomo v1.19.34
            # (2026-11-30): for `convert-ruleset domain`, a full domain
            # is a plain entry ("example.com") and a suffix is
            # "+.example.com". The old code wrote "DOMAIN,example.com"
            # / "DOMAIN-SUFFIX,example.com", which Mihomo accepted
            # silently but compiled as the literal domain
            # "domain,example.com" (visible reversed in the .mrs
            # bytes) — every domain rule was broken. For `ipcidr`,
            # entries are plain CIDRs ("192.0.2.0/24"); the old
            # "IP-CIDR,..." form was rejected with "invalid Ipcidr"
            # warnings and then `panic: empty rule`, aborting the
            # whole build on the first IP rule. Keyword/regex patterns
            # remain in a classical YAML provider, where the
            # "DOMAIN-KEYWORD,..." / "DOMAIN-REGEX,..." form IS correct.
            domain_lines = (list(selectors.get("domain", [])) +
                            [f"+.{x}" for x in selectors.get("domain_suffix", [])])
            if domain_lines:
                name = f"vrp-{rule['id']}-domain"
                src, dst = temp_dir / f"{name}.yaml", rules_dir / f"{name}.mrs"
                src.write_text("payload:\n" + "".join(f"  - {json.dumps(x)}\n" for x in sorted(set(domain_lines))), encoding="utf-8")
                _run_mrs(binary, src, dst, "domain")
                providers[name] = {"type": "file", "behavior": "domain", "format": "mrs", "path": f"./rules/{name}.mrs"}
                names.append(name); compiled.append({"name": name, "behavior": "domain", "bytes": dst.stat().st_size})
            ip_lines = list(selectors.get("ip_cidr", []))
            if ip_lines:
                name = f"vrp-{rule['id']}-ip"
                src, dst = temp_dir / f"{name}.yaml", rules_dir / f"{name}.mrs"
                src.write_text("payload:\n" + "".join(f"  - {json.dumps(x)}\n" for x in sorted(set(ip_lines))), encoding="utf-8")
                _run_mrs(binary, src, dst, "ipcidr")
                providers[name] = {"type": "file", "behavior": "ipcidr", "format": "mrs", "path": f"./rules/{name}.mrs"}
                names.append(name); compiled.append({"name": name, "behavior": "ipcidr", "bytes": dst.stat().st_size})
            classic = ([f"DOMAIN-KEYWORD,{x}" for x in selectors.get("domain_keyword", [])] +
                       [f"DOMAIN-REGEX,{x}" for x in selectors.get("domain_regex", [])])
            if classic:
                name = f"vrp-{rule['id']}-classical"
                dst = rules_dir / f"{name}.yaml"
                dst.write_text("payload:\n" + "".join(f"  - {json.dumps(x)}\n" for x in sorted(set(classic))), encoding="utf-8")
                providers[name] = {"type": "file", "behavior": "classical", "format": "yaml", "path": f"./rules/{name}.yaml"}
                names.append(name); compiled.append({"name": name, "behavior": "classical", "bytes": dst.stat().st_size})
            for name in names:
                references.append(f"  - RULE-SET,{name},{policy}")
    providers_yaml = ["rule-providers:"]
    for name, spec in providers.items():
        providers_yaml.append(f"  {name}:")
        for key, value in spec.items(): providers_yaml.append(f"    {key}: {json.dumps(value)}")
    rules_yaml = "rules:\n" + "\n".join(references) + f"\n  - MATCH,{config['outbounds'][ir['defaults']['fallback']]}\n"
    (output_dir / "rules.yaml").write_text("# Generated by V2Ray Rules Pro\n" + "\n".join(providers_yaml) + "\n\n" + rules_yaml, encoding="utf-8")
    return {"binary": binary, "providers": providers, "compiled": compiled, "dropped_empty_rules": dropped_empty}
