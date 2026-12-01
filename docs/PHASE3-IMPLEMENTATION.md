# Phase 3 implementation notes

## Implemented

- Added an optional `ads-anti-ad` rule. It is included only when `defaults.ads_enabled=true`; the project default remains `false`.
- Added an anti-AD sync path that resolves the latest commit for `anti-ad-domains.txt` through the GitHub API, downloads the file from that immutable commit, parses plain-domain/hosts entries, applies a minimum-size sanity check, and records revision, URL, byte count and SHA-256 in a manifest. The locally recorded SHA-256 is an integrity check for the downloaded snapshot, not an upstream signature.
- Added license/source register entries. BlackMatrix7, ACL4SSR and DustinWin are reference-only in this phase; their rule files are not downloaded or redistributed.
- Added DAT-relative selector coverage reporting and semantic conflict checks for full-domain/suffix ancestry and nested IPv4/IPv6 CIDRs. Keyword/regex overlap is explicitly outside the semantic analyzer's guarantee.
- Added full-config fixtures for Xray, Mihomo and sing-box to verify that generated routing actions reference declared outbound/policy tags and preserve proxy fallback.
- Added tag-based release automation with checksums, keyless Cosign signature and GitHub build-provenance attestation.

## Validation performed in the development environment

- `python -m unittest discover -s tests -v`: 22 tests passed (the doc
  originally said 21; the count was stale — the suite itself had 22).
- `python -m compileall -q .`: passed.
- Built against the uploaded `sources/legacy-unverified/` DAT snapshot: selector expansion and Phase 3 audits completed successfully.
- Legacy snapshot result: 14 rules declared, 13 active (advertising off), 16 geosite tags selected, 6 GeoIP tags selected, 797 semantic domain conflicts and 204 semantic CIDR conflicts. Conflict counts are snapshot-specific and do not imply all are harmful; first-match priority is reported.

## Not claimed as complete

- The uploaded DAT snapshot is explicitly unverified; this build did not prove official V2Fly checksum provenance.
- No live anti-AD download was run in this environment. The fetch/parser path is implemented, but a networked CI run must validate the current upstream payload.
- Real Mihomo MRS and sing-box SRS binaries were not invoked here. The previous phase's mocked CLI tests remain unit tests, not native binary validation.
- The tag-based signed-release workflow has been authored but not executed against a GitHub repository. The owner must push a version tag and allow the workflow's OIDC/attestation permissions.
- No files have been pushed to the user's GitHub repository.

## Phase 3.1 (v0.3.1) — 2026-11-30, verified against live upstream

The items above marked "not claimed" were closed by actually running
them, and that run exposed a real breakage:

- **Official sync now verified live.** `python scripts/sync_official.py`
  downloaded V2Fly `dlc.dat` (2,412,786 B, sha256 `f271ad5f…`),
  `dlc.dat_plain.yml` (3,770,698 B, `dd9ddaa1…`) and `geoip.dat`
  (23,876,117 B, `eedb24b3…`) with SHA-256 sidecar checks, release
  20261130115121. `main.py --compile-binaries` against it reports
  `official_source_checksum_verified: true`.
- **`scripts/sync_official.py` was broken in CI.** Running it as
  `python scripts/sync_official.py` failed with
  `ModuleNotFoundError: No module named 'engine'` — Python puts
  `scripts/` on `sys.path`, not the project root. Fixed by inserting
  the project root in the script; covered by a regression test that
  runs the script with `--help` and no `PYTHONPATH`.
- **Official geoip.dat no longer ships `geoip:telegram` — the build
  failed closed on it.** The official 2026-11-30 geoip.dat has 253
  tags (country codes + `private` only); the legacy snapshot had 260,
  including 9 removed company tags (`cloudflare`, `cloudfront`,
  `facebook`, `fastly`, `google`, `netflix`, `telegram`, `tor`,
  `twitter`). `telegram-ip` now uses 14 explicit CIDRs from
  Telegram's own published list
  (`core.telegram.org/resources/cidr.txt`, fetched 2026-11-30;
  9 IPv4 + 5 IPv6). The legacy snapshot's `95.161.64.0/20` is not in
  that list and was dropped deliberately. `validate()` now rejects
  any rule referencing a removed upstream geoip tag, so this class
  of upstream removal fails at validation instead of at DAT load.
- **Live anti-AD sync verified.** `--sync-community` fetched
  revision `a54c943e…`, 108,128 unique domains, sha256 `bb69d2b5…`.
