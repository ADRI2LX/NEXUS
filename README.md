# NEXUS
Open-source universal knowledge infrastructure combining decentralized offline networking, information provenance, verifiable intelligence, versioned memory and autonomous learning.

## Current prototype
Rust object storage, local incremental copying, signed revision envelopes and explicit provenance graph traversal. Run `cargo test` to validate. Signatures establish integrity and authorship relative to a key, not factual truth. See the version sections below for the current experimental LAN/TLS transport, trust policy, verifier and local assistant. Mobile applications and production deployment remain future work.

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

## v0.5: local trust and verification
```sh
cargo run -- trust trust.json AUTHOR_FINGERPRINT trusted
cargo run -- assess library REVISION_ID trust.json
cargo run -- verify-arithmetic "2 3 + 4 *" 20
```
Trust is a manually managed local author policy, not a global reputation score. Evidence reports validate signatures, object integrity and inherited declared sources, not factual accuracy. Arithmetic verification is limited to bounded integer reverse Polish notation; it is not a general sandbox.

For a public library, start two serve-public processes, one for library/objects and one for library/revisions, on separate ports. Then run:
```sh
cargo run -- pull-library staging destination 127.0.0.1:7878 127.0.0.1:7879
```
Staging retains downloaded objects for incremental transfers; validated revisions are imported parent-first. Do not point staging at the destination or share secrets. Use only on an isolated trusted network until authenticated encryption is implemented. Trust policy files must be locally controlled; concurrent edits are not supported.

## v0.6: WebAssembly verification and local web reader
```sh
cargo run -- verify-wasm examples/verify.wat 42
cargo build
python3 tools/hub.py --binary target/debug/nexus --library library
```
Open http://127.0.0.1:8080 on the same device. The browser reader supports lexical search and inspecting signed revision metadata. It is deliberately read-only and loopback-only, not a multi-user community server.
The Wasm interpreter accepts modules exporting verify() -> i64, rejects host imports, and sets fuel, module-size and memory limits. It is experimental and is not a substitute for process isolation and external security audits.

## v0.7: optional local AI assistance
```sh
cargo build
python3 tools/assistant.py --binary target/debug/nexus --library library "water"
python3 tools/assistant.py --binary target/debug/nexus --library library --model MODEL_NAME "water"
```
Without a model the tool returns matching excerpts and revision IDs. With an already installed local Ollama model it generates an explicitly unverified answer using those excerpts. No model is bundled, downloaded or trained automatically; the user controls model choice and installation. The model endpoint is fixed to loopback; no automatic tool execution. Prompt injection remains a risk for generated responses. See docs/security.md.

## v0.8: mutual TLS network
Use a private CA and separate server/client certificates (server certificate needs a matching DNS/IP SAN; client certificate needs clientAuth). Store private keys outside the repository. Never share the CA private key.
```sh
cargo run -- serve-tls library/objects 127.0.0.1:7878 ca.pem server.pem server.key
cargo run -- pull-tls received 127.0.0.1:7878 localhost ca.pem client.pem client.key
```
The TLS path requires both peers to authenticate with certificates signed by the configured CA. All authenticated clients can read the selected store. Certificate issuance and revocation management remain external; do not use this for confidential production workloads without an audit. Legacy serve-public/pull remain explicitly unencrypted. Run the ephemeral certificate smoke test using OpenSSL: python3 tools/tls_smoke.py target/debug/nexus.

## v0.9: large raw objects and encrypted library import
```sh
cargo run -- add-large store video.mp4
cargo run -- extract-large store MANIFEST_ID restored.mp4
```
Large files are streamed in 4 MiB chunks with a content-addressed manifest and complete-file digest. Up to 4095 chunks per file (roughly 16 GiB); the existing network inventory limit of 4096 objects can be reached sooner for a library with other content. Extraction is no-overwrite and verified before publication. This is raw-store support, not yet integrated with signed revision dependency tracking or media playback.

To import a signed library over mutual TLS, start two serve-tls processes for objects and revisions and use:
```sh
cargo run -- pull-library-tls staging destination 127.0.0.1:7878 127.0.0.1:7879 localhost ca.pem client.pem client.key
```
The two servers must use certificates matching the supplied server name. Staging and destination must be separate, non-nested paths; the CLI rejects overlapping directories.

## v0.10: causal collaborative metadata and audit
Create a JSON patch, for example:
```json
{"format":"nexus-metadata-v1","fields":{"title":"Science lesson","language":"fr"}}
```
```sh
cargo run -- meta-publish library author.key Metadata patch.json
cargo run -- meta-view library HEAD_ID
cargo run -- meta-publish library author.key Edit edit.json PARENT_ID
cargo run -- meta-view library HEAD_A HEAD_B
cargo run -- audit library
```
Multiple concurrent values survive until a subsequent signed patch references all relevant heads and resolves the field. JSON null represents deletion, not physical erasure. This is a causal multi-value register for metadata, not collaborative rich text or a general CRDT editor. Patches are limited to 1 MiB and a materialization to 512 revisions. Audit checks stored hashes, signatures and direct references; its unreferenced object count is informational, not permission to delete (raw chunks may still be needed).

## v0.11: full-text catalog and quotation evidence
```sh
cargo run -- index library catalog.sqlite
cargo run -- search-index catalog.sqlite "education sciences"
cargo run -- verify-quote library REVISION_ID "exact quotation" trust.json
```
The SQLite FTS5 catalog supports token-based ranking and accent-insensitive matching. It is a rebuildable local cache of signed revisions, not authoritative evidence; rebuild it after updates. Only the first 200,000 characters of UTF-8 content are indexed. Non-text files need extraction support. Quotation reports include exact-match status, source revision, byte offset, nearby context and the local author policy. They do not establish factual truth, detect all paraphrases or evaluate omitted context automatically.

## v0.12: controlled offline learning
```sh
python3 tools/learning.py train --train examples/learning/train.jsonl --test examples/learning/test.jsonl --output candidate.json
python3 tools/learning.py predict --model candidate.json "river water"
```
The Python standard-library implementation trains a small multinomial naive Bayes text classifier. Training and test datasets use explicit separate JSONL files with text and label fields; normalized duplicates and exact overlap are rejected. Reports record SHA-256 dataset fingerprints, accuracy, balanced accuracy, per-class recall, confusion matrix, majority baseline and abstentions. The model is a candidate, never automatically promoted. Example data are synthetic smoke-test fixtures, not evidence of real-world performance. No LLM is trained or updated by this pipeline.

## v0.13: signed large attachments
```sh
cargo run -- publish-attachment library author.key "Video lesson" video.mp4
cargo run -- sync-history library backup
cargo run -- extract-attachment backup REVISION_ID restored.mp4
cargo run -- audit backup
```
A reserved signed source marker identifies a chunk manifest without breaking existing v1 signatures. Import copies and verifies all required chunks before publishing a revision; extraction checks the whole file. A damaged already-imported attachment is reported, not silently repaired. Catalog/search currently index the manifest as text, not the binary media. The network inventory limit still applies; no video decoding or playback is included.

