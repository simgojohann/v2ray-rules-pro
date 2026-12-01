# Third-party source and license register

This project keeps routing policy separate from third-party domain/IP datasets. No community rule payload is vendored into the repository by default.

| Source | Declared license / terms | Phase 3 treatment |
|---|---|---|
| V2Fly domain-list-community / geoip | Review upstream license files at each pinned revision | Official baseline; upstream DAT sync is separately verified by SHA-256 sidecars |
| privacy-protection-tools/anti-AD | MIT | Optional domain-list fetch; disabled by default; provenance and SHA-256 recorded in generated manifest |
| blackmatrix7/ios_rule_script | Repository displays GPL-2.0, but README includes restrictive redistribution terms; repository archived 2026-11-28 | Reference-only; no rule payload is fetched or redistributed |
| ACL4SSR/ACL4SSR | CC-BY-SA-4.0 | Reference-only; no rule payload is fetched or redistributed pending attribution/share-alike workflow |
| DustinWin/ruleset_geodata | GPL-3.0 | Architecture/reference-only; no code or rule payload is copied |
| n0de-sudo/Perfect-Rules | No LICENSE file in the repository (checked 2026-12-01) | Ideas only (Phase 3.2): region auto-select groups, hand-written AI service list, full-config layer. No file, code or rule payload was copied; the AI domains added are public service hostnames, each verified independently (see `rules/rules.json`, `ai-extended` source note) |

A source being publicly accessible does not by itself grant permission to redistribute its contents. Before enabling a new source for generated releases, review the license at the exact upstream revision and preserve required notices and share-alike obligations.
