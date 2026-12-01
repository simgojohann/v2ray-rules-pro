# Release and verification

## Tag-based release

Create and push a semantic version tag such as `v0.3.0`. The release workflow:

1. Runs unit and fixture integration tests.
2. Downloads V2Fly assets and verifies upstream SHA-256 sidecars.
3. Builds Xray JSON, Mihomo MRS and sing-box SRS using the installed client compilers.
4. Packages generated output, creates `SHA256SUMS`, signs the archive with keyless Sigstore/Cosign using GitHub OIDC, and publishes a GitHub Release.
5. Generates a GitHub build-provenance attestation for the release archive.

The release workflow requires repository Actions permissions for `contents: write`, `id-token: write`, and `attestations: write`. No long-lived signing private key is stored in repository secrets.

## Verification

Download the release archive and its `.sigstore.json` bundle, then verify with the expected GitHub repository identity and workflow identity. Example (replace the placeholders):

```bash
cosign verify-blob \\
  --bundle v2ray-rules-pro-v0.3.0.zip.sigstore.json \\
  --certificate-identity-regexp 'https://github.com/OWNER/REPO/.github/workflows/release.yml@refs/tags/v0.3.0' \\
  --certificate-oidc-issuer 'https://token.actions.githubusercontent.com' \\
  v2ray-rules-pro-v0.3.0.zip
sha256sum -c SHA256SUMS
```

The first public release should be treated as a candidate until the actual Xray, Mihomo and sing-box binaries are exercised against a representative live configuration on each target platform.