## v0.14: verified local document reader
```sh
cargo run -- read-document library REVISION_ID
cargo build
python3 tools/hub.py --binary target/debug/nexus --library library
```
The local browser now displays verified plain-text documents, author fingerprints, declared sources and links to parent revisions. Untrusted document content is escaped; previews are limited to 100,000 characters. Binary attachments show verified size and can be extracted using the CLI. No HTML/JavaScript from documents is executed. The browser remains local-only and read-only. No mobile application or general-purpose PDF/EPUB renderer is included.

## v0.15–0.16: local workspace
The CLI adds browse LIB OFFSET LIMIT and version. The responsive browser provides overview, library paging, document reading, retrieval-only assistant, integer verification, integrity audit and network instructions. Counts and results come from the Rust CLI. Run cargo build and python3 tools/hub.py --binary target/debug/nexus --library library. The browser remains loopback-only and read-only. No live peer telemetry, generated answers or mobile native application in this interface.

## v0.17: offline knowledge bundles
```sh
python3 tools/bundle.py --binary target/debug/nexus export library knowledge.nexus.zip
python3 tools/bundle.py --binary target/debug/nexus import knowledge.nexus.zip restored
```
Bundles are transport containers, not encrypted archives. Only content you intend to share belongs in them. Export audits the library, import checks path names, sizes and duplicates and uses a separate temporary staging directory before Rust audits and imports signed revisions. Limits: 8192 entries, 64 MiB per entry, 2 GiB total. Use a quiescent source library while exporting. The bundle format preserves signed revisions and attachment dependencies, not keys or trust policies.

## v0.18: opt-in IPv4 discovery
On a machine running a TLS server, announce its configured port with python3 tools/discovery.py announce --bind 0.0.0.0 --tls-port 7878. From another machine on the same trusted LAN, run python3 tools/discovery.py scan. A directed IPv4 address can be provided with --target. Announcements are unauthenticated hints, not proof of identity or availability. Verify the server name and certificate using the existing mutual TLS transport before exchanging data. Discovery is disabled unless explicitly started; no keys, document titles or identities are broadcast. Broadcast may be blocked by routers, firewalls or mobile OS restrictions. Loopback discovery is tested; physical multi-device discovery remains unvalidated.

## v0.19: provenance graph and document ingestion
Use nexus trace LIB REVISION to list signed ancestry nodes, links and repeated declared sources. Repeated citations do not prove source independence. Use python3 tools/ingest.py --binary target/debug/nexus --library library --key author.key --file lesson.html to extract and sign text from TXT, Markdown, HTML or EPUB. Optional PDF text extraction requires pypdf installed separately. EPUB chapters are sorted by filename, not publication spine; formatting and images are not preserved. For untrusted complex PDF files use an externally isolated environment. No OCR or fact-checking implied.

## v0.20: provenance workspace and opt-in local generation
Open a document and choose Trace provenance. Start the local hub with --model MODEL_NAME to enable generation through the previously installed Ollama service at 127.0.0.1:11434. The default remains retrieval-only. No model is automatically installed or downloaded. Answers remain unverified; the assistant JSON report detects full revision IDs outside the retrieved source set, but cannot establish entailment or factual truth. The browser remains loopback-only.

## v0.21: simplified local launch
Run python3 tools/start_local.py to compile a release binary and start the loopback workspace, or pass --binary PATH to use an existing build. The library defaults to ~/.nexus/library. See docs/android.md for experimental Termux instructions. No native APK or physical Android validation yet. Optional local model requests and search terms are not sent to a cloud service by NEXUS, but browser GET history may retain questions; avoid entering sensitive information in the browser.

## v0.22: protected signing keys
Use nexus keygen-protected author.key to generate a password-protected signing key. Publish, publish-attachment and meta-publish prompt interactively when opening a protected key. Argon2id uses 64 MiB, three iterations and one lane; XChaCha20-Poly1305 authenticates the envelope header. Raw legacy keys remain supported and are not automatically migrated. Keep keys and backups private; there is no passphrase recovery. This protects signing keys at rest, not the entire library, and is not an independent cryptographic audit.

## v0.23: offline translation and media inspection
Run python3 tools/translate.py --source fr --target sw Merci. The small editable example phrasebook is exact normalized phrase lookup, not fluent translation; unknown phrases abstain. Optional --engine argos uses separately installed Argos Translate packages and language models, with no automatic downloads. Run python3 tools/media.py image.png for local image dimensions and format (requires Pillow), or add --ocr --language fra with separately installed Tesseract and language data. OCR is optional and not a visual reasoning model. Untrusted media should be processed under external process isolation. No bundled models or automatic cloud calls.

## v0.24: neural training from scratch
Run python3 tools/neural.py train --train examples/learning/train.jsonl --test examples/learning/test.jsonl --output neural.json. Run python3 tools/neural.py predict --model neural.json "river water". This is a small supervised CPU neural network with a 16-unit tanh hidden layer, softmax, backpropagation, deterministic initialization and a separate test set. It reports initial/final loss, accuracy, baseline, confusion matrix and dataset SHA-256. No automatic model promotion. The sample dataset is synthetic and tiny; the classifier is not an LLM or a general intelligence model. Inputs, vocabulary, epochs and class count are bounded.

## v0.25: translation workspace and local privacy
The browser includes Translate, an offline phrasebook interface that returns unavailable for unknown phrases. HTTP request logging is disabled and a no-referrer policy is sent. Browser history may still retain GET queries; do not enter sensitive data. No neural translation is automatically enabled in the web interface. The browser still binds to loopback and remains read-only.

## v0.26: local model registry
Register evaluated classifiers with python3 tools/registry.py --root models register neural.json. Use list, show ID and active to inspect the registry. Explicit activate ID requires at least 100 test samples, 80% accuracy and better performance than the reported majority baseline by default. These thresholds are configurable and not proof of suitability. Candidate bytes are content-addressed by SHA-256; evaluation claims are not independently reproduced or attested. Registry activation selects a pointer only and does not modify the Ollama assistant. Keep registry directories under trusted local ownership.

## v0.27: token-aware retrieval
The default lexical search now folds case and accents, splits words on punctuation, removes common French/English question words when other terms exist, ranks coverage and returns excerpts near matching words. It does not match arbitrary substrings or search binary attachment manifests. Text scanning is limited to 200,000 characters per revision. This is lexical retrieval, not embeddings or semantic reasoning.

## v0.28: bounded transfer sessions
Both TCP and TLS object transfer reject duplicate requests in the same session and limit total object payload to 2 GiB per connection. The client also enforces the remaining byte budget before allocating a received frame. On interruption or budget exhaustion, already verified objects remain stored; rerun the pull command to resume missing objects. The existing 4096-ID inventory limit remains. This is not a global disk quota, full denial-of-service defense, or multi-peer scheduling.

