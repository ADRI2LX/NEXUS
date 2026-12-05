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


## iOS device recovery copy (experimental)
The iOS Library screen now offers an explicit encrypted device-local draft copy and a confirmation-based merge restore. CryptoKit AES-256-GCM uses a fresh random nonce and authenticates the format marker. The symmetric key is stored in the app's Keychain as a non-synchronizing generic password with WhenUnlockedThisDeviceOnly accessibility. It is not a Secure Enclave key: the app can retrieve key bytes while the device is unlocked. A missing key for an existing copy is rejected, not regenerated. The encrypted copy is limited to 4 MiB of draft JSON, atomically written with complete file protection, in a directory excluded from system backups. Existing active drafts are not overwritten on merge. No key is exported.

The active draft file still uses the existing OS file protection, not this application-level encryption. The signed library is not covered. Device loss, key loss, app removal or OS failure may make the copy inaccessible; use independent portable backups. Unit tests exercise CryptoKit with generated test keys on macOS, and CI compiles the iOS application for the simulator. Keychain availability, actual device-lock behavior, file protection and restoration on physical iOS hardware remain acceptance requirements.


## iOS active draft encryption (experimental opt-in)
The Library screen can migrate the existing unsigned draft library to a separate authenticated AES-256-GCM file with a distinct device-only, when-unlocked Keychain secret. The full JSON library (up to 40 MiB), including stable UUIDs and timestamps, is encrypted before writing. Creation uses a no-overwrite link from a verified ciphertext staging file; subsequent commits use atomic replacement with new file protection metadata and an optimistic ciphertext revision check. The ciphertext is excluded from system backup. Restart selects encrypted storage if the encrypted file exists or the local preference is set. Failure to open it does not fall back to the original plaintext library. Existing plaintext windows reject writes once the new file exists.

The original plaintext file is deliberately retained; migration does not constitute secure erasure. Portable JSON export remains unencrypted with an explicit warning. Signed knowledge, other settings and Android active drafts are not covered. The unlocked draft model remains in app memory, and a device lock does not by itself purge visible text. The design uses whole-library encryption, not an encrypted database engine, and assumes a trusted app container and cooperating in-process writers. Physical device testing, memory/background protection, performance benchmarks and independently verified disaster recovery remain required. Tests on macOS inject CryptoKit test keys and check preservation, conflicts, tampering and failed migration; they do not test Keychain hardware or file protection on iOS.


## Android active draft encryption (experimental opt-in)
The Library care screen can migrate saved unsigned drafts into a separate AES-256-GCM authenticated file (4 MiB encoded limit) with a distinct app-scoped Android Keystore key. IDs, timestamps, titles and bodies are preserved. Active operations (save, search, paging, delete, portable export and merge restore) select the encrypted backend after migration; every operation checks the marker and ciphertext/AtomicFile sidecars. A missing key, corrupted or missing ciphertext after activation fails closed rather than reading the legacy SQLite file. The original database remains unchanged after migration. No plaintext temporary database is created. Search and sorting are performed in memory and approximate the previous SQLite ASCII case-insensitive behavior.

The implementation is whole-library encryption, not SQLCipher. It assumes cooperating single-process app access and currently uses bounded synchronous cryptography for ordinary draft operations; latency needs physical-device benchmarking. The original SQLite file, browser/editor saved-state, exported backups and signed knowledge are outside this protection. No biometric or hardware-backed key guarantee. Portable backup is still required; uninstall, key loss or device loss may make ciphertext inaccessible. The new Robolectric tests use injected JCE keys to exercise migration, routing, persistence and corruption rejection; actual Keystore and device recovery remain physical acceptance requirements.

### Android active draft regression hardening
The authenticated v2 active draft payload retains a high-water ID counter even when every document is removed. Existing v1 encrypted files remain readable and upgrade on the next successful write; IDs deleted before that upgrade cannot be reconstructed. The editor checks the original title and body before saving or deleting, rejecting stale edits without discarding text still present on screen. This detects changed content, not every intermediate edit that returns to identical content. Legacy SQLite retains its existing ID allocation behavior. Migration now bounds the accumulated UTF-8 payload before encoding and compares every restored row (ID, timestamp, title and body), not just the count. These checks are for cooperating app processes; they do not prevent rollback of an older authenticated file or provide a forensic erasure guarantee.


## Mobile screen and temporary editor privacy
Android applies FLAG_SECURE to the native library, local web activity and native AlertDialog windows; this requests OS screenshot and nonsecure-display protection, including task-switcher previews. Automatic view state saving is disabled on the native form hierarchy. The app's explicit draft/editor/query/export recreation state is serialized into a bounded authenticated encrypted bundle using a distinct Android Keystore AES key. If encryption or restoration fails, no plaintext fallback is written; a warning explains that temporary edits may be lost, while saved documents remain intact. Older plaintext activity bundles are not restored. Tests inject ordinary JCE keys and exercise Unicode round trips, tampering, wrong keys and bounds; real Android Keystore and screen capture require device tests.

On iOS, scene deactivation/background notifications install a native opaque view over each visible app window and activation removes it. This preserves unsaved in-memory text and covers presented sheets in those windows. This is a best-effort task-switcher privacy measure, not a guarantee against screenshots, active screen recording, new windows created while inactive, privileged capture, memory inspection or system keyboard/clipboard behavior. It does not authenticate on return. Android encrypted recreation state is also not an automatic portable backup or a guarantee of unsaved edit survival. Explicit save and independent backups remain required.

### Android recreation regression tests
The activity lifecycle regression uses an instance-local injected JCE test key to create and reopen the authenticated saved bundle. Production continues to use Android Keystore. Tests assert the absence of direct title/body and view hierarchy state, successful recreation, FLAG_SECURE, and rejection of legacy plaintext or a wrong key. The old plaintext fixture is deliberately not accepted. No device Keystore behavior is inferred from this test.

## Optional iOS local interface authentication
The Library settings can enable a device-owner authentication gate using LocalAuthentication (Face ID, Touch ID or device passcode). The preference is local; each scene begins locked on launch and locks when it enters the background. An opaque window shield remains until a successful system authentication; a failed/cancelled request never authorizes a scene. Backgrounding invalidates pending contexts and request tokens. The privacy shield still covers inactive scenes even when authentication is disabled. A user with access to an unlocked interface can disable the optional preference. NEXUS does not collect biometric data.

This is an interface gate, not cryptographic authorization of Keychain operations. Existing in-memory editor text is retained, and the UI overlay is a best-effort measure rather than a guarantee against all transient rendering, screenshot capture, privileged access or OS views. Actual Face ID/Touch ID/passcode, scene transitions, accessibility and multiwindow behavior require physical acceptance. The pure state-machine tests verify independent scenes, failed/stale callbacks and preference changes; they do not simulate biometrics.
