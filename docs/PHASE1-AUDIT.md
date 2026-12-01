# Phase 1 migration notes

## Confirmed from the uploaded archive

- `main.py` was a PyCharm sample and did not build routing rules.
- `scripts/merge.py` concatenated module `rules` arrays in a fixed order without semantic validation.
- The legacy merge order placed the broad `geosite:geolocation-!cn` rule before game/media/AI/Telegram overrides, so first-match routing could prevent those overrides from taking effect.
- The legacy AI module referenced `geosite:google-llm`; this migration changes it to `geosite:google-gemini` based on the supplied bundle's earlier tag review.
- The legacy CDN module referenced `geosite:cdn-cn`; this migration changes it to `geosite:category-cdn-cn` based on the supplied bundle's earlier tag review.
- Legacy game IP selectors (`geoip:steam`, `geoip:epicgames`, `geoip:battlenet`, `geoip:riot`) were removed from the game rule because these are not valid assumed GeoIP categories in the supplied bundle review. Domain selectors remain, with `battlenet` represented by `blizzard`.

## Phase 1 implementation

- Added canonical rule model in `rules/rules.json`.
- Added static selector allow-list in `config/project.json`.
- Added source registry metadata in `config/sources.json`; no network fetch is performed yet.
- Added validation for IDs, actions, domain syntax, CIDRs, selector tags and conflicting actions.
- Added deterministic priority ordering.
- Added Xray routing JSON adapter, Mihomo rules YAML adapter, and sing-box route fragment adapter.
- Added explicit proxy fallback to Xray and Mihomo output; sing-box route fragment uses `route.final`.
- Added five unit tests and GitHub Actions CI.

## Important limitations

- The selector allow-list is a checked-in project catalogue, not a live parser of the bundled DAT files. Phase 2 must validate it against pinned upstream DAT releases.
- The bundled `geosite.dat` and `geoip.dat` files are retained as original legacy artifacts; their upstream revision/checksum is not established here.
- Mihomo output is a native rules section using GEOSITE/GEOIP and requires compatible geodata configuration and existing policy names.
- sing-box output is a route fragment and includes a manifest of required named rule sets. Matching `.srs` assets and the `route.rule_set` declarations are phase 2 work; do not deploy it as a complete standalone config yet.
- Mihomo `.mrs` and sing-box `.srs` binary compilation is not implemented in phase 1.
- The source archive had no LICENSE file. Check licenses of all upstream data before redistributing generated data.
