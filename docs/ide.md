# NEXUS IDE preview

Start the local web workspace with:

```sh
python tools/start_local.py --workspace-db ~/.nexus/ide.db
```

Or unpack the desktop package and run `Nexus.exe --workspace-db "%USERPROFILE%\.nexus\ide.db"` in Windows Command Prompt. On Linux/macOS run the executable with a suitable local database path. The existing signed library remains separate.

1. Open Projects and create a project.
2. Create a document and write plain text or Markdown headings, bullet lines and fenced code.
3. Save to persist and render the preview. Unsaved edits are not recovered automatically.
4. Search the project, archive a document or restore it.
5. If the launcher also has an explicitly configured dedicated raw signing key, use Review and sign saved document to open the publication form. Verify the contents before signing. This creates a separate signed revision, not a modification of the editable draft.

Concurrent edits use version checks; a stale form returns HTTP 409 and shows the rejected text to copy. The workspace accepts no arbitrary filesystem paths from browser forms. It does not execute code, and Markdown preview does not render active HTML or links. It is not a full Markdown parser. The loopback service is not intended for network exposure or untrusted local devices. The database is not encrypted. For consistent encrypted snapshots, use the workspace backup utility below. Limit: 100 projects, 2000 documents, 128 KiB per document. Native iOS/Android project integration is still pending.

## Saved versions (0.62)
Open Version history from an existing document. Select a retained version to compare it to the current state; Restore this version creates a new version, not an overwrite of the history. Up to 50 saved states are retained. Very large diffs show previous content instead. Earlier text remains in history, so this feature is not a secure deletion mechanism.


## Encrypted workspace recovery
Run these commands from the repository with a trusted compiled NEXUS engine (use nexus.exe on Windows):

    python tools/workspace_backup.py create --binary target/release/nexus --library ~/.nexus/library --workspace-db ~/.nexus/ide.db --backup ~/nexus-workspace.nxb
    python tools/workspace_backup.py restore --binary target/release/nexus --library ~/.nexus/library --workspace-db ~/.nexus/recovered.db --backup ~/nexus-workspace.nxb

The SQLite online backup API captures committed project, document and history data, including committed WAL pages. The existing Rust Argon2id/XChaCha20-Poly1305 engine prompts on the terminal and authenticates/encrypts the snapshot (64 MiB limit); no password is passed in arguments or environment variables. Recovery checks SQLite integrity, foreign keys, expected schema, current revision and original library scope before publishing a new database without overwrite. Destination parent directories must exist and support hard links. Use the same library path; relocation is not supported. Stop any process using the intended recovery destination, and choose a new filename. Keep an independent copy and rehearse recovery before relying on it.

This utility is available from the source-tree CLI and the packaged desktop terminal launcher; graphical maintenance is not implemented. It does not back up the signed library, keys, models, or unsaved edits. Active SQLite databases are unencrypted. Private temporary plaintext snapshots may remain after a process crash, and deletion is not secure erasure; use trusted directories on an encrypted disk and appropriate OS permissions. Directory fsync/power-loss durability and hostile local filesystem races are not guaranteed. Unit tests exercise actual SQLite and mock the interactive process boundary; Rust encryption has its own tests. Real interactive restore acceptance remains required.


### Verify before relying on a backup
From a terminal, check the passphrase, authenticated envelope, schema and history without creating a recovered database:

    python tools/workspace_backup.py verify --binary target/release/nexus --library ~/.nexus/library --backup ~/nexus-workspace.nxb

The archive parent directory must be writable for private temporary plaintext. Use encrypted storage. The original archive remains unchanged.

### Packaged Desktop maintenance
Open a terminal in the extracted portable distribution. On Windows use Nexus.exe; on Linux/macOS use ./Nexus. Examples (adjust paths to your actual library and workspace):

    Nexus.exe --workspace-backup create --workspace-db workspace.db --library library --backup-file workspace.nxb
    Nexus.exe --workspace-backup verify --library library --backup-file workspace.nxb
    Nexus.exe --workspace-backup restore --workspace-db recovered.db --library library --backup-file workspace.nxb

These commands do not start the web server or browser. Password prompts are handled by the bundled Rust engine on the terminal, not by HTTP forms. A restore always requires a new database filename. The desktop package self-test exercises real SQLite snapshot/history recovery; interactive crypto acceptance on physical hardware remains outstanding.


### Workspace storage safety
The local database is now marked with SQLite application ID NXSW and schema version 1. Existing recognized unmarked workspaces are adopted in a transaction; unknown applications, versions and schema objects are rejected instead of silently modified. A recognized unmarked legacy workspace missing the history table can still be migrated. A marked database missing that table is rejected; recover from a verified backup.

