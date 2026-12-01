from __future__ import annotations
import ipaddress
from collections import Counter, defaultdict


def build_coverage_report(rules: list[dict], expanded: dict, geosite: dict, geoip: dict) -> dict:
    """Describe coverage of selected rule selectors against the loaded DAT snapshot.

    Counts describe source entries selected by this project; they are not a measure
    of all Internet domains/IPs or of real-world blocking effectiveness.
    """
    category_counts = Counter()
    action_counts = Counter()
    per_rule = []
    used_geosite, used_geoip = set(), set()
    total_domain_entries = total_ip_entries = 0
    for rule in rules:
        category_counts[rule.get("category", "uncategorized")] += 1
        action_counts[rule["action"]] += 1
        used_geosite.update(rule.get("domain_sets", []))
        used_geoip.update(rule.get("ip_sets", []))
        selectors = expanded.get(rule["id"], {})
        domain_count = sum(len(selectors.get(k, [])) for k in ("domain", "domain_suffix", "domain_keyword", "domain_regex"))
        ip_count = len(selectors.get("ip_cidr", []))
        total_domain_entries += domain_count
        total_ip_entries += ip_count
        per_rule.append({
            "id": rule["id"], "category": rule.get("category", "uncategorized"),
            "action": rule["action"], "priority": rule.get("priority", 500),
            "geosite_tags": rule.get("domain_sets", []), "geoip_tags": rule.get("ip_sets", []),
            "domain_selector_count": domain_count, "ip_cidr_count": ip_count,
            "empty": domain_count + ip_count == 0,
        })
    all_geosite_entries = sum(len(v) for v in geosite.values())
    all_geoip_entries = sum(len(v) for v in geoip.values())
    selected_geosite_entries = sum(len(geosite.get(tag, [])) for tag in used_geosite)
    selected_geoip_entries = sum(len(geoip.get(tag, [])) for tag in used_geoip)
    return {
        "scope_note": "Coverage is measured against the loaded DAT snapshot and configured selectors; it is not Internet-wide coverage or an effectiveness score.",
        "source_snapshot": {"geosite_tag_count": len(geosite), "geoip_tag_count": len(geoip),
                            "geosite_entry_count": all_geosite_entries, "geoip_cidr_count": all_geoip_entries},
        "selected": {"geosite_tag_count": len(used_geosite), "geoip_tag_count": len(used_geoip),
                     "geosite_entry_count": selected_geosite_entries, "geoip_cidr_count": selected_geoip_entries,
                     "geosite_tag_coverage_pct": round(100 * len(used_geosite) / max(1, len(geosite)), 3),
                     "geoip_tag_coverage_pct": round(100 * len(used_geoip) / max(1, len(geoip)), 3),
                     "expanded_domain_selector_count_with_duplicates": total_domain_entries,
                     "expanded_ip_cidr_count_with_duplicates": total_ip_entries},
        "rules_by_category": dict(sorted(category_counts.items())),
        "rules_by_action": dict(sorted(action_counts.items())),
        "empty_rules": [r["id"] for r in per_rule if r["empty"]],
        "rules": per_rule,
    }