## v0.29: sparse vector retrieval
Run nexus search-vector LIB QUERY for offline TF-IDF cosine ranking. It uses accent-folded token counts, document frequencies and title weighting, with contextual excerpts. It is a lexical vector baseline, not a learned semantic embedding model. It scans at most 2048 signed revisions, with 100,000 characters and 4096 tokens per body; large libraries should use the SQLite index. Scores measure similarity, not factual reliability.

## v0.30: vector search and model registry workspace
The library search results link to lexical and TF-IDF modes. The AI models page shows registered candidates, reported evaluation metrics and the active selection. Start the hub with --model-registry PATH (or use the default models directory next to the library). The web page is read-only; register and activate via tools/registry.py. It does not execute candidate classifiers or automatically replace the optional Ollama model. HTTP smoke tests cover the added routes.

## v0.31: explicit local conversation memory
Use python tools/memory.py --db memory.sqlite --library library new Research to create a session. Pass --memory-db memory.sqlite --session SESSION_ID to tools/assistant.py to record a question and its unverified answer. Use the memory list, history and forget commands to inspect or delete a session. Sessions are scoped to the canonical library path. Nothing is stored automatically, and stored turns are not yet included in model prompts. The database is not encrypted; secure_delete is enabled but removal cannot erase external backups or filesystem copies.

## v0.32: optional neural embeddings
Use python tools/embeddings.py --binary target/debug/nexus --library library --index embeddings.json --model LOCAL_EMBEDDING_MODEL build, then replace build with search "question". An installed local Ollama embedding model is required; no automatic download. Configure the Ollama service itself for offline use. The bounded index covers up to 256 revisions and four overlapping passages per text document, not entire long documents. It is an unencrypted derived cache; keep it private and rebuild when the library or embedding model changes. Search rechecks returned passages against signed documents. Cosine similarity is not factual verification. Unit tests use simulated embeddings, not a real neural service.

## v0.33: contextual and neural assistant retrieval
The CLI assistant and local hub accept paired --embedding-index and --embedding-model options. Build the index first using tools/embeddings.py. The default remains lexical search. With explicit CLI memory enabled, retrieval also includes the last two user questions, never old generated answers as evidence. The current question and newly retrieved excerpts remain the generation prompt. Conversation memory remains opt-in and is not enabled in the browser. Tests simulate embedding responses; actual model quality and offline configuration must be validated separately.

## v0.34: native Android companion (experimental)
The android directory contains a minimal native Java Android client, with a restricted WebView that only permits http://127.0.0.1:8080. It disables JavaScript, cookies, file/content access and remote navigation. Run the NEXUS server separately in Termux using python tools/start_local.py, then open the companion. It is NOT a standalone offline Rust engine packaged in an APK. Build with JDK 17, Android SDK 35 and Gradle 8.9: gradle -p android testDebugUnitTest assembleDebug. The Android workflow builds a debug APK artifact; device runtime, Android WebView network policy and Termux build compatibility still require physical testing. No release signing or Play Store distribution.

## v0.35: local JSON API and Python SDK
The hub exposes read-only GET endpoints under /api/v1/: version, browse, search, document, provenance and audit. The SDK in tools/sdk.py uses a fixed loopback address, blocks redirects and proxies, and bounds responses. Example: PYTHONPATH=tools python -c 'from sdk import Client; print(Client().browse())'. This is not a public authenticated multi-user service. No CORS access is granted; untrusted local processes may still access the service. The SDK trusts the local server to validate signed documents and does not independently verify signatures. Browser and SDK smoke tests run against the real Rust CLI.

## v0.36: opt-in local publishing
By default the hub remains read-only. To enable the Publish page, create a dedicated raw signing key outside the library using nexus keygen and start tools/start_local.py --publish-key /private/path/author.key. The web form supports text, title, optional parent and declared source. Same-origin POST and per-process CSRF token checks, bounded forms and fixed CLI arguments protect against common browser attacks. This mode does not accept encrypted interactive keys or file uploads. The signing key is unencrypted and accessible to the running process; other local applications can potentially access loopback. Do not enable publishing on an untrusted device or expose the service to a network. Use CLI protected keys for high-value identities. Publication is append-only, not deletion or editing of existing signed revisions.

## v0.37: optional assistant author policy
Configure an author policy via the existing nexus trust POLICY AUTHOR STATUS command. Pass --trust-policy POLICY to the assistant or hub launcher to exclude blocked authors from retrieved evidence before generating an answer; --trusted-only also excludes unknown authors. Candidates are filtered after retrieval, so results can be empty even when lower-ranked eligible documents exist. This policy does not affect global library search, peer synchronization, or prove truth. Missing or malformed policies fail closed. The publishing form also rejects malformed CSRF tokens and uses same-origin referrer policy on the compose page.

## v0.38: encrypted portable backups
After exporting a bundle with tools/bundle.py, run nexus encrypt-backup knowledge.nexus.zip knowledge.nexus.enc. Restore with nexus decrypt-backup knowledge.nexus.enc restored.zip, then use the existing bundle import command. Passphrases are entered interactively, never passed on the command line. The versioned envelope uses random salt and nonce, Argon2id and XChaCha20-Poly1305 authenticated encryption. Decryption authenticates the entire file before writing output; existing output files are never overwritten. This implementation handles files up to 64 MiB in memory, not the full 2 GiB bundle limit. Plaintext input/output archives remain on disk until separately removed; encryption does not encrypt the live library or erase copies. No independent security audit or passphrase recovery.

## v0.39: Android offline drafts
The Android launcher now opens a native SQLite notebook that works without Termux: create, edit, search, delete, export plain text through Android's document picker, or explicitly share saved drafts through the OS chooser. These drafts are unsigned and separate from the Rust library; the full engine remains available through the companion WebView and must be started separately. Up to 1000 drafts, 100 results per query and 32768 UTF-16 units per text. The database is private to the app but not independently encrypted; exported/shared copies may leave the device. No direct Bluetooth or Wi-Fi Direct protocol is implemented. CI builds and tests pure Java validation; on-device SQLite and activity lifecycle still need physical testing.

## v0.40: recomputed held-out model evaluation
Run python tools/evaluate_model.py --root models --id MODEL_ID --train train.jsonl --test independent.jsonl --output evaluation.json. The training digest must match the registered candidate, and the new test digest must differ from the original reported test file. Exact normalized overlap with the supplied training data is rejected. Model dimensions and numeric values are checked. The evaluator recomputes accuracy, balanced accuracy, recall, confusion, baseline, abstentions and individual prediction records. It never activates a model. The supplied training and test provenance, semantic leakage, and real-world generalization remain unverified. This is a separate evaluation tool, not a certification or a change to the existing registry activation policy.

## v0.41: Android offline text import
The native draft library imports text/plain files selected explicitly through the Android document picker. It validates UTF-8, rejects NUL characters, empty content and inputs over 128 KiB or 32768 UTF-16 units. The user reviews the imported text, provides a title and explicitly saves it. Exported drafts can be transferred using any user-chosen file-sharing mechanism and imported on another device. Imported drafts remain unsigned; this is not a direct Bluetooth or Wi-Fi Direct transport, nor signed library synchronization. Java unit tests cover malformed input and size limits; actual device file picker and SQLite behavior still require testing.