On POSIX, the database and existing SQLite sidecars must be regular files owned by the running user, without group/other permissions. For an existing private workspace that you own, correct overly broad permissions with chmod 600 on the database and any genuine sidecars while the application is closed. On Windows use a private user directory with appropriate ACLs; POSIX checks are not a Windows ACL audit. NEXUS uses full SQLite synchronous commits, disables trusted-schema execution and keeps temporary SQL data in memory. Existing connections no longer recreate a deleted database. A regression test exercises abrupt child-process exit during a transaction and checks committed content and history. This does not establish physical power-loss durability, adversarial filesystem race resistance or encryption at rest. The active database remains plaintext; use OS disk encryption pending an audited encrypted storage migration.


### Stronger workspace and recovery validation
Every workspace transaction checks the known SQLite schema definitions, format markers and library association before operating. Known legacy databases created by NEXUS can still migrate; differently formatted or customized schemas are deliberately rejected, even when table names match. SQLite internal reserved objects are excluded using a literal underscore prefix, not a wildcard. The backup verifier also checks record bounds, ID formats, text size and type, valid archived flags and revision ranges/retention. These checks detect malformed workspaces; they do not authenticate an active plaintext database or replace encryption, OS access control or an independent audit.


## Experimental encrypted workspace vault (opt-in)
From a terminal in the portable distribution:

    Nexus.exe --create-vault --workspace-vault workspace.nxv --library library
    Nexus.exe --create-vault --workspace-vault migrated.nxv --workspace-db workspace.db --library library
    Nexus.exe --workspace-vault migrated.nxv --library library

Use ./Nexus on Linux/macOS. Creation never overwrites a vault or modifies the source database. Migration requires an already recognized current workspace and a standalone rollback-mode snapshot (unsupported WAL-header snapshots fail closed; close the source first). The same library path is required. The existing Argon2id/XChaCha20-Poly1305 engine receives bounded binary input over a private subprocess pipe, not command arguments, environment or HTTP. SQLite opens the decrypted snapshot in memory; successful mutations atomically replace the encrypted file, and failed encryption/publication preserves the previous version. No plaintext SQLite file is created by this mode. The signed library, models, keys and other client data remain outside this vault.

This is experimental, not a SQLCipher page-level backend. Whole-database decrypt/encrypt (64 MiB bound) on each operation is costly. One cooperating process/transaction at a time; a crash may leave a .lock file. Only remove that lock manually after confirming no process is using the vault. Use trusted directories, an independently trusted engine, OS disk encryption and backups. Python cannot reliably zeroize passphrases or plaintext; swap, crash dumps, privileged processes and rollback of old authenticated ciphertext are outside the threat model. No guarantee of power-loss durability or secure erasure. The source database remains plaintext after migration. Unit tests mock the crypto process boundary; real crypto and packaged acceptance still need verification. This mode is not yet offered on mobile or in the source web launcher.


### Verify and change vault passphrase safely
Use the packaged terminal launcher with an existing vault:

    Nexus.exe --workspace-vault private.nxv --rekey-vault-to rotated.nxv --library library

Enter the original passphrase and confirm a different new passphrase. The new encrypted file is verified by decrypting it in memory before no-overwrite publication. The original file and old passphrase remain valid; this is a migration to a new vault, not revocation of old copies. Switch to the new path only after checking recovery. Never delete your only verified backup. Shared record and schema checks now apply to both backup recovery and vault access, and foreign keys are explicitly enabled after deserialization. CI runs the real Rust pipe protocol on Linux, Windows and macOS with non-secret fixtures; this does not substitute for physical or interactive acceptance.


### Desktop private workspace session locking
Opening an existing vault in the Desktop launcher starts a five-minute workspace inactivity timer (override with --vault-idle-minutes 1 through 60). The timer resets after successful workspace transactions, not mouse movements or unrelated browsing. Active transactions finish before locking. A generation check prevents a cancelled timer from locking a renewed session. The workspace also has a Lock private workspace button protected by the existing same-origin POST and CSRF checks. Locking clears the retained mutable password buffer on a best-effort basis and prevents new reads or writes through that session. To unlock, stop the old launcher and restart it from the terminal; no password is entered into the browser. Closing the server locks the session as well.

Locking does not erase already displayed pages, clipboard contents, unsaved form fields, Python/OS memory copies, or other independently opened vault sessions. Save changes before locking; the timer may expire while editing. The local web service is not an authenticated multi-user service. A trusted user/device and an independent encrypted backup remain required.


### Rejected edits after session lock
If a same-origin, CSRF-validated Save request arrives after the vault locks, the server returns HTTP 423 and displays only the submitted title and text in escaped, read-only fields. Nothing is saved and no previously stored data is read. Copy the rejected text before restarting NEXUS; it is not an automatic draft backup. This response uses Cache-Control: no-store, but the browser may still retain a displayed page or form data in memory. The real-engine vault smoke test now checks manual locking, rejection of foreign-origin and invalid-CSRF lock attempts, locked reads/history, escaped rejected edits, and unchanged ciphertext on all three desktop CI systems.
