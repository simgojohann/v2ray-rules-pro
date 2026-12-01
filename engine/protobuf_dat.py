"""Minimal, dependency-free reader for V2Ray geosite.dat and geoip.dat.

The on-disk files are protobuf wire-format messages. This module reads only
fields required by the rule compiler and safely skips unknown fields.
"""
from __future__ import annotations
import ipaddress
from pathlib import Path

class DatFormatError(ValueError):
    pass


def _varint(data: bytes, pos: int):
    value = shift = 0
    while pos < len(data) and shift <= 63:
        byte = data[pos]; pos += 1
        value |= (byte & 0x7f) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
    raise DatFormatError("Invalid/truncated protobuf varint")


def _fields(data: bytes):
    pos = 0
    while pos < len(data):
        key, pos = _varint(data, pos)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise DatFormatError("Invalid protobuf field number 0")
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire == 1:
            if pos + 8 > len(data): raise DatFormatError("Truncated fixed64")
            value, pos = data[pos:pos+8], pos + 8
        elif wire == 2:
            size, pos = _varint(data, pos)
            if size < 0 or pos + size > len(data): raise DatFormatError("Truncated length-delimited field")
            value, pos = data[pos:pos+size], pos + size
        elif wire == 5:
            if pos + 4 > len(data): raise DatFormatError("Truncated fixed32")
            value, pos = data[pos:pos+4], pos + 4
        else:
            raise DatFormatError(f"Unsupported protobuf wire type {wire}")
        yield number, wire, value


def _text(value: bytes) -> str:
    try: return value.decode("utf-8")
    except UnicodeDecodeError as exc: raise DatFormatError("Invalid UTF-8 in DAT entry") from exc


def read_geosite(path: Path) -> dict[str, list[dict]]:
    data = path.read_bytes()
    if not data: raise DatFormatError(f"Empty geosite DAT: {path}")
    result = {}
    for number, wire, entry_blob in _fields(data):
        if number != 1 or wire != 2: continue
        code, entries = None, []
        for f, w, value in _fields(entry_blob):
            if f == 1 and w == 2: code = _text(value).lower()
            elif f == 2 and w == 2:
                kind, content = None, None
                for df, dw, dv in _fields(value):
                    if df == 1 and dw == 0: kind = int(dv)
                    elif df == 2 and dw == 2: content = _text(dv)
                if kind is not None and content:
                    entries.append({"type": kind, "value": content})
        if code:
            result[code] = entries
    if not result: raise DatFormatError(f"No geosite entries found in {path}; unsupported DAT format")
    return result


def read_geoip(path: Path) -> dict[str, list[str]]:
    data = path.read_bytes()
    if not data: raise DatFormatError(f"Empty geoip DAT: {path}")
    result = {}
    for number, wire, entry_blob in _fields(data):
        if number != 1 or wire != 2: continue
        code, networks = None, []
        for f, w, value in _fields(entry_blob):
            if f == 1 and w == 2: code = _text(value).lower()
            elif f == 2 and w == 2:
                raw_ip, prefix = None, None
                for cf, cw, cv in _fields(value):
                    if cf == 1 and cw == 2: raw_ip = cv
                    elif cf == 2 and cw == 0: prefix = int(cv)
                if raw_ip is not None and prefix is not None:
                    try:
                        addr = ipaddress.ip_address(raw_ip)
                        networks.append(str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False)))
                    except ValueError as exc:
                        raise DatFormatError(f"Invalid GeoIP CIDR in {path}: {exc}") from exc
        if code:
            result[code] = networks
    if not result: raise DatFormatError(f"No geoip entries found in {path}; unsupported DAT format")
    return result


def expand_selectors(rules: list[dict], geosite: dict, geoip: dict) -> dict[str, dict]:
    """Resolve all referenced tags; fail closed if any selector is absent."""
    expanded = {}
    for rule in rules:
        domains = {"domain": set(), "domain_suffix": set(), "domain_keyword": set(), "domain_regex": set()}
        ips = set()
        missing = []
        for tag in rule.get("domain_sets", []):
            entries = geosite.get(tag.lower())
            if entries is None:
                missing.append(f"geosite:{tag}"); continue
            for entry in entries:
                kind, value = entry["type"], entry["value"]
                # V2Ray Domain.Type: Plain=0, Regex=1, Domain=2, Full=3
                field = {0: "domain_keyword", 1: "domain_regex", 2: "domain_suffix", 3: "domain"}.get(kind)
                if field: domains[field].add(value.lower() if field != "domain_regex" else value)
        for tag in rule.get("ip_sets", []):
            networks = geoip.get(tag.lower())
            if networks is None:
                missing.append(f"geoip:{tag}"); continue
            ips.update(networks)
        for domain in rule.get("domains", []): domains["domain_suffix"].add(domain.removeprefix("*.").lower())
        ips.update(rule.get("ips", []))
        if missing:
            raise DatFormatError(f"{rule.get('id')}: missing selectors in synced DAT: {', '.join(missing)}")
        expanded[rule["id"]] = {k: sorted(v) for k, v in domains.items()} | {"ip_cidr": sorted(ips)}
    return expanded
