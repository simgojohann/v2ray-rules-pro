# V2Ray Rules Pro

Unified routing-rule engine for **Xray, Mihomo and sing-box**.

## Policy defaults

- Unmatched traffic: `proxy`.
- Advertising rules: optional and disabled by default.
- Specific application rules are ordered before broad non-China proxy fallback.
- One canonical rule model (`rules/rules.json`) feeds all client adapters.

## Phase 3 capabilities

- Official V2Fly `dlc.dat`, `dlc.dat_plain.yml`, and `geoip.dat` synchronization.
- SHA-256 sidecar verification before atomic promotion of the upstream asset set.
- Dependency-free protobuf reader for V2Ray geosite/geoip DAT files.
- Runtime validation that every referenced geosite/geoip selector exists in the downloaded DAT.
- Expansion of V2Ray domain types (Plain, Regex, Domain, Full) and GeoIP CIDRs.
- Xray native routing JSON plus matching `geosite.dat` and `geoip.dat` assets.
- Mihomo MRS compilation for supported domain/IP rule-provider behavior; keyword/regex selectors are retained as classical YAML providers rather than silently discarded.
- sing-box SRS compilation with source-format version 5 (sing-box 1.14.0+), and generated local rule-set declarations.
- Audit reports for source provenance, DAT tag counts, expansion, exact and semantic overlap, and configured-rule coverage.
- Optional anti-AD domain source (MIT); disabled by default and only fetched on explicit request.
- Full-config integration fixtures for Xray, Mihomo and sing-box policy/outbound consistency.
- Ready-to-use full configs with DNS/Fake-IP/TUN and region auto-select groups (Phase 3.2).
- Explicit-domain AI rule (`ai-extended`) for services V2Fly geosite tags do not cover (Phase 3.2).
- Tag-triggered release workflow with SHA256SUMS, keyless Sigstore/Cosign signature and GitHub build-provenance attestation.

## Requirements

- Python 3.10+ (core uses only the standard library).
- Network access for official data synchronization.
- `mihomo` CLI for MRS output.
- `sing-box` CLI for SRS output.

The official sing-box rule-set source format version 5 corresponds to sing-box 1.14.0. Use a compatible compiler when using the default build setting.

## Build from official upstream data

```bash
python -m unittest discover -s tests -v
python scripts/sync_official.py
python main.py --compile-binaries
```

To explicitly enable and fetch the optional anti-AD module (ads remain off unless `--ads on` is supplied):

```bash
python main.py --sync-official --sync-community --ads on --compile-binaries
```

Or run the complete official-data sequence in one command after installing both client CLIs:

```bash
python main.py --sync-official --compile-binaries
```

Validate the generated configs with the real clients' own checks (Xray, Mihomo and sing-box; a missing binary is skipped, not fatal):

```bash
python scripts/validate_outputs.py --xray-bin /path/to/xray --mihomo-bin /path/to/mihomo --sing-box-bin /path/to/sing-box
```

If using a non-default location for DAT assets:

```bash
python main.py --dat-dir /path/to/v2fly-data --compile-binaries
```

## Generated files

```text
output/
├── ir.json
├── xray/
│   ├── routing.json
│   ├── balancers.json
│   ├── config.json
│   ├── geosite.dat
│   └── geoip.dat
├── mihomo/
│   ├── rules.yaml
│   ├── proxy-groups.yaml
│   ├── config.yaml
│   ├── geosite.dat
│   ├── geoip.dat
│   └── rules/*.mrs and *.yaml
├── sing-box/
│   ├── route.json
│   ├── groups.json
│   ├── config.json
│   └── rules/*.json and *.srs
└── audit/
    ├── build-report.json
    ├── dat-index.json
    ├── overlaps.json
    ├── semantic-overlaps.json
    ├── coverage.json
    ├── mihomo-compile.json
    └── sing-box-compile.json
```

## Ready-to-use full configs (Phase 3.2)

Every build also writes a complete config per client — DNS with
Fake-IP (`198.18.0.1/16`, DoH `doh.pub` + `dns.alidns.com`),
TUN (Mihomo / sing-box) or a local SOCKS + HTTP inbound (Xray),
IPv6 disabled, region auto-select groups from
`config/groups.json`, and routing rules that point at the *service*
groups (the AI rule goes to "🤖 AI 服务", not a bare tag):

- `output/mihomo/config.yaml` — keep it next to the generated
  `rules/` directory; the rule-providers are relative paths.
- `output/sing-box/config.json`
- `output/xray/config.json` — copy `geosite.dat` / `geoip.dat`
  into Xray's asset directory (or set `XRAY_LOCATION_ASSET`).

The action outbounds (`proxy`, `ai`, …) ship as `direct` /
`blackhole` stand-ins: replace them with your own nodes or a
subscription before use.

Region groups, per client:

