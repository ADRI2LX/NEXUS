# Controlled application updates
Release operators use a dedicated protected signing key, never a knowledge author's key. Create it offline with keygen-protected and distribute its full fingerprint through a separate trusted channel. No production key is bundled in this repository.
```sh
nexus sign-update RELEASE_KEY 0.78.0 android nexus.apk manifest.json
nexus check-update manifest.json APPROVED_SIGNER 0.77.0 android
nexus verify-update-package manifest.json APPROVED_SIGNER 0.77.0 android nexus.apk
```
The manifest binds version, platform, exact artifact basename, length and BLAKE3 digest with a domain-separated Ed25519 signature. The checker compares numeric three-part versions, refuses wrong signer/platform and identifies older releases. Package verification requires a newer release and matching file bytes. Metadata verification alone does not verify a downloaded binary. No automatic installation, rollback prevention at OS level, freshness guarantee, revocation or official release signing key yet. Android APKs must also match the installed app's signing certificate; iOS distribution requires Apple's signing and distribution mechanisms. Back up data before updating. Never publish signing secrets. The GitHub Releases page may not yet contain a release.

## Verified download (0.90)
```sh
python tools/download_update.py --binary target/release/nexus --manifest manifest.json --signer APPROVED_SIGNER --platform windows --output downloads
```
The tool uses the signed version and filename to construct a GitHub Releases URL with tag vVERSION; redirects are limited to HTTPS GitHub release asset hosts. It checks metadata first, streams no more than signed bytes, invokes the real package verifier and publishes the file without replacement. The output directory must exist and support hard links. No installation, privilege escalation, automatic restart or rollback. The regression test uses a fake network response and real signed package validation, not a live release download. Production signing keys and real release assets still need provisioning.

## Native file verification (0.91)
Choose a signed newer manifest and independently approved signer fingerprint, then select the downloaded package in the mobile update screen. Android verifies a bounded private copy, then deletes it. iOS reads a user-selected file. No OS signature checking or installation is performed by NEXUS. Do not install untrusted or subsequently modified files.
