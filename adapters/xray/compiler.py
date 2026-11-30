def _xray_domain(domain: str) -> str:
    """Map a rule domain to Xray's ``domain:`` selector.

    ``domain:example.com`` in Xray matches the domain and its subdomains,
    which is the same semantics as Mihomo ``DOMAIN-SUFFIX`` and sing-box
    ``domain_suffix`` used for the same rule elsewhere. The old code did
    this with a conditional expression whose ``lstrip("*.")`` stripped
    every leading ``*``/``.`` character, not just the ``*.`` prefix.
    """
    return "domain:" + domain[2:] if domain.startswith("*.") else "domain:" + domain


def compile_xray(ir, config):
    outbounds = config["outbounds"]
    rules = []
    for item in ir["rules"]:
        domains = ["geosite:" + x for x in item["domain_sets"]] + [_xray_domain(x) for x in item["domains"]]
        ips = ["geoip:" + x for x in item["ip_sets"]] + item["ips"]
        if not domains and not ips: continue
        row = {"type": "field", "outboundTag": outbounds[item["action"]]}
        if domains: row["domain"] = domains
        if ips: row["ip"] = ips
        rules.append(row)
    # Xray uses first-match semantics; explicit final catch-all enforces configured fallback.
    rules.append({"type": "field", "network": "tcp,udp", "outboundTag": outbounds[ir["defaults"]["fallback"]]})
    return {"domainStrategy": "IPIfNonMatch", "rules": rules}
