# Security and limitations

NEXUS is an experimental prototype. Do not deploy it for confidential or safety-critical data.

- Keep private signing keys outside shared stores; raw keys are not encrypted.
- Public TCP transport is unauthenticated and unencrypted. Bind to loopback or an isolated trusted network only.
- Revision signatures validate keys and integrity, not human identity, factual truth or content safety.
- Locally controlled trust policies are not a global reputation network.
- Object directories must be controlled by trusted local users; concurrent hostile filesystem mutation is not supported.
- Web reader binds to loopback, escapes untrusted content, and is read-only; not a multi-tenant server.
- Wasm verification limits memory and fuel and supplies no host functions. It still requires audit and external isolation before running untrusted production workloads.
- Local model integration is optional; generated output is explicitly unverified. No automatic actions or training.
- Report vulnerabilities privately to the repository owner before public disclosure if they expose real users.

- v0.8 adds mutual TLS on separate serve-tls/pull-tls commands. It authenticates certificates and encrypts traffic, but access control remains at store granularity, revocation is external, and the legacy public transport remains plaintext.


## Android device recovery copy (experimental)
The native Library care screen provides an explicit device-local draft recovery copy and merge restore. Android Keystore generates a non-exportable app-scoped AES-256 key; AES-GCM uses a fresh provider-generated nonce and authenticated format marker. The bounded 4 MiB draft JSON is encrypted before AtomicFile publication under noBackupFilesDir. A missing key never silently replaces an existing copy. The UI requires explicit confirmation before replacing the previous recovery copy; restore uses the existing transactional deduplication and does not overwrite active drafts. No secret key is included in a portable export.

This is an additional local recovery mechanism, not active database encryption, biometric authorization, guaranteed hardware-backed key storage, or disaster recovery. App removal, key invalidation, device loss or storage failure may destroy access. Keep independent portable backups. A process running with app privileges may use the key; plaintext drafts remain in the active SQLite database. The JVM tests use ordinary JCE keys and check authenticated encryption, random nonces, invalid sizes and tampering; actual Android Keystore and filesystem behavior require physical-device acceptance.
