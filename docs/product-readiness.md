# Product readiness gates — NEXUS

The product is a family of local-first clients and one signed knowledge engine.
Do not use version numbers or a subjective percentage as a release certification.

| Area | Current scope | Required before a production-ready claim |
|---|---|---|
| Rust core | signed content, transfer, storage, search, verification | hostile-input and load tests, dependency reproducibility, independent security review |
| Web | loopback workspace and opt-in publishing | browser/device accessibility testing, robust error states, authenticated architecture before any remote exposure |
| Windows/Linux/macOS | portable distribution of the local workspace | validated packaged binaries on all OSes, signed distribution, upgrade and recovery tests |
| Android | native unsigned draft library plus separate engine client | actual device regression, integrated signed engine, stable release signing, safe upgrade |
| iOS | native unsigned draft library | physical-device testing, signing, integrated engine, App Store readiness |
| Exchange | signed bundles, TLS and draft interchange | physical peer testing; Bluetooth/Wi-Fi Direct or alternative supported mobile transfer |
| AI | optional local generation, embeddings, classifier training | real local model tests, representative datasets, model provenance, no automatic promotion |
| Translation/media | local dictionary, optional model/OCR | actual multilingual and OCR benchmarks, reliable dependency setup |
| Security | signed content, key protection, encrypted portable backups | threat model, external review, private data recovery and encryption coverage |
| Release | CI build artifacts | signed installable deliverables, documented support matrix, release checksums and reproducible builds |

## Required evidence

A platform gate requires completed successful CI for the exact commit, a manual acceptance run on actual target hardware, and documented remaining limitations. Simulator or unit-test success alone is not a device acceptance result. Mobile draft interchange strips signatures and history; use signed bundles for verifiable content.

## Interoperability fixture

examples/mobile-drafts.json is a shared unsigned draft interchange fixture, exercised by Rust, Android and Swift tests. It includes accented Latin and non-Latin text. Do not put actual private documents into the fixture.

## Release scope

Do not advertise a signed IPA, Windows installer, embedded mobile engine, real peer discovery over Bluetooth or real model benchmarks until those have been implemented and verified.
