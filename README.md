# NEXUS
Open-source universal knowledge infrastructure combining decentralized offline networking, information provenance, verifiable intelligence, versioned memory and autonomous learning.

## Current prototype
Rust object storage, local incremental copying, signed revision envelopes and explicit provenance graph traversal. Run `cargo test` to validate. Signatures establish integrity and authorship relative to a key, not factual truth. Network transport, trust management, AI and mobile applications remain future work.

## v0.3
Atomic no-overwrite object publication, 64 MiB per-object limit, symlink checks and persistent signed revision DAG with parent validation and branch heads. Merge revisions explicitly reference multiple parents; content merge is not automatic. Library API: `history::History`. Stores must remain under trusted directory ownership; checks do not defend against concurrent malicious filesystem changes. Power-loss durability and cross-device synchronization remain unverified.
