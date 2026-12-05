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