- **Real MRS/SRS compilation verified** with Mihomo v1.19.34 and
  sing-box v1.14.0 binaries (see build report in `output/`); the
  mocked-CLI unit tests are no longer the only evidence. Mihomo is
  now pinned to v1.19.34 in all three workflows instead of `@latest`.
- **Critical MRS format bug found by the real binaries — all Mihomo
  rules were broken before this fix.** `compile_mrs` wrote
  `DOMAIN,example.com` / `DOMAIN-SUFFIX,example.com` and
  `IP-CIDR,192.0.2.0/24` into the rule-set source YAML. That is the
  syntax of Mihomo's `rules:` section, not of `convert-ruleset`
  source files. Real Mihomo v1.19.34 compiled `DOMAIN,example.com`
  silently into the literal domain `domain,example.com` (visible
  reversed in the .mrs bytes), and rejected every `IP-CIDR,...`
  entry with `invalid Ipcidr` warnings followed by `panic: empty
  rule`, aborting the build on the first IP rule
  (`vrp-private-ip-cn-ip`). The correct source format is plain
  domains, `+.example.com` for suffixes, and plain CIDRs for
  `ipcidr`. Fixed in `adapters/mihomo/compiler.py`; `_run_mrs` now
  also fails closed if Mihomo prints an `invalid` warning (it can
  otherwise exit 0 with entries silently dropped). The stub-CLI
  unit test used to pass either format because the fake CLI ignored
  its input — it now captures the source file and asserts the
  format. After the fix the official build produces 13 Mihomo MRS
  + 6 classical YAML and 13 sing-box SRS, `deployment_ready: true`.
- **All three generated configs pass the real clients' own checks**
  (Xray 26.11.9 `run -test`, Mihomo v1.19.34 `-t`, sing-box 1.14.0
  `check`), via the new `scripts/validate_outputs.py`. One gotcha
  documented there: Xray loads geosite.dat/geoip.dat from its
  *asset* directory, not from the config directory, so validation
  sets `XRAY_LOCATION_ASSET` to the generated `output/xray/`.
  Without it Xray falls back to the DAT files shipped next to the
  binary and rejects `geoip:hk` etc. — a misleading failure that
  looks like bad generated data.
- **Official vs legacy DAT differ sharply — this is data, not a
  bug.** Official `cn` has 6,770 domain entries vs 110,258 in the
  legacy snapshot (the legacy geosite.dat, 11.5 MB with tags such
  as `gfw`/`china-list`, was not V2Fly `dlc.dat` at all; official
  `dlc.dat` is 2.4 MB). A Chinese site absent from the official
  `cn` list falls through to the IP rules: `geoip:cn` (15,207
  CIDRs, priority 20) still routes its CN-hosted IPs direct under
  Xray's `IPIfNonMatch`. Official counts: 1,558 geosite / 253
  geoip tags, 32,912 expanded domain entries, 134,591 CIDRs;
  exact cross-action conflicts 746 domain / 1 IP, semantic
  680 domain / 2 IP. The by-pair summary shows 651 of the 680
  domain conflicts are the broad fallback (`foreign-domain`, 900)
  being shadowed by a specific rule — expected first-match. The
  remaining pairs are `cn-domain` vs media/game (a `.cn` media
  domain goes direct, priority 30 beats 130) and `telegram-ip`
  vs `regional-ip` (Telegram's 149.154.160.0/20 contains a
  149.154.168.0/22 that geoip assigns regionally; Telegram wins,
  priority 141 beats 160) — both intended.
- **Ads-on build verified too.** `--ads on --compile-binaries`
  with the live anti-AD list (108,128 domains) builds 14 rules,
  `deployment_ready: true`; semantic domain conflicts rise to
  12,629, as expected — the ads rule (priority 25) intentionally
  shadows every other rule for ad domains.
- **Other fixes:** `manifest_is_valid` now requires all three
  assets (the yml was previously optional); `deployment_ready` now
  also requires verified official data, not just successful MRS/SRS
  compilation; the sing-box rule-set version now comes from
  `config/project.json` unless overridden on the CLI; promoted
  assets are chmod 0644 (mkstemp left them 0600); empty rules are
  reported as dropped instead of vanishing silently from MRS/SRS;
  semantic-overlap reports now summarise by rule pair and mark
  fallback shadowing (priority >= 900) as expected first-match;
  domain validation rejects `a..b` / leading-hyphen labels and
  warns on duplicate priorities; the Xray `domain:` mapping was
  rewritten for clarity; legacy per-module files are documented in
  `rules/LEGACY-NOTE.md` as archived, not read by the build.
  Final suite: `python -m unittest discover -s tests -v` — **32
  tests passed** (22 before, +9 Phase 3.1 regressions, +1 for the
  new `scripts/validate_outputs.py`); `python -m compileall -q .`
  passed.