## v0.42: selective knowledge exchange
Use nexus plan-exchange SOURCE DEST REVISION... to preview a parent-closed selection, then nexus exchange SOURCE DEST REVISION... to copy it. The selection includes the requested signed revisions, all ancestors, and their object/attachment dependencies, not unrelated branches. Review the complete plan before sharing: ancestors and declared sources may contain sensitive information. Existing destination revisions and source dependencies are validated in the plan; copying is parent-first and idempotent. This is local filesystem transfer, not a new network transport. Source/destination must be separate trusted directories; use quiescent libraries. A plan may create empty destination directories but does not copy knowledge. Partial progress can remain after an I/O error.

## v0.43: selective portable bundles
Use python3 tools/bundle.py --binary target/debug/nexus export library selected.zip --revision REVISION_ID (repeat the flag for several revisions). A separate temporary library receives only the selected parent-closed history and verified attachment dependencies before the existing archive exporter runs. Review ancestors before sharing; they may contain private material. The archive is not encrypted unless explicitly processed with encrypt-backup. Temporary staging consumes additional disk space. The end-to-end smoke test verifies that an unrelated signed branch is excluded and the selected archive imports idempotently.

## v0.44: signed reproducible arithmetic
Use nexus publish-experiment LIB KEY TITLE "12 3 / 2 +" 6 to publish a signed, versioned integer computation. Use nexus reproduce LIB REVISION to recompute the result from the verified revision and object; mismatches produce a JSON report and nonzero exit. Experiments can travel in selected bundles and be reproduced after import. The current verifier handles bounded i64 reverse Polish arithmetic only, not general scientific simulations or factual premises. Signed assertions can still be wrong; the reproduction report distinguishes this.

## v0.45: Android database regression fix
A physical-device screenshot reported "Unable to read local drafts" at startup. The previous SQLite configuration executed a row-returning PRAGMA via execSQL. The new implementation uses rawQuery and consumes the result, with non-destructive database opening and explicit error-class diagnostics. A Robolectric native SQLite regression test exercises creation, search, update, delete and reopening. The mobile UI has improved margins, buttons, empty state, retry and French labels when the system language is French. The original failure is suspected from source inspection, not confirmed by device logcat. Do not uninstall or clear application data to troubleshoot; preserve existing drafts. Device confirmation is still required after installing the updated APK.

## v0.46: native Android workspace redesign
The offline library has a new visual hierarchy, a hero panel, primary/secondary actions, bottom navigation, search from the keyboard, document cards with real excerpts and explicit empty/error states. The editor uses consistent colors and typography. No database migration or fake model/network metrics. French and English labels follow system language. Full engine access still requires the separate loopback server. Visual quality and runtime behavior require device confirmation.

## v0.47: unified web design
The local hub now shares the native Android color system, with a responsive navigation rail, accessible focus states, real document cards, empty states and links to existing tools. No remote fonts, scripts or tracking; existing local routes and security policy remain unchanged. The old V0.14 demo screenshot is not the current workspace. Android remains at APK version 0.46; the Rust/web engine is 0.47.

## v0.48: Field Notes design
The web and Android interfaces adopt a warm editorial design: paper and charcoal surfaces, sage accents, serif headlines, compact document rows and restrained purple accents for AI tools. Both adapt to the system light/dark preference. The web stylesheet is bundled locally, without remote fonts or scripts. Android has a new vector launcher icon and uses the existing draft database without migrations. No new AI capabilities are implied. Automated tests check stylesheet integration and escaped content; physical device visual validation remains outstanding.

## v0.49: reliable mobile editing
The Android editor restores bounded unsaved text and title after activity recreation using Android saved instance state. Back and cancel prompt before discarding changes; imported unsaved text is also protected. Library search is preserved across screen recreation. The existing database schema is unchanged. This is lifecycle recovery, not guaranteed recovery after force-stop or device failure. Export/share continue to use saved drafts only. Robolectric regression coverage includes editor recreation and database lookup.

## v0.50: mobile library backups
Android can export its private unsigned draft library as a versioned JSON file (up to 4 MiB), and restore it through the document picker after explicit confirmation. Restoration validates the complete input, skips identical title/body pairs and inserts new drafts in a single transaction without overwriting existing documents. Backup files are unencrypted and must be stored securely. This is not the signed Rust bundle format. Large libraries beyond the limit require individual export. File picker operations remain synchronous and need physical-device performance tests.

## v0.51: paginated mobile library
Native draft search displays the actual match count with 20 documents per page and previous/next navigation, removing the old inaccessible-results limit of 100. Users can toggle recent-update or alphabetical title order; the query, page and sort survive activity recreation. Database schema unchanged. Native SQLite tests cover page boundaries and sorting. Alphabetical ordering uses SQLite NOCASE, not locale-aware collation.

## v0.52: desktop distribution and web design fix
The desktop launcher runs the same Rust engine and complete local web workspace, without exposing a network listener. Desktop packages for Windows, Linux and macOS are built with PyInstaller and include Python, the engine and local resources. The default is read-only; optional --publish-key uses the existing dedicated key feature. Run the unpacked Nexus executable and keep its associated files together. This is a portable browser-based desktop app, not a signed installer or native GUI. CI self-tests the packaged engine, browser page and phrasebook. Removed stale CSS that overrode Field Notes and specified UTF-8 for cross-platform subprocess output. Optional external models are not bundled.

## v0.53: native iOS client
SwiftUI client for iPhone/iPad (iOS 16+), with local draft creation, editing, search, sorting, deletion and explicit JSON backup import/export compatible with Android's nexus-drafts-v1 format. Writes are atomic; data protection is applied on iOS. Existing drafts are not overwritten by restore. Swift package tests validate persistence and backup merge. XcodeGen creates the Xcode project; CI builds an unsigned simulator app, not an installable signed IPA. The signed Rust engine, AI and peer networking are not embedded in iOS yet. No physical-device tests or App Store release.

## v0.54: cross-platform mobile interchange
Use nexus preview-mobile backup.json to review mobile drafts, then nexus import-mobile LIB KEY backup.json to explicitly sign and publish them using the chosen local identity. The original drafts are unsigned and the new signature belongs to the importer, not the original author. Complete validation precedes writes; repeated imports with the same key are idempotent, though I/O errors can leave partial progress. Use nexus export-mobile LIB output.json REVISION... to export selected ordinary text revisions as unsigned mobile drafts. Export discards signatures, ancestry and sources and never overwrites a file. Android/iOS accept the common 4 MiB draft format; large or binary documents need the signed bundle workflow. Desktop launcher supports optional model and trust configuration. Cross-platform CI now also exercises the Python web and bundle stack on Windows and macOS.

