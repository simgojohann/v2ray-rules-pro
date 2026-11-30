# Legacy per-module rule files — archived, not read by the build

The files next to this note (`ai.json`, `base.json`, `cdn-opt.json`,
`cn-direct.json`, `game-direct.json`, `geo-precision.json`,
`gfw-proxy.json`, `media.json`, `telegram.json`) are the original
per-module fragments from the first upload. They are kept verbatim for
history only.

**The build does not read them.** The single source of truth is
`rules/rules.json`, compiled by `main.py` into one IR and then into
Xray / Mihomo / sing-box outputs. Editing a legacy fragment changes
nothing; edit `rules/rules.json` instead.

Known drift (do not "fix" the legacy files to match — they are the
record of what was imported):

- `game-direct.json` still maps game domains to `direct`; the
  canonical model maps them to the `game` outbound.
- `cn-direct.json` still lists `geosite:private` under the CN rule;
  the canonical model has a separate `private-domain` rule.
- The legacy Telegram IP rule relied on `geoip:telegram`, which V2Fly
  removed from official geoip.dat; the canonical `telegram-ip` rule
  now uses explicit CIDRs from `core.telegram.org/resources/cidr.txt`.
