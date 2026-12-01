# Legacy DAT snapshot (unverified provenance)

These two files were present in the user-uploaded `v2ray-rules-main.zip` and
are retained only as an archival snapshot. Their origin/version/checksums were
not established during import. They are **not** used by the default build.

The production build downloads V2Fly's official `dlc.dat` and `geoip.dat`
through `scripts/sync_official.py`, verifies each official SHA-256 sidecar,
and writes them to `sources/upstream/v2fly/`.