## v0.55: shared cross-platform validation
A common multilingual mobile draft fixture is checked by Rust, Android and Swift. Android rejects embedded NUL in drafts. Windows portable CI selects the .exe explicitly. Android and iOS version metadata is aligned with the engine version. See docs/product-readiness.md for release gates, supported scope and evidence still required; a CI pass alone is not a production certification.

## v0.56: portable bundle durability fix
Windows CI exposed a bad file descriptor while flushing a ZIP opened read-only. The exporter now opens the completed temporary archive with write access before fsync. No-clobber publication remains enforced using a hard link on supported filesystems (e.g. NTFS); unsupported filesystems fail safely. The integration test also verifies that a second export cannot overwrite an existing archive.

## v0.57: first embedded Rust kernel across platforms
The bounded i64 reverse Polish arithmetic verifier now lives in crates/compute and is shared by the Rust CLI, web/desktop and a narrow native mobile ABI. Android builds Rust JNI libraries for ARM64 and x86_64 and exposes a native offline laboratory. iOS links the same kernel into its simulator app and exposes the corresponding SwiftUI laboratory. No Termux or server is needed for this specific calculation. The build workflows verify packaging/linking; native execution on physical devices remains unverified. This is only the arithmetic kernel, not yet the complete signed storage/AI/network engine. Android manual source builds require the NDK/Rust native build step; iOS requires the simulator static library before XcodeGen builds.

## v0.58: signed experiment workspace and API
Signed arithmetic experiment documents now link to a reproduction page. The browser and desktop recompute the signed expression with the shared Rust kernel and show the expected and actual integers, signer, revision and verification scope. GET /api/v1/experiment?id=REVISION and Client.experiment expose the same report. A mismatch is a report, not a factual truth judgment. Invalid documents are rejected. HTTP smoke tests publish and reproduce a real signed experiment on each desktop OS. Mobile APK and iOS simulator versions remain 0.57.

## v0.59: IDE workspace persistence foundation
The new local SQLite workspace stores named projects and unsigned editable documents separately from the signed library. Bounded documents, optimistic version checks, archive/restore, literal search and library scoping are tested. No executable code, credentials or arbitrary filesystem paths are accepted by this module. It is a private local database, not encrypted; trust the device. UI integration follows in the next version.

## v0.60: project IDE on web and desktop
Enable the optional unsigned workspace with --workspace-db PATH (outside the signed library) on the hub, start_local or desktop launcher. Projects supports creation, document search, editing with version conflict protection, a safe Markdown subset preview of saved content, archive/restore and review-before-sign publishing when --publish-key is also enabled. Forms enforce origin and CSRF checks. No arbitrary file browsing, code execution, automatic publishing or remote access. The database is unencrypted, and mobile native clients do not yet share it.

The IDE preview is documented in [docs/ide.md](docs/ide.md). End-to-end HTTP tests cover the project editor, stale writes, archive/restore, escaping and explicit signed publication on Linux, Windows and macOS.

## v0.61: transactional IDE history
Editable documents retain up to 50 saved states, including archive changes. Existing databases migrate by recording their current state. Restoration creates a new version and checks for concurrent changes. Older states are pruned. Local history is unsigned and unencrypted. It does not reconstruct changes made before this upgrade.

## v0.62: visual IDE version history
Browse saved states, review bounded line diffs and restore a version through the local web/desktop editor. End-to-end tests cover escaped diffs, rejected stale restores and successful restoration. No automatic recovery of unsaved edits yet.

## v0.63: selective signed peer exchange over one TLS connection
On a trusted LAN use `nexus serve-selection-tls LIB IP:PORT CA CERT KEY REVISION...` and on a receiving peer `nexus pull-selection-tls LIB IP:PORT SERVER_NAME CA CERT KEY`. The sender constructs a temporary snapshot of the selected signed revisions and all ancestors/attachment dependencies, excluding unrelated branches. All clients authenticated by the configured CA may read that snapshot. The receiver downloads to fresh staging, audits integrity and imports parent-first; repeated imports are idempotent but retransmit the snapshot (no resume yet). Existing TLS identity provisioning remains manual. Ancestors may contain sensitive text; review with plan-exchange before serving. Per-store inventory/byte limits apply, plus temporary disk use; this is not Bluetooth, automatic pairing or Internet relay. Use trusted local directories. Physical multi-device testing remains required.

## v0.64: verifiable assistant quotations
Lexical retrieval now preserves literal UTF-8 source passages and byte offsets instead of normalizing whitespace for excerpts. The assistant displays the signer fingerprint and provides a direct quotation check against the signed object. `quote-evidence LIB REVISION QUOTE`, GET /api/v1/quote and Python Client.quote reproduce literal checks; the web exposes matching context and offset. This does not establish truth, semantic entailment, source independence or human identity. Neural embedding retrieval does not yet expose exact offsets. Query strings remain local; no history is recorded by the hub. Tests exercise actual signed multilingual text, incorrect quotes and HTML escaping.

## v0.65: controlled learning applied to knowledge classification
`python tools/classifier.py --root models approve MODEL_ID --train train.jsonl --test heldout.jsonl` explicitly recomputes a separate evaluation and requires minimum sample count, accuracy, balanced accuracy and improvement over the majority baseline before approving a classifier. `classify TEXT` and the Models workspace use the approved model, validate its content digest and shape, and abstain when vocabulary is insufficient. The report and its SHA-256 are local evidence, not independently attested; a trusted local operator can alter local files. Default thresholds are 100 samples and 0.8 accuracy/balanced accuracy; lower thresholds are experimental. Tests use synthetic data only. Label suggestions never modify signed history, trust, or training sets. No automatic model promotion or general LLM learning.

## v0.66: incremental selective peer exchange
The selective TLS receiver now reuses content-addressed objects and revisions already present in the destination, after verifying their hashes. Only identifiers announced by the peer are considered; fresh staging still receives the complete selected snapshot for audit before import. Each store has a 2 GiB total payload/staging limit, including reused content. The CLI reports counts and payload bytes downloaded versus reused. A second identical exchange transfers no object or revision payload bytes (inventory, TLS and protocol overhead remain). Corrupt local objects fail closed rather than being overwritten. Interrupted fresh staging is still discarded; persistent transfer resumption is not implemented. The protocol remains compatible with v0.63 senders. Loopback tests verify reuse and exclusion of unrelated local objects; physical network tests remain pending.

## v0.67: provenance-aware learning curation
Create explicit JSONL training selections from complete signed text documents, preserving the original revision, author, parent references and sources alongside curator-provided labels and rights declarations. The offline tool builds and re-verifies canonical datasets against the signed library, rejects duplicates and optionally requires trusted authors. It does not verify labels, licensing, consent or factual claims, and never ingests documents automatically. The dataset is not signed. Existing classifier training accepts the resulting JSONL. See [learning provenance](docs/learning-provenance.md). Real-engine tests cover signed source verification, altered text, trust rejection and synthetic training.

