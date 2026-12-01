from __future__ import annotations
from collections import defaultdict


def audit_exact_overlaps(rules: list[dict], expanded: dict) -> dict:
    """Report exact selectors shared by multiple rules, including policy clashes.

    This is intentionally conservative: it does not claim to detect every
    semantic overlap between suffix, keyword, regex, or nested CIDR selectors.
    Rule priority determines the first-match winner in generated outputs.
    """
    domains, networks = defaultdict(list), defaultdict(list)
    for rule in rules:
        rid, action, priority = rule["id"], rule["action"], rule.get("priority", 500)
        selectors = expanded.get(rid, {})
        for key in ("domain", "domain_suffix", "domain_keyword", "domain_regex"):
            for value in selectors.get(key, []):
                domains[value].append({"rule": rid, "action": action, "priority": priority, "type": key})
        for value in selectors.get("ip_cidr", []):
            networks[value].append({"rule": rid, "action": action, "priority": priority})

    def summarize(index):
        duplicate_items = [(value, owners) for value, owners in index.items() if len(owners) > 1]
        conflicts = []
        for value, owners in duplicate_items:
            actions = {owner["action"] for owner in owners}
            if len(actions) < 2:
                continue
            ordered = sorted(owners, key=lambda owner: (owner["priority"], owner["rule"]))
            conflicts.append({"selector": value, "owners": ordered, "first_match_winner": ordered[0]["rule"], "winner_action": ordered[0]["action"]})
        conflicts.sort(key=lambda item: (item["selector"], item["first_match_winner"]))
        return {
            "duplicate_selector_count": len(duplicate_items),
            "cross_action_conflict_count": len(conflicts),
            "priority_resolved_count": len(conflicts),
            "samples": conflicts[:50],
        }
    return {"scope": "exact selectors only; semantic suffix/regex/nested-CIDR overlap is not exhaustively enumerated",
            "domains": summarize(domains), "ip_cidr": summarize(networks)}