def audit_semantic_overlaps(rules: list[dict], expanded: dict, sample_limit: int = 100) -> dict:
    """Conservative suffix/full-domain and CIDR overlap analysis in near-linear time."""
    from collections import defaultdict
    full_owners, suffix_owners = defaultdict(list), defaultdict(list)
    ip_owners = defaultdict(list)
    for rule in rules:
        meta = {"rule": rule["id"], "action": rule["action"], "priority": rule.get("priority", 500)}
        sel = expanded.get(rule["id"], {})
        for value in sel.get("domain", []): full_owners[value.lower().rstrip(".")].append(meta)
        for value in sel.get("domain_suffix", []): suffix_owners[value.lower().lstrip(".").rstrip(".")].append(meta)
        for value in sel.get("ip_cidr", []):
            try:
                network = ipaddress.ip_network(value, strict=False)
                ip_owners[(network.version, int(network.network_address), network.prefixlen)].append(meta)
            except ValueError:
                continue

    domain_conflicts, seen_domain = [], set()
    def add_domain_conflicts(left, right, owners_a, owners_b):
        for a in owners_a:
            for b in owners_b:
                if a["rule"] == b["rule"] or a["action"] == b["action"]: continue
                key = (min(a["rule"], b["rule"]), max(a["rule"], b["rule"]), left, right)
                if key in seen_domain: continue
                seen_domain.add(key)
                ordered = sorted([a, b], key=lambda x: (x["priority"], x["rule"]))
                domain_conflicts.append({"left": left, "right": right, "winner": ordered[0]["rule"], "winner_action": ordered[0]["action"], "owners": ordered})

    # Same-value conflicts and full-domain versus suffix ancestors.
    for value in set(full_owners) & set(suffix_owners):
        add_domain_conflicts(value, value, full_owners[value], suffix_owners[value])
    for value, owners in full_owners.items():
        labels = value.split(".")
        for i in range(1, len(labels)):
            suffix = ".".join(labels[i:])
            if suffix in suffix_owners:
                add_domain_conflicts(value, suffix, owners, suffix_owners[suffix])
    # Nested suffix selectors also overlap (example.com includes a.example.com).
    for suffix, owners in suffix_owners.items():
        labels = suffix.split(".")
        for i in range(1, len(labels)):
            parent = ".".join(labels[i:])
            if parent in suffix_owners:
                add_domain_conflicts(suffix, parent, owners, suffix_owners[parent])

    # CIDR overlap is containment. Probe at most 128 ancestor prefixes per network.
    ip_conflicts, seen_ip = [], set()
    for (version, address, prefix), owners in ip_owners.items():
        addr = ipaddress.IPv4Address(address) if version == 4 else ipaddress.IPv6Address(address)
        for parent_prefix in range(prefix):
            parent = ipaddress.ip_network(f"{addr}/{parent_prefix}", strict=False)
            parent_key = (version, int(parent.network_address), parent_prefix)
            for parent_owner in ip_owners.get(parent_key, []):
                for owner in owners:
                    if owner["rule"] == parent_owner["rule"] or owner["action"] == parent_owner["action"]: continue
                    key = (min(owner["rule"], parent_owner["rule"]), max(owner["rule"], parent_owner["rule"]), str(parent), str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False)))
                    if key in seen_ip: continue
                    seen_ip.add(key)
                    ordered = sorted([owner, parent_owner], key=lambda x: (x["priority"], x["rule"]))
                    ip_conflicts.append({"left": str(parent), "right": str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False)), "winner": ordered[0]["rule"], "winner_action": ordered[0]["action"], "owners": ordered})

    domain_conflicts.sort(key=lambda x: (x["left"], x["right"], x["winner"]))
    ip_conflicts.sort(key=lambda x: (x["left"], x["right"], x["winner"]))
    # Most conflicts are not bugs: a specific rule (e.g. cn-domain,
    # priority 30) intentionally shadows the broad fallback
    # (foreign-domain, priority 900) under first-match routing. Mark
    # those as expected so the headline counts stop looking like 797
    # separate defects, and summarise by rule pair so the real
    # unexpected pairs stand out.
    fallback_ids = {r["id"] for r in rules if r.get("priority", 500) >= 900}
    for conflict in domain_conflicts + ip_conflicts:
        owners = {o["rule"] for o in conflict["owners"]}
        conflict["expected_first_match"] = bool(owners & fallback_ids)
    def _pair_summary(conflicts):
        counts = Counter()
        for c in conflicts:
            pair = tuple(sorted({o["rule"] for o in c["owners"]}))
            counts[pair] += 1
        return [{"rules": list(pair), "count": n,
                 "expected_first_match": bool(set(pair) & fallback_ids)}
                for pair, n in counts.most_common()]
    return {
        "scope_note": "Detects full-domain/suffix ancestry and nested CIDR overlaps. Keyword and regex semantics are not exhaustively evaluated. Conflicts involving the broad fallback rule (priority >= 900) are expected first-match shadowing, not defects; check the by-pair summary for unexpected pairs.",
        "domain_conflict_count": len(domain_conflicts), "ip_cidr_conflict_count": len(ip_conflicts),
        "domain_conflicts": domain_conflicts[:sample_limit], "ip_cidr_conflicts": ip_conflicts[:sample_limit],
        "samples_truncated": len(domain_conflicts) > sample_limit or len(ip_conflicts) > sample_limit,
        "domain_conflicts_by_pair": _pair_summary(domain_conflicts),
        "ip_cidr_conflicts_by_pair": _pair_summary(ip_conflicts),
    }