- **Mihomo** does this natively: `url-test` groups with
  `include-all-proxies` + a name `filter` per region
  (HK/JP/SG/US/TW/KR), an auto-select group, an "other regions"
  group and an all-nodes group. "Other regions" uses
  `exclude-filter`, not a negative-lookahead filter — Go RE2
  cannot compile lookahead.
- **Xray** uses `balancers` (strategy `random`; `leastPing`
  needs an observatory and fails `run -test` without one) with a
  tag-prefix selector (`hk-`, `jp-`, …). Name your outbounds
  `<region>-<name>` (e.g. `hk-01`) and point a routing rule at
  the balancer with `balancerTag` (e.g. `hk-balancer`).
- **sing-box** has no include-all or name filter (`filter` is
  rejected as an unknown field in v1.14.0), so the generated
  region groups list `["proxy"]` as a placeholder member: edit
  those lists to your node tags. The shape is right; the
  membership cannot be derived from a subscription the
  generator never sees.

`scripts/validate_outputs.py` validates the full configs with the
real clients' own checks (Xray `run -test`, Mihomo `-t`,
sing-box `check`).

## Client integration notes

### Xray

`output/xray/routing.json` is a routing fragment. Merge it into the target Xray config and ensure the outbound tags in `config/project.json` exist. The matching `geosite.dat` and `geoip.dat` are copied beside the fragment — copy them into Xray's asset directory (or set `XRAY_LOCATION_ASSET` to that directory). Xray does *not* load them from the config file's directory; without this it falls back to the DAT files shipped next to the Xray binary, which do not contain codes such as `geoip:hk`, and the config check fails with a misleading `failed to check code HK from geoip.dat > EOF`.

### Mihomo

`output/mihomo/rules.yaml` contains `rule-providers` and ordered `rules` sections. Merge both into your Mihomo configuration. The generated local provider paths are relative to Mihomo's configured HomeDir (adjust if your HomeDir differs). MRS is used only for `domain` and `ipcidr` behavior; keyword/regex rules remain classical YAML providers.

### sing-box

`output/sing-box/route.json` contains route rule-set declarations and ordered rules. Its `./rules/*.srs` paths are relative to the route config's working directory; adjust paths if embedding the fragment elsewhere. Ensure matching outbound tags exist in the full sing-box configuration.

## Data provenance

The production sync uses V2Fly's official release assets:

- `https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat`
- `https://github.com/v2fly/domain-list-community/releases/latest/download/dlc.dat_plain.yml`
- `https://github.com/v2fly/geoip/releases/latest/download/geoip.dat`

Each asset is checked against its matching official `.sha256sum` sidecar. Failed downloads/checksums do not replace the last known-good asset files. `sources/legacy-unverified/` contains the original uploaded archive's DAT snapshot for audit/history only; it is not used by the default build.

V2Fly's domain list is a domain classification source, not a routing policy. The action/outbound mapping is maintained separately in `rules/rules.json` and `config/project.json`.

## CI

- Pull requests: unit tests, official data sync, MRS/SRS compilation, and artifact upload.
- Scheduled workflow: daily verified data sync, tests, compilation, and artifact upload.
- Tag workflow: creates a signed release archive and provenance attestation. See `docs/RELEASE.md`.

The workflow installs Mihomo and sing-box command-line compilers. Compiler versions should be pinned in production release workflows when the project's compatibility matrix is finalized.

## Phase status

- Phase 1: unified IR, ordering, basic validation, and three client adapters.
- Phase 2: official DAT sync/checksums, protobuf expansion, MRS/SRS build integration, and compiler smoke tests.
- Phase 3: optional anti-AD integration, license-aware source registry, semantic overlap/coverage reports, full-config fixtures, and signed release automation.
- Phase 3.1 (v0.3.1, 2026-11-30): official sync, live anti-AD sync and real Mihomo v1.19.34 / sing-box v1.14.0 MRS/SRS compilation verified locally. The official 2026-11-30 geoip.dat dropped `geoip:telegram`, so `telegram-ip` now uses Telegram's own published CIDR list (`core.telegram.org/resources/cidr.txt`, 9 IPv4 + 5 IPv6) instead of an upstream tag. See `docs/PHASE3-IMPLEMENTATION.md`.
- Phase 3.2 (v0.3.2, 2026-12-01): region auto-select groups, explicit-domain AI rule (`ai-extended`), and ready-to-use full configs with DNS/Fake-IP/TUN, all validated against the real Xray 26.11.9 / Mihomo v1.19.34 / sing-box 1.14.0 binaries. Ideas borrowed from n0de-sudo/Perfect-Rules (region groups, hand-written AI list, full-config layer); no file was copied. See `docs/PHASE3-IMPLEMENTATION.md`.

## Third-party data and license

See `docs/THIRD_PARTY_NOTICES.md`. Public availability does not itself grant redistribution permission. Community sources without an implemented attribution/license workflow remain reference-only.