## v0.68: resumable selective exchange
Run `nexus resume-selection-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY` with a dedicated private cache directory outside the library. Repeat the exact command after interruption. Fully received hash-verified objects persist; incomplete frames are not published. Reused cache counts and bytes are reported separately. The full selected history is still audited before importing into the destination. Unexpected cache entries, corrupted cached objects or overlapping stores fail closed; use a fresh cache for a different selection. Cache data are unencrypted at rest and retained even after success; remove the dedicated cache manually when no transfer is running and it is no longer needed. A hard process kill may leave an incomplete temporary file, requiring manual cleanup or a fresh cache. Resume is at object/chunk boundaries, not byte-level; no automatic retry or concurrent writers. Unit tests simulate a truncated frame and reconnect; physical mobile testing remains outstanding.

The TLS integration test now interrupts an actual authenticated session after one complete object and a truncated second frame. It verifies that no revision is published, reconnects to the real selection server, checks resumed/downloaded counts and confirms repeated imports transfer no payload. Tests use local sockets, not physical devices.

## v0.69: bounded automatic reconnect
`nexus retry-selection-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY ATTEMPTS` accepts 1–5 total attempts with exponential delays of 1, 2, 4 and 8 seconds. Only tagged transient socket/stream errors trigger retries; certificate/protocol/integrity failures and local storage errors stop immediately. The TLS connection is re-established and completed objects are recovered from the dedicated cache. Audit and import run once after a complete transfer; local import failures are not retried automatically. Reports include attempts and counts for the final successful attempt (not aggregate wire traffic). The cache remains private caller-managed plaintext; this is not a background sync daemon or a mobile integration.

Automatic reconnect integration coverage uses a mutually authenticated TLS peer that truncates the second object on the first connection and completes the selection on the second. The test checks attempts, cached reuse, signed import and exclusion of private revisions. A wrong TLS hostname must fail without retrying. This is loopback integration testing, not a physical-device trial.

## v0.70: signed local peer discovery
Opt-in Rust IPv4 discovery uses a fresh random challenge, a domain-separated Ed25519 signature and an advertised TLS leaf certificate BLAKE3 fingerprint. Run `nexus announce-peer 0.0.0.0:45879 7878 IDENTITY_KEY TLS_CERT` and `nexus discover-peers 255.255.255.255:45879 2` on the same LAN, or use a private unicast IP. Offers are smaller than requests and response rate/scan length are bounded. Discovery proves possession of the announced key, NOT trust, actual TLS certificate possession, human identity or endpoint ownership. Compare both fingerprints through a trusted independent channel before pairing; no automatic connection or trust. The legacy Python discovery remains untrusted. Only IPv4 LANs; no Bluetooth, mobile integration or real LAN validation yet. Unit tests cover replay, altered signature/port/cert and real UDP loopback.

## v0.71: manually approved certificate pinning
The selective TLS client now has `pull-paired-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY ATTEMPTS CERT_FINGERPRINT`. It validates normal mutual TLS and the independently approved BLAKE3 leaf certificate fingerprint before requesting any inventory. Pin mismatch is terminal. No automatic trust enrollment; certificate renewal requires a fresh comparison. See [peer pairing](docs/peer-pairing.md). The TLS integration test uses a real signed discovery responder and checks wrong-pin rejection without payload transfer, followed by valid-pin import. The web Network page documents the new commands.

## v0.72: persistent peer registry
Explicitly approve a peer with `nexus peer-approve DB ID CERT_FINGERPRINT LABEL HOSTNAME` only after independent fingerprint comparison. `peer-list DB` displays known and revoked devices; `peer-revoke DB ID` prevents future managed pulls. `pull-known-peer DB ID CACHE LIB IPv4:PORT CA CERT KEY ATTEMPTS` requires a non-revoked record, private IPv4 endpoint, normal mTLS and the stored certificate fingerprint and hostname. SQLite transactions prevent duplicate identities/certificates and silent re-enrollment. Registry must be private, outside shared libraries/caches. Revocation applies to new managed invocations, not active sessions or legacy unmanaged commands; no certificate authority revocation. Certificate rotation requires a future explicit workflow. Device trust is distinct from document author trust. Tests cover persistent approval, revoked and duplicate records and invalid endpoints.

## v0.73: incoming managed peer access
`serve-known-peers DB LIB IP:PORT CA CERT KEY REVISION...` performs normal mutual TLS then checks the client leaf pin against a local allow-list before any inventory is served. Reloads approvals and revocations per new connection; existing connections are not forcibly disconnected. `certificate-fingerprint TLS_CERT` prints the BLAKE3 pin for independent comparison. New registry files use mode 0600 on Unix; Windows relies on directory ACLs. Keep separate incoming/outgoing registries outside shared libraries. The TLS smoke test covers an unknown CA-authorized client, explicit approval, successful signed exchange, incoming revocation and outgoing revocation. No automatic CA revocation or protection for legacy unmanaged commands.

## v0.74: shared native LAN discovery
Desktop and embedded mobile Rust now share crates/discovery. Android and iOS have opt-in native screens for discovery at a known private IPv4 UDP endpoint. Scan runs off the UI thread, has a two-second receive window and verifies fresh signed replies in Rust. Displays full identity and certificate fingerprints, never automatically approves or connects. Mobile uses unicast only (no multicast entitlement, broadcast, Bluetooth or Wi-Fi Direct). iOS local network permission is declared. Native knowledge exchange and persistent mobile approval are not yet integrated. CI checks shared protocol and invalid ABI input and builds Android/iOS; physical device networking still requires validation.

## v0.75: visual peer registry
Run the web or desktop launcher with --peer-registry PATH to an existing private registry outside the signed library. The Network workspace displays approved/revoked counts, labels, hostnames and complete fingerprints. Reloading reflects CLI changes. This is a read-only view, not live telemetry, automatic pairing or a remote management API. No browser-provided filesystem paths are accepted. Integration tests check escaped labels and revocation refresh on all desktop platforms. Mobile clients remain at 0.74.

Android discovery build correction: the NDK clang and llvm-ar are now explicitly provided to C build scripts as well as the Rust linker, allowing BLAKE3 to cross-compile for each APK ABI. The Android workflow is rerun to verify this correction.

## v0.76: portable signed text
The original signed revision format is shared by desktop and embedded Rust. `export-signed-text LIB ID FILE` creates a bounded portable JSON capsule with original signed revision and exact text; `inspect-signed-text FILE` verifies the signature, revision ID and content hash. It never claims to verify absent ancestry or factual truth. Ordinary UTF-8 text only, 128 KiB text / 512 KiB capsule, no attachment manifests or experiment/system documents. Exports are no-clobber and outside the library. Mobile ABI exposes the same verifier; full mobile history sync is still pending.

## v0.77: signed application update foundation
A dedicated release signature domain binds platform, version, artifact name, size and BLAKE3 hash. CLI signs manifests, checks trusted signer and numeric version, and verifies package bytes before manual installation. Mobile ABI checks the same signed metadata offline. No official signing key, automatic download or installation, or signed production release is configured. See docs/updates.md.

