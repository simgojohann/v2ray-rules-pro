"""Region proxy groups (Phase 3.2).

One canonical definition, ``config/groups.json``, generates the
region auto-select groups for all three clients:

- Mihomo: ``url-test`` groups with ``include-all-proxies`` + a
  ``filter`` per region, a ``select`` group per service, an
  auto-select group, an "other regions" group and an all-nodes
  group. This is the part Mihomo does natively and well.
- sing-box: ``selector`` / ``urltest`` outbounds. sing-box has no
  include-all or name filter (``filter`` is rejected as an unknown
  field in v1.14.0), so the generated groups list ``["proxy"]`` as
  a placeholder member: edit the member lists to your node tags.
  The shape is right; the membership cannot be derived from a
  subscription the generator never sees.
- Xray: ``balancers`` with strategy ``random`` and a selector that
  is a tag prefix (``hk-``, ``jp-``, ...). Verified against Xray
  v26.11.9: a prefix selector matches every outbound whose tag
  starts with it. Name your outbounds ``<region>-<name>`` and the
  balancer picks them up. ``leastPing`` is deliberately NOT used:
  it fails ``run -test`` with "not all dependencies are resolved"
  unless an observatory is configured.

All filters are Go RE2 patterns (no lookahead, no backreferences).
In particular the "other regions" group does not use a
negative-lookahead filter — RE2 cannot express one — it uses
``exclude-filter`` with every region pattern instead.
"""
from __future__ import annotations
import json, re
from pathlib import Path

from engine.core import ROOT, BuildError, load_json

_LOOKAHEAD_RE = re.compile(r"\(\?[!:=]")


def load_groups():
    data = load_json(ROOT / "config/groups.json")
    if data.get("schema_version") != 1 or not isinstance(data.get("regions"), list):
        raise BuildError("Unsupported groups schema")
    return data


def validate_groups(groups):
    errors = []
    ids = set()
    for region in groups.get("regions", []):
        rid = region.get("id")
        if not rid or rid in ids:
            errors.append(f"Missing or duplicate region id: {rid}")
        ids.add(rid)
        for field in ("label", "filter", "xray_prefix"):
            if not region.get(field):
                errors.append(f"Region {rid}: missing {field}")
        try:
            re.compile(region.get("filter", ""))
        except re.error as exc:
            errors.append(f"Region {rid}: invalid filter regex: {exc}")
        if _LOOKAHEAD_RE.search(region.get("filter", "")):
            errors.append(f"Region {rid}: filter uses lookahead, unsupported by Go RE2")
    if _LOOKAHEAD_RE.search(groups.get("exclude_filter", "")):
        errors.append("exclude_filter uses lookahead, unsupported by Go RE2")
    for service in groups.get("service_groups", []):
        if not service.get("name") or not service.get("action"):
            errors.append(f"Service group missing name/action: {service}")
    return errors


def region_group_name(region):
    return f"{region['emoji']} {region['label']}节点"


def region_filter_alternation(groups):
    """All region filters joined as one alternation, without the (?i) prefix."""
    parts = []
    for region in groups["regions"]:
        parts.append(region["filter"].removeprefix("(?i)"))
    return "(?i)" + "|".join(parts)


def other_regions_exclude_filter(groups):
    """RE2-safe 'other regions' matcher: everything except the named regions
    and the subscription-info nodes. Used as Mihomo ``exclude-filter``."""
    return region_filter_alternation(groups) + "|" + groups["exclude_filter"].removeprefix("(?i)")


def service_group_name(groups, action):
    for service in groups.get("service_groups", []):
        if service["action"] == action:
            return service["name"]
    return None


def mihomo_group_name(member, groups):
    if member == "auto":
        return "♻️ 自动选择"
    if member == "other":
        return "🌍 其他地区"
    if member == "all":
        return "🌐 全部节点"
    for region in groups["regions"]:
        if region["id"] == member:
            return region_group_name(region)
    raise BuildError(f"Unknown group member: {member}")


