# Product readiness gates — NEXUS

The product is a family of local-first clients and one signed knowledge engine.
Do not use version numbers or a subjective percentage as a release certification.

| Area | Current scope | Required before a production-ready claim |
|---|---|---|
| Rust core | signed content, transfer, storage, search, verification | hostile-input and load tests, dependency reproducibility, independent security review |
| Web | loopback workspace and opt-in publishing | browser/device accessibility testing, robust error states, authenticated architecture before any remote exposure |
| Windows/Linux/macOS | portable distribution of the local workspace | validated packaged binaries on all OSes, signed distribution, upgrade and recovery tests |
| Android | native drafts, shared Rust signed text library, direct TLS exchange, encrypted batch backup | physical device regression, full graph/attachment sync, stable release signing, safe upgrade |
| iOS | native drafts, shared Rust signed text library, direct TLS exchange, encrypted batch backup | physical-device testing, signing, full graph/attachment sync, App Store readiness |
| Exchange | signed bundles, pinned mutual TLS, mobile one-shot transfers and draft interchange | physical peer testing; Bluetooth/Wi-Fi Direct or alternative supported mobile transfer |
| AI | optional local generation, embeddings, classifier training | real local model tests, representative datasets, model provenance, no automatic promotion |
| Translation/media | local dictionary, optional model/OCR | actual multilingual and OCR benchmarks, reliable dependency setup |
| Security | signed content, key protection, encrypted portable backups | threat model, external review, private data recovery and encryption coverage |
| Release | CI build artifacts, signed manifest checker and verified download CLI | signed installable deliverables, documented support matrix, release checksums and reproducible builds |

## Required evidence

A platform gate requires completed successful CI for the exact commit, a manual acceptance run on actual target hardware, and documented remaining limitations. Simulator or unit-test success alone is not a device acceptance result. Mobile draft interchange strips signatures and history; use signed bundles for verifiable content.

## Interoperability fixture

examples/mobile-drafts.json is a shared unsigned draft interchange fixture, exercised by Rust, Android and Swift tests. It includes accented Latin and non-Latin text. Do not put actual private documents into the fixture.

## Release scope

Do not advertise a signed IPA, Windows installer, a fully integrated mobile history engine, real peer discovery over Bluetooth or real model benchmarks until those have been implemented and verified. The embedded Rust subset is not the entire desktop engine.

## Remaining release blockers (v0.90)
- Exact-commit CI green, physical Android/iOS/desktop acceptance and independent security review.
- Mobile native full-history and attachment sync, simplified certificate provisioning, revocation and safe rotation, transfer acknowledgment/cancellation, Bluetooth or suitable platform transport.
- Stronger privacy: active library encryption, OS key storage, encrypted recovery of all data (current batch backup is limited to 1 MiB), migration and disk-failure tests.
- Native inference on real devices, multimodal models and measured multilingual quality, representative learning evaluations, memory provenance.
- Release signing credentials controlled by the maintainer, stable Android signing identity, Apple signing/distribution, install/upgrade/rollback testing, verified real release assets, accessible UI acceptance. No production keys should be checked into source control.


## Exact-commit builds and independent archive verification
All three client workflows run on every push to main and every pull request targeting main, in addition to manual dispatch. This avoids path-filter gaps in the release evidence; it increases CI usage. Pull-request merge commits are not substitutes for main's exact source commit.

Desktop packaging now verifies each generated archive with the separate verify_release.py tool before artifact upload. A maintainer can repeat the check after downloading the archive and its adjacent JSON:

    python tools/verify_release.py --directory downloads --version 0.99.0 --platform windows --commit EXPECTED_FULL_SOURCE_SHA

Use the independently expected version, platform and exact commit, not values copied blindly from the evidence. The verifier rejects malformed/duplicate metadata, unexpected build identity, non-regular files, excess bytes, truncation and SHA-256 mismatches. It never extracts or installs the archive. Both files must come from a trusted directory; unsigned evidence does not authenticate the publisher or protect against replacement of both files. Signed distribution, physical acceptance, recovery and independent security review remain required.


## CI regression fixes
Windows workspace publication now flushes a writable, non-truncating handle before the atomic no-overwrite link. Failure to flush remains fatal; regression tests check both the handle mode and that a failed flush cannot publish a destination. Android CI caches Robolectric's instrumented SDK Maven downloads and retries the observed Maven Central HTTP 429 error up to two additional times with backoff. It still fails if no matching rate-limit diagnostic is present or attempts are exhausted; APK publication requires successful tests. A dependency outage is not evidence that the client works or that it is broken. Successful exact-commit CI remains mandatory.


## Manual release CI evidence gate
After the four push workflows for the exact main commit have completed, dispatch Release CI evidence on main in GitHub Actions. It requests read-only Actions data and checks complete API pagination, exact commit, main branch, push event and the latest matching result for each required workflow. Missing, failed, skipped, cancelled or incomplete workflows block the CI gate. The JSON report is uploaded even when a valid report indicates CI failure. Malformed or incomplete API input is rejected without producing a report.

The report is a point-in-time CI check, not a signed attestation, physical-device acceptance or production approval. It always marks production_approved false. No tag, release, install or signing action is performed. Run it again after reruns or source changes. The same evaluator can be used offline with trusted API JSON; untrusted or manually fabricated input has no evidentiary value.