## v0.78: mobile signed text and update screens
Android and iOS import and verify a portable signed text capsule using the original Rust signature format, with explicit confirmation before replacing one local saved capsule. The saved capsule is reverified on reading; ordinary drafts are unchanged. This is one saved capsule, not full signed library synchronization. Mobile Settings/Tools update screens verify pasted release metadata with an independently supplied signer fingerprint and show the installed version and official GitHub Releases link. No package installation or metadata-only trust in downloaded binaries. Mobile versions aligned to 0.78.0; debug APK and simulator only until production signing is provisioned.

The v0.78 web/desktop Updates page verifies a manually supplied manifest using the same CLI verifier; it requires same-origin POST and CSRF token. The official releases link is manual. New integration tests exercise signed package bytes, incorrect signer/platform, downgrade detection, original signed text capsule tamper rejection and the HTTP update form. No release has been published or production key configured by these tests.

## v0.79: shared immutable mobile capsule store
A shared Rust store retains up to 128 signed text capsules, addressed by original revision ID, with verified reads, no-clobber writes and duplicate suppression. The legacy single capsule is migrated idempotently and retained. App-private root supplied only by trusted native code. No encryption, full ancestry verification or concurrent writers; a corrupted capsule blocks listing rather than being hidden. Tests cover migration, reopen, deduplication and tamper rejection. Native UI integration follows.

## v0.80: native multi-document signed libraries
Android/iOS show the shared immutable capsule library, title search, confirmed no-clobber import and reverified reads. Up to 128 signed text capsules (512 KiB each); the v0.78 single capsule migrates without deletion. The previous drafts and signed release checks remain separate. Mobile app versions advance to 0.80.0. No full graph sync, attachment support, export of the entire mobile library, encryption or automatic app installation yet. Physical device validation is pending.

Regression coverage: update smoke tests derive the next version from the actual engine version, rather than hard-coding a future release. The mobile C ABI test verifies legacy migration, repeated import, reopen, invalid identifiers and tamper rejection against the shared signed library.

## v0.81: portable signed text batches
Export selected ordinary signed texts plus all ancestors with `export-text-bundle LIB FILE ID...`; inspect a batch with `inspect-text-bundle FILE`; import a complete ancestry batch into desktop signed history using `import-text-bundle LIB FILE`. Original signatures and object IDs remain unchanged. Shared mobile storage supports validated batch import and export, deduplication and missing-parent reporting. Batch limit 1 MiB / 128 documents, no attachments, no encryption. Invalid content is rejected before writes; disk failures may leave valid partial progress. Mobile accepts incomplete ancestry but reports missing parents; desktop requires complete ancestry in the batch. Not live peer synchronization.

## v0.82: mobile signed batch exchange
Android SAF and iOS Files import a portable signed text batch with confirmation, and export the entire signed capsule collection when it fits 1 MiB or export one selected document as a batch. Existing documents remain unchanged; no silent overwrite. Mobile batch import reports missing parents within the batch. Android/iOS versions 0.82.0. Exported batches are plaintext, not encrypted backups. This is file-based exchange via OS tools, not a live peer transfer. No automatic update installation.

Batch regression tests use real signed parent/child history, exclude an unrelated private revision, check idempotent desktop roundtrip, reject missing ancestors for desktop import and detect tampering. The mobile ABI regression additionally roundtrips a batch into an independent local store.

## v0.83: direct one-shot signed batch reception
`serve-text-bundle FILE PRIVATE_IP:PORT CA CERT KEY CLIENT_PIN` serves one explicitly selected 1 MiB signed text batch over mutual TLS; `receive-text-bundle PROFILE SERVER_PIN OUT` receives and verifies it before saving, without overwriting. Both certificate pins must be approved independently, in addition to normal CA/hostname checks. Private IPv4 only, no directory access or automatic pairing. The mobile Rust ABI supports receive-and-import, with signature validation and duplicate suppression. A profile contains a client private key: handle privately, never commit or share it publicly. Session waits for one connection; socket timeouts are per operation. No live automatic sync or mobile serving yet.

## v0.84: native direct signed batch reception
Android/iOS offer explicit local reception via a private TLS profile, independently verified server pin and foreground confirmation. The receiver imports verified signed capsules without replacing existing documents; networking runs off the UI thread. A desktop server serves exactly one selected batch to an approved client certificate. No automatic pairing or mobile sending; manual certificate provisioning and physical-device testing remain required. See docs/mobile-exchange.md. Version 0.84.0 on all platforms; update checking retained.

The direct transfer protocol now bounds connection acceptance (120 s) and TLS/session I/O (30 s), and has integration regressions for wrong pins, wrong hostname, successful signed exchange and truncated response. The server does not remain running after the one-shot session.

## v0.85: profile-backed native sender
A private sender profile contains an explicit local IPv4 bind, CA PEM, server certificate PEM and server private key PEM. The independently approved receiver certificate pin is supplied separately. The mobile bridge can serve a selected signed document (or explicitly selected entire collection) using the existing one-shot mutual TLS protocol. Desktop command `serve-profile-bundle FILE PROFILE CLIENT_PIN` exercises the same sender path. A completed write is not proof of import on the receiving device. No new protocol or automatic trust. Existing deadlines and 1 MiB limit apply. UI integration follows.

## v0.86: bidirectional native mobile sharing
Android and iOS can explicitly serve a selected signed document to an independently approved receiver using the existing pinned mutual TLS protocol. Native screen loads a private sender profile, confirms receiver pin and runs the bounded session off the UI thread. No automatic exposure of the library, persistent listener or receiver import acknowledgment. Mobile and desktop versions aligned to 0.86.0, signed update checker retained. Full graph sync and physical trials remain pending.

## v0.87: verified mobile full-text memory
Mobile search now retrieves signed text and titles with case/accent normalization, all-term matching and title-weighted ranking. Every candidate is verified before searching. Local ancestry inspection traverses verified stored parent revisions, distinguishes missing from corrupted data and reports completeness. Native controls expose both functions. This is lexical retrieval, not neural semantic search or factual verification. Tests cover multilingual search and missing ancestors.

## v0.88: shared authenticated encrypted backups
Desktop backup operations now use the shared original NEXBAK01 encryption implementation (Argon2id 64 MiB/3 passes, XChaCha20-Poly1305). Mobile ABI encrypts a signed text bundle into a JSON wrapper containing the hex-encoded authenticated envelope and restores it only after successful authentication and signature checks. Passphrase 12–1024 UTF-8 bytes, 1 MiB plaintext batch limit. No replacement of existing knowledge. Serialized native operations fail busy rather than racing. This protects portable backup files, not the active library or all native memory. No recovery for lost passwords. Native UI follows.

## v0.89: encrypted backup screens
Android and iOS can export and restore authenticated encrypted signed text batches through OS file pickers. Explicit passphrase confirmation on export, password fields, background worker for KDF, and no overwrite on restore. Whole collection must fit the 1 MiB plaintext batch limit. This is not an encrypted filesystem, full device backup, or lost-password recovery. The update verifier remains available. Versions aligned to 0.89.0.

