#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, shutil
from pathlib import Path
from engine.core import ROOT, load_config, load_rules, validate, build_ir, BuildError
from engine.protobuf_dat import read_geosite, read_geoip, expand_selectors, DatFormatError
from engine.sources import sync_official_assets, SourceSyncError
from engine.conflicts import audit_exact_overlaps
from engine.coverage import build_coverage_report, audit_semantic_overlaps
from engine.community import sync_anti_ad, load_anti_ad, CommunitySourceError
from adapters.xray.compiler import compile_xray
from adapters.mihomo.compiler import compile_mihomo, compile_mrs, MihomoCompileError
from adapters.singbox.compiler import compile_singbox_route, compile_srs, SingBoxCompileError
from engine.groups import load_groups, validate_groups, build_mihomo_proxy_groups, build_singbox_groups, build_xray_balancers
from engine.fullconfig import build_mihomo_full_config, build_singbox_full_config, build_xray_full_config


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def manifest_is_valid(dat_dir: Path) -> tuple[bool, dict | None]:
    path = dat_dir / "manifest.json"
    if not path.exists(): return False, None
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
        assets = {item["name"]: item for item in manifest.get("assets", [])}
        # Fix (0.3.1): the old check only required dlc.dat + geoip.dat,
        # so a manifest missing dlc.dat_plain.yml still counted as
        # verified. All three synced assets must be present and match.
        for required in ("dlc.dat", "dlc.dat_plain.yml", "geoip.dat"):
            if required not in assets: return False, manifest
        for name, item in assets.items():
            file_path = dat_dir / name
            if not file_path.exists(): return False, manifest
            digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
            if digest != item.get("sha256"): return False, manifest
        return manifest.get("source") == "V2Fly official releases", manifest
    except (OSError, ValueError, KeyError, TypeError):
        return False, None