def build_mihomo_proxy_groups(groups):
    """Render the full Mihomo ``proxy-groups:`` section (YAML text)."""
    url_test = groups["url_test"]
    lines = ["proxy-groups:"]
    # Service select groups first: these are what the routing rules point at.
    for service in groups["service_groups"]:
        lines.append(f"  - name: \"{service['name']}\"")
        lines.append("    type: select")
        lines.append("    proxies:")
        for member in service["members"]:
            lines.append(f"      - \"{mihomo_group_name(member, groups)}\"")
        if service.get("direct"):
            lines.append("      - DIRECT")
    # System groups.
    lines.append("  - name: \"🌐 全部节点\"")
    lines.append("    type: select")
    lines.append("    include-all-proxies: true")
    lines.append("    exclude-type: \"Direct\"")
    lines.append("  - name: \"♻️ 自动选择\"")
    lines.append("    type: url-test")
    lines.append("    include-all-proxies: true")
    lines.append("    exclude-type: \"Direct\"")
    lines.append(f"    exclude-filter: \"{groups['exclude_filter']}\"")
    lines.append(f"    url: \"{url_test['url']}\"")
    lines.append(f"    interval: {url_test['interval']}")
    lines.append(f"    tolerance: {url_test['tolerance']}")
    lines.append(f"    lazy: {str(url_test['lazy']).lower()}")
    for region in groups["regions"]:
        lines.append(f"  - name: \"{region_group_name(region)}\"")
        lines.append("    type: url-test")
        lines.append("    include-all-proxies: true")
        lines.append(f"    filter: '{region['filter']}'")
        lines.append(f"    exclude-filter: '{groups['exclude_filter']}'")
        lines.append("    exclude-type: \"Direct\"")
        lines.append(f"    url: \"{url_test['url']}\"")
        lines.append(f"    interval: {url_test['interval']}")
        lines.append(f"    tolerance: {url_test['tolerance']}")
        lines.append(f"    lazy: {str(url_test['lazy']).lower()}")
    lines.append("  - name: \"🌍 其他地区\"")
    lines.append("    type: select")
    lines.append("    include-all-proxies: true")
    lines.append(f"    exclude-filter: '{other_regions_exclude_filter(groups)}'")
    lines.append("    exclude-type: \"Direct\"")
    lines.append("  - name: \"🛑 广告拦截\"")
    lines.append("    type: select")
    lines.append("    proxies:")
    lines.append("      - REJECT")
    lines.append("      - DIRECT")
    return "\n".join(lines) + "\n"


def build_singbox_groups(groups):
    """Region selector/urltest outbounds for sing-box (JSON fragment).

    Members are ``["proxy"]`` placeholders: sing-box cannot filter
    outbounds by node name, so membership must be edited to the
    user's node tags. The fragment is a valid outbound list on its
    own and is merged verbatim into the full config.
    """
    url_test = groups["url_test"]
    outbounds = []
    outbounds.append({"type": "selector", "tag": "🌐 全部节点", "outbounds": ["proxy"]})
    outbounds.append({"type": "urltest", "tag": "♻️ 自动选择", "outbounds": ["proxy"],
                      "url": url_test["url"], "interval": f"{url_test['interval']}s",
                      "tolerance": url_test["tolerance"]})
    for region in groups["regions"]:
        outbounds.append({"type": "urltest", "tag": region_group_name(region),
                          "outbounds": ["proxy"], "url": url_test["url"],
                          "interval": f"{url_test['interval']}s",
                          "tolerance": url_test["tolerance"]})
    outbounds.append({"type": "selector", "tag": "🌍 其他地区", "outbounds": ["proxy"]})
    # Service selectors mirror the Mihomo service groups.
    for service in groups["service_groups"]:
        members = [mihomo_group_name(m, groups) for m in service["members"]]
        if service.get("direct"):
            members.append("direct")
        outbounds.append({"type": "selector", "tag": service["name"], "outbounds": members})
    outbounds.append({"type": "selector", "tag": "🛑 广告拦截", "outbounds": ["block", "direct"]})
    return outbounds


def build_xray_balancers(groups):
    """Region balancers for Xray (JSON fragment).

    Each balancer selects outbounds by tag prefix, e.g. ``hk-``
    matches ``hk-01``, ``hk-tokyo``. Strategy is ``random``:
    ``leastPing`` requires an observatory and fails ``run -test``
    without one (verified against Xray v26.11.9).
    """
    return [{"tag": f"{region['id']}-balancer", "selector": [region["xray_prefix"]],
             "strategy": {"type": "random"}}
            for region in groups["regions"]]