## v0.90: verified release downloader
The explicit desktop CLI helper tools/download_update.py downloads only an independently approved newer signed release from the repository's GitHub Releases URL, restricts redirects, bounds transfer size, verifies the exact bytes using the engine and publishes without replacement. It never runs an installer. Regression tests inject network responses and check real signature/hash enforcement. No official release credentials or actual release assets are created by this feature. See docs/updates.md.

The shared backup refactor exports the exact envelope byte limit for the desktop file wrapper. A native ABI regression now covers encrypted export, wrong-passphrase rejection, no destination writes on authentication failure, successful restore and verified search/ancestry. Product readiness documentation records the implemented mobile subset and remaining physical, security and release gates.

## v0.91: native downloaded package verification
Shared streaming signed package verifier for desktop, Android and iOS. Select a file, validate newer release, size, basename and BLAKE3 after signature verification. Android verifies a temporary private APK copy and removes it. iOS reads the selected file under its security scope. No automatic installation or platform package signature validation by NEXUS. Versions aligned to 0.91.0.

## v0.92: native authoring foundation and evidence retrieval
Shared Rust author module creates a random Ed25519 author key encrypted with the existing Argon2id/XChaCha20-Poly1305 envelope, with an author-specific plaintext domain. No overwrite. Explicit passphrase required for signing; signed text may reference a complete local parent chain. Mobile bridge exposes creation, fingerprint and publication; private key is separate from TLS/release keys. Evidence retrieval returns up to eight verbatim signed passages with original UTF-8 byte offsets and matched-term counts. No generative model, factual certification or automated publication. Tests cover wrong passwords, no replacement, revision ancestry and exact multilingual excerpts. Native controls follow.

## v0.93: native author and evidence workspaces
Android/iOS expose explicit encrypted author identity creation, local signed document and child revision publishing, and verbatim evidence search with revision identifiers and offsets. Password fields and background workers for expensive operations. No automatic publication or model generation. Lost author passwords cannot be recovered; author key backup/rotation and OS keystore integration remain pending. Versions aligned to 0.93.0.

## v0.94: authenticated transfer receipt
New NEXBND02 receive mode sends a TLS-authenticated receipt bound to the exact batch BLAKE3 hash only after the receiving save callback succeeds. The sender reports a peer's acknowledgment, not independent proof of storage or factual truth. Missing receipt is distinct from failed import; no automatic resend. Updated servers still accept legacy NEXBND01 clients without receipts; updated mobile receivers require a v0.94 server. CLI serve-confirmed-bundle FILE PROFILE CLIENT_PIN and receive-confirmed-bundle PROFILE SERVER_PIN OUT exercise the new path; desktop receipt confirms file saving, not import into history. Linux integration checks successful save and refusal of an existing output. Versions aligned to 0.94.0.

## v0.95: simplified private pairing
Offline PC helper tools/pair_devices.py creates distinct short-lived server and client profiles with a dedicated CA, IP SAN and separate public fingerprints, without overwriting existing profiles. The generated private keys must be distributed privately. Real loopback TLS test uses the generated profiles and a confirmed save. No embedded certificate generation or QR scanner yet. See docs/mobile-exchange.md.

## v0.96: exact portable scientific laboratory
Shared Rust calculation kernel supports exact reduced fractions, linear equations, GCD/LCM, mean/median/min/max and polynomial evaluation with checked i128 intermediates and i64 inputs. CLI `nexus scientific 'fraction 1 3 1 6 +'`; native Android/iOS laboratory screens use the same engine. Invalid operands, zero divisors, overflows and oversized requests fail closed. Not a general CAS, floating-point simulator or formal proof system. Tests on every PC CI platform. Versions aligned to 0.96.0.

## v0.97: offline mobile learning candidate
Shared supervised text classification trains an ephemeral smoothed Naive Bayes candidate on explicitly labeled verified local capsules, with separate test IDs, normalized duplicate rejection, bounded vocabulary, per-example predictions, accuracy/balanced accuracy and majority baseline. No automated model activation. Suggestions require minimum test gates. CLI evaluates a portable bundle and plan; mobile ABI uses the same engine. This is not a neural model or generative AI, and small synthetic tests do not certify real-world accuracy. See docs/mobile-learning.md.

## v0.98: native learning evaluation and V1 scope ledger
Android/iOS explicitly select a JSON learning plan and display training/test counts, accuracy, balanced accuracy, baseline, minimum gates and optional candidate suggestion. No model activation or automatic upload. Mobile versions aligned with desktop at 0.98.0. See docs/v1-roadmap.md for the 17 workstreams and release blockers. This version number is not a completion percentage or V1 release certification.

Web/desktop scientific laboratory now exposes the exact shared calculator. Bounded rejected POST body draining preserves access controls while reducing premature TCP resets, especially on Windows. No rejected request is parsed or executed; the drain is capped at 64 KiB and one second. Regression coverage checks both exact scientific results and invalid expressions.

Android test dependency fix: Robolectric now explicitly uses the canonical Maven Central HTTPS repository (repo.maven.apache.org) after repeated HTTP 429 failures on repo1.maven.org. Tests remain mandatory. A larger synthetic learning fixture additionally exercises the suggestion threshold and abstention; no production accuracy is inferred.

## v0.99: verified branch export and native vector retrieval
Mobile text libraries can export a selected revision with all its verified local ancestors, excluding unrelated documents. Complete ancestry and the existing 1 MiB/128-capsule limit are mandatory; no automatic inclusion of missing data. Android/iOS expose a separate explicit plaintext branch export confirmation. Native optional binary TF-IDF cosine search supports partial matches and returns up to 20 ranked signed documents with bounded vocabulary; every input document is reverified. This is lexical vector retrieval, not neural semantic inference. Unit tests cover partial matches, unrelated document exclusion, independent import and missing ancestors. Version 0.99.0 is not a release certification.

Desktop CI now packages self-tested portable builds as Windows ZIP or Linux/macOS TAR.GZ (preserving internal relative symlinks and executable modes on Unix) and records artifact byte count, SHA-256, source commit, platform and version in a separate unsigned JSON evidence file. Existing raw CI artifacts are retained. These are portable development candidates, not signed installers, an official release, or reproducible-build proof. Tests cover archive contents, integrity records, no overwrite and escaping symlink rejection.

V0.99 identity recovery: mobile export of the original authenticated encrypted author envelope and restoration into an empty identity slot using the original passphrase and independently recorded full fingerprint. Recovery preserves the signing identity without exporting plaintext key material. No overwrite or password reset. See docs/author-recovery.md. Unit tests cover successful signing after restoration, wrong passwords/pins and altered envelopes.

### Direct complete branch sharing
The 0.99 mobile clients can explicitly serve a complete verified text branch, rather than only a single revision. The existing branch exporter excludes unrelated revisions, requires complete local ancestry and enforces the 1 MiB batch limit before binding the one-shot TLS server. Same mutual TLS pins and authenticated save receipt. UI warns that all ancestors are included. This is selected branch transfer, not continuous synchronization.
