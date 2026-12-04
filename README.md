# NEXUS
Open-source universal knowledge infrastructure combining decentralized offline networking, information provenance, verifiable intelligence, versioned memory and autonomous learning.

## Current prototype
Rust object storage, local incremental copying, signed revision envelopes and explicit provenance graph traversal. Run `cargo test` to validate. Signatures establish integrity and authorship relative to a key, not factual truth. Network transport, trust management, AI and mobile applications remain future work.

## v0.3
Atomic no-overwrite object publication, 64 MiB per-object limit, symlink checks and persistent signed revision DAG with parent validation and branch heads. Merge revisions explicitly reference multiple parents; content merge is not automatic. Library API: `history::History`. Stores must remain under trusted directory ownership; checks do not defend against concurrent malicious filesystem changes. Power-loss durability and cross-device synchronization remain unverified.

## v0.4: local knowledge workflow
```sh
cargo test
cargo run -- keygen author.key
cargo run -- publish library author.key "Water lesson" lesson.txt --source https://example.org
cargo run -- search library water
cargo run -- heads library
cargo run -- sync-history library backup
```
Keep author.key private and outside any shared folder. It is a raw key, not encrypted. Only share public content. A signature identifies a key, not a verified human or the truth of a claim.

### Experimental LAN transport
On a trusted machine: `cargo run -- serve-public library/objects 127.0.0.1:7878`.
On the same machine: `cargo run -- pull received 127.0.0.1:7878`.
Use an explicitly chosen LAN IP on a trusted isolated network to connect two machines. No TLS, authentication, discovery, relay or private sharing yet. Inventory limited to 4096 objects and objects to 64 MiB. Transfer copies only missing objects. For complete signed libraries, copy a staging library over a trusted medium and use sync-history to validate and import it. Search is lexical, not an LLM.
