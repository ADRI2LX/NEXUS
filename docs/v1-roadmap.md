# NEXUS V1 release workstream ledger
This is a living scope ledger, not a completion percentage. Implemented means source is present; verify the exact commit's CI and actual hardware before accepting a release. No roadmap item is considered done merely because a placeholder screen exists.
| Workstream | Current implemented subset | Remaining before broader production scope |
|---|---|---|
| Network | signed discovery, pinned mTLS, one-shot mobile exchange, peer-reported save receipts, PC pairing helper | mobile keystores, QR enrollment, persistent approvals, graph/attachment sync, mobile reconnection, cancellation, mesh and Bluetooth/Wi-Fi Direct or tested platform equivalents |
| Intelligence | PC optional local model and retrieval, native verbatim evidence retrieval | actual mobile model inference, multimodal, measured grounding and resources, model safety |
| Memory | immutable signed history, mobile capsule store, verified full-text and native TF-IDF vector search, optional PC neural embeddings, complete local text branch export | larger indexes, native neural embeddings, conflict resolution, cross-platform graph/attachments |
| Learning | PC candidate training/evaluation, native ephemeral text classifier | representative datasets, independent evaluations, neural training/inference, versioned candidates and operator activation |
| Truth | signature, source provenance, quotation checks, local ancestry and excerpts | source credibility and evidence review, contradiction workflows; never equate signature with factual truth |
| Verify | bounded WASM PC, exact portable integer/rational science | symbolic/numerical tools, units, graphical scientific views, reproducible mobile experiments |
| IDE | local projects and history | real code editing/LSP, sandboxed tools, debugger, collaboration; subordinate to knowledge mission |
| Security | protected author keys and encrypted identity recovery, encrypted backups, private CA/pins, explicit approval | active library encryption, secure hardware-backed key storage, key rotation, external audit |
| Multimedia | PC document ingestion, optional OCR/metadata | native PDF/media, signed attachments, real multimodal models |
| Language | phrasebook, optional PC translation engine | measured multilingual model quality, native speech/translation |
| Design | responsive local workspace, Android/iOS native screens | coherent navigation, accessibility, responsive device tests, localization |
| Mobile | signed text import/export, authoring, learning, evidence, transfer, backup and update checks | physical acceptance, full history/files, power/resource tests and secure key recovery |
| Desktop | packaged local workspace for three OSes, portable archives and unsigned integrity evidence | signed platform installers, recovery, native shell |
| Update | signed manifest, verified downloader CLI, native file verifier | trusted release signing identity, real release assets, secure staged install and recovery |
| Performance | bounded input, storage, transport | benchmarks on representative hardware and large datasets |
| Ecosystem | local API and Python SDK | versioned extension contracts, permissions, more SDKs |
| Quality | cross-platform CI, unit and integration tests, package builds | physical regression, fuzzing/load, reproducibility, independent review, documented acceptance |
## Release blockers requiring maintainer participation
Stable signing keys and certificates must be created and controlled by the maintainer outside the repository. Real phone/PC tests, release installation and an independent security review cannot be replaced with simulator or automated CI. No release tag V1.0 should be created until the chosen release scope and gates in product-readiness.md are accepted. The broader aspirational roadmap may continue after a scoped stable release.