- **Still not executed:** the tag-based signed-release workflow
  (needs a pushed `v0.3.1` tag and repo OIDC permissions) and any
  push to the user's GitHub repository.

## Phase 3.2 (v0.3.2) — 2026-12-01, Perfect-Rules ideas, verified against real binaries

Comparison with n0de-sudo/Perfect-Rules (3,234 stars, 2026-09-07 –
2026-10-08) showed the two projects are different kinds of thing:
Perfect-Rules is a ready-to-use config bundle (Clash/Mihomo,
Shadowrocket, V2rayN, Clash Mi, FlClash) while this project is a
rule generator. Three of its ideas were worth borrowing — as
ideas, not files; no Perfect-Rules file was copied:

- **Region auto-select groups** (`config/groups.json`,
  `engine/groups.py`). Six regions (HK/JP/SG/US/TW/KR) matched by
  node name. Mihomo gets `url-test` groups with
  `include-all-proxies` + `filter`, an auto-select group, an
  "other regions" group and an all-nodes group; Xray gets
  `balancers` with tag-prefix selectors (`hk-`, …) and strategy
  `random`; sing-box gets `selector`/`urltest` groups whose
  members are `["proxy"]` placeholders, because sing-box 1.14.0
  has no include-all or name filter (`filter` is rejected as an
  unknown field — verified against the real binary). Two genuine
  improvements over the source idea: the "other regions" group
  uses `exclude-filter` instead of a negative-lookahead filter
  (Go RE2 cannot compile lookahead), and Xray uses `random`
  instead of `leastPing` (`leastPing` fails `run -test` with "not
  all dependencies are resolved" unless an observatory is
  configured; prefix selectors were verified to match).
- **AI-extended rule** (`ai-extended`, priority 103, action
  `ai`). Twelve explicit domains for services V2Fly geosite tags
  do not cover: Grok (`grok.com`, `x.ai`), Perplexity
  (`perplexity.ai`, `pplx.ai`), OpenRouter (`openrouter.ai`),
  Microsoft Copilot (`copilot.microsoft.com`,
  `sydney.bing.com`, `githubcopilot.com`), Apple Intelligence
  (`smoot.apple.com`, `apple-relay.apple.com`,
  `guzzoni.apple.com`, `gspe1-ssl.ls.apple.com`). Verified
  2026-12-01: HTTPS responses for the first eight (200/301/400/
  403 — all serving), Apple hosts confirmed in published Apple
  Intelligence domain lists. Domestic AI services (DeepSeek,
  Kimi, Doubao) are deliberately excluded — reachable direct
  from China, no proxy needed. Overlap audit: the rule's 12
  domains overlap only the `foreign-domain` fallback (8
  entries, expected first-match).
- **Full-config layer** (`engine/fullconfig.py`). Every build now
  also writes `output/mihomo/config.yaml`,
  `output/sing-box/config.json` and `output/xray/config.json`:
  DNS with Fake-IP (`198.18.0.1/16`, DoH `doh.pub` +
  `dns.alidns.com`), TUN (Mihomo/sing-box) or local SOCKS+HTTP
  (Xray), IPv6 off, region groups, and rules pointing at service
  groups. Action outbounds ship as `direct`/`blackhole`
  stand-ins; the user replaces them with real nodes.
  `scripts/validate_outputs.py` now validates the full configs
  directly (falling back to fixture-merged fragments when a
  full config is absent).

Three sing-box 1.14.0 DNS traps were found only by running the
real `check` (the first drafts looked right): the legacy string
`address` form and top-level `fakeip` block are removed — Fake-IP
is now a typed server; `address_resolver` is rejected, the field
is `domain_resolver`; the `outbound` DNS rule item is deprecated
(`final: doh` already covers it); and `route.default_domain_resolver`
must be set explicitly.

Validation (2026-12-01): **43 tests passed** (32 + 11 new);
official-data build: 14 rules enabled, `deployment_ready: true`,
14 MRS + 6 classical + 14 SRS; ads-on build: 15 rules, also
validated; legacy-DAT build still generates full configs with
legacy geodata rules (`deployment_ready: false`, as intended).
All three full configs pass the real clients' own checks: Xray
26.11.9 `run -test`, Mihomo v1.19.34 `-t`, sing-box 1.14.0
`check`.
- **Still not executed:** the tag-based signed-release workflow
  (needs a pushed `v0.3.2` tag and repo OIDC permissions) and any
  push to the user's GitHub repository.