def main():
    p = argparse.ArgumentParser(description="Build V2Ray Rules Pro outputs for Xray, Mihomo and sing-box")
    p.add_argument("--ads", choices=["on", "off"], default=None, help="Override optional advertising module")
    p.add_argument("--output", default="output", help="Output directory")
    p.add_argument("--dat-dir", default="sources/upstream/v2fly", help="Directory containing dlc.dat/geosite.dat and geoip.dat")
    p.add_argument("--sync-official", action="store_true", help="Download official V2Fly DAT assets and verify SHA-256")
    p.add_argument("--sync-community", action="store_true", help="Download the optional MIT-licensed anti-AD domain list")
    p.add_argument("--compile-binaries", action="store_true", help="Compile Mihomo MRS and sing-box SRS with their official CLIs")
    p.add_argument("--mihomo-bin", default="mihomo")
    p.add_argument("--sing-box-bin", default="sing-box")
    p.add_argument("--sing-box-rule-set-version", type=int, default=None, choices=[1,2,3,4,5],
                   help="Override config/project.json sing_box_rule_set_version (default: use config)")
    args = p.parse_args()

    config = load_config()
    groups = load_groups()
    group_errors = validate_groups(groups)
    if group_errors:
        print("GROUP VALIDATION FAILED:")
        for error in group_errors: print(" -", error)
        raise SystemExit(1)
    # Fix (0.3.1): the old default of 5 ignored config/project.json
    # entirely, so changing sing_box_rule_set_version there had no
    # effect. The config value is now authoritative unless overridden.
    if args.sing_box_rule_set_version is None:
        args.sing_box_rule_set_version = int(config.get("sing_box_rule_set_version", 5))
    if args.ads is not None: config["defaults"]["ads_enabled"] = args.ads == "on"
    rules = load_rules()
    # Runtime DAT parsing below is authoritative. Static tag_catalog is retained
    # as editor metadata, not treated as the current upstream source of truth.
    errors, warnings = validate(rules, config, check_catalog=False)
    if errors:
        print("VALIDATION FAILED:")
        for error in errors: print(" -", error)
        raise SystemExit(1)

    dat_dir = ROOT / args.dat_dir
    if args.sync_official:
        manifest = sync_official_assets(dat_dir)
        print(f"Synced {len(manifest['assets'])} official V2Fly assets with SHA-256 verification")
    if args.sync_community:
        community_manifest = sync_anti_ad(ROOT)
        print(f"Synced anti-AD: {community_manifest['unique_domain_count']} unique domains")
    else:
        community_manifest = None

    if config["defaults"].get("ads_enabled", False):
        ad_domains, ad_manifest = load_anti_ad(ROOT)
        for rule in rules:
            if rule.get("id") == "ads-anti-ad":
                rule["domains"] = ad_domains
                break
        else:
            raise SystemExit("ads are enabled but rules/rules.json has no ads-anti-ad rule")
    else:
        ad_manifest = None

    ir = build_ir(rules, config)
    out = ROOT / args.output
    out.mkdir(parents=True, exist_ok=True)
    (out / "mihomo").mkdir(parents=True, exist_ok=True)
    write_json(out / "ir.json", ir)
    xray_routing = compile_xray(ir, config)
    write_json(out / "xray/routing.json", xray_routing)
    (out / "mihomo/rules-legacy-geodata.yaml").write_text(compile_mihomo(ir, config), encoding="utf-8")
    # Phase 3.2: region-group fragments for all three clients.
    (out / "mihomo/proxy-groups.yaml").write_text(build_mihomo_proxy_groups(groups), encoding="utf-8")
    write_json(out / "sing-box/groups.json", build_singbox_groups(groups))
    write_json(out / "xray/balancers.json", build_xray_balancers(groups))
    singbox_route, mihomo_providers = None, None

    geosite_path = dat_dir / "dlc.dat"
    if not geosite_path.exists(): geosite_path = dat_dir / "geosite.dat"
    geoip_path = dat_dir / "geoip.dat"
    has_dat = geosite_path.exists() and geoip_path.exists()
    official_verified, source_manifest = manifest_is_valid(dat_dir)
    report = {
        "status": "passed", "phase": 3, "rules_total": len(rules), "rules_enabled": len(ir["rules"]),
        "ads_enabled": config["defaults"]["ads_enabled"], "fallback": config["defaults"]["fallback"],
        "warnings": warnings, "dat_loaded": False, "official_source_checksum_verified": False,
        "binary_compilation": False, "outputs": ["ir.json", "xray/routing.json", "mihomo/rules-legacy-geodata.yaml"],
        "deployment_ready": False, "community_sources": {"anti_ad_synced_this_run": bool(community_manifest), "anti_ad_loaded": bool(ad_manifest), "anti_ad_manifest": ad_manifest or community_manifest},
    }

    if has_dat:
        try:
            geosite = read_geosite(geosite_path)
            geoip = read_geoip(geoip_path)
            expanded = expand_selectors(ir["rules"], geosite, geoip)
        except DatFormatError as exc:
            raise SystemExit(f"DAT validation failed: {exc}") from exc
        xray_dir, mihomo_dir = out / "xray", out / "mihomo"
        xray_dir.mkdir(parents=True, exist_ok=True); mihomo_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(geosite_path, xray_dir / "geosite.dat")
        shutil.copy2(geoip_path, xray_dir / "geoip.dat")
        shutil.copy2(geosite_path, mihomo_dir / "geosite.dat")
        shutil.copy2(geoip_path, mihomo_dir / "geoip.dat")
        overlap_report = audit_exact_overlaps(ir["rules"], expanded)
        semantic_overlap_report = audit_semantic_overlaps(ir["rules"], expanded)
        coverage_report = build_coverage_report(ir["rules"], expanded, geosite, geoip)
        write_json(out / "audit/overlaps.json", overlap_report)
        write_json(out / "audit/semantic-overlaps.json", semantic_overlap_report)
        write_json(out / "audit/coverage.json", coverage_report)
        write_json(out / "audit/dat-index.json", {
            "geosite_tag_count": len(geosite), "geoip_tag_count": len(geoip),
            "rules_expanded": len(expanded),
            "expanded_selector_counts": {rid: {key: len(values) for key, values in selectors.items()} for rid, selectors in expanded.items()},
            "source_files": {"geosite": geosite_path.name, "geoip": geoip_path.name},
            "source_provenance": "V2Fly official releases; checksums verified" if official_verified else "External snapshot; provenance/checksum not verified",
            "selectors_verified": True,
        })
        report.update({
            "dat_loaded": True, "official_source_checksum_verified": official_verified,
            "dat_tag_counts": {"geosite": len(geosite), "geoip": len(geoip)},
            "expanded_rule_count": len(expanded),
            "outputs": report["outputs"] + ["xray/geosite.dat", "xray/geoip.dat", "mihomo/geosite.dat", "mihomo/geoip.dat", "audit/dat-index.json", "audit/overlaps.json", "audit/semantic-overlaps.json", "audit/coverage.json"],
            "exact_overlap_audit": {"domain_cross_action_conflicts": overlap_report["domains"]["cross_action_conflict_count"], "ip_cross_action_conflicts": overlap_report["ip_cidr"]["cross_action_conflict_count"]},
            "semantic_overlap_audit": {"domain_conflicts": semantic_overlap_report["domain_conflict_count"], "ip_cidr_conflicts": semantic_overlap_report["ip_cidr_conflict_count"]},
            "coverage_summary": coverage_report["selected"],
        })
        if source_manifest:
            report["source_manifest"] = source_manifest
        if args.compile_binaries:
            try:
                mihomo_result = compile_mrs(ir, expanded, config, mihomo_dir, args.mihomo_bin)
                singbox_result = compile_srs(ir, expanded, out / "sing-box", args.sing_box_bin, args.sing_box_rule_set_version)
            except (MihomoCompileError, SingBoxCompileError) as exc:
                raise SystemExit(str(exc)) from exc
            write_json(out / "audit/mihomo-compile.json", mihomo_result)
            write_json(out / "audit/sing-box-compile.json", singbox_result)
            singbox_route = compile_singbox_route(ir, config, expanded)
            mihomo_providers = mihomo_result["providers"]
            write_json(out / "sing-box/route.json", singbox_route)
            report["binary_compilation"] = True
            # Fix (0.3.1): deployment_ready used to be True whenever
            # MRS/SRS compiled, even from an unverified legacy DAT
            # snapshot. It now also requires verified official data.
            report["deployment_ready"] = bool(official_verified)
            if not official_verified:
                report["warnings"].append("MRS/SRS compiled, but DAT provenance is unverified; run with --sync-official for a deployable build")
            dropped = sorted(set(mihomo_result.get("dropped_empty_rules", [])) | set(singbox_result.get("dropped_empty_rules", [])))
            if dropped:
                report["warnings"].append(f"Rules expanded to empty selectors and were dropped from MRS/SRS: {', '.join(dropped)}")
                report["dropped_empty_rules"] = dropped
            if coverage_report.get("empty_rules"):
                report["warnings"].append(f"Empty rules in coverage report: {', '.join(coverage_report['empty_rules'])}")
            report["outputs"] += ["mihomo/rules.yaml", "sing-box/route.json", "mihomo/rules/*.mrs", "sing-box/rules/*.srs"]
            report["compiled_assets"] = {
                "mihomo_mrs": sum(1 for item in mihomo_result["compiled"] if item["behavior"] in ("domain", "ipcidr")),
                "mihomo_classical_yaml": sum(1 for item in mihomo_result["compiled"] if item["behavior"] == "classical"),
                "sing_box_srs": len(singbox_result["compiled"]),
            }
        else:
            singbox_route = compile_singbox_route(ir, config, expanded)
            write_json(out / "sing-box/route-template.json", singbox_route)
            report["warnings"].append("DAT selectors validated and expanded; run with --compile-binaries to generate deployable MRS/SRS assets")
            report["outputs"].append("sing-box/route-template.json")
    else:
        if args.compile_binaries:
            raise SystemExit(f"Cannot compile MRS/SRS without a matching geosite and geoip DAT pair in {dat_dir}; use --sync-official")
        report["warnings"].append(f"No DAT pair found under {dat_dir}; run with --sync-official or provide --dat-dir")
        singbox_route = compile_singbox_route(ir, config)
        write_json(out / "sing-box/route-template.json", singbox_route)
        report["outputs"].append("sing-box/route-template.json")

    # Phase 3.2: ready-to-use full configs (DNS/Fake-IP/TUN + groups).
    # Mihomo uses the MRS rule-providers when binaries were compiled,
    # otherwise the legacy geodata rules; both point at service groups.
    (out / "mihomo/config.yaml").write_text(
        build_mihomo_full_config(ir, config, groups, mihomo_providers), encoding="utf-8")
    write_json(out / "sing-box/config.json",
               build_singbox_full_config(ir, config, groups, singbox_route))
    write_json(out / "xray/config.json",
               build_xray_full_config(ir, config, groups, xray_routing))
    report["outputs"] += ["mihomo/proxy-groups.yaml", "mihomo/config.yaml",
                          "sing-box/groups.json", "sing-box/config.json",
                          "xray/balancers.json", "xray/config.json"]
    report["groups"] = {"regions": [r["id"] for r in groups["regions"]],
                        "service_groups": [s["name"] for s in groups["service_groups"]]}

    write_json(out / "audit/build-report.json", report)
    print(f"Build successful: {len(ir['rules'])} enabled rules -> {out}")
    print(f"DAT loaded: {report['dat_loaded']}; official checksum verified: {report['official_source_checksum_verified']}; deployable binaries: {report['binary_compilation']}")

if __name__ == "__main__":
    try: main()
    except (BuildError, SourceSyncError, CommunitySourceError) as exc: raise SystemExit(str(exc))
