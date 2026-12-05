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

This utility is source-tree CLI tooling, not yet part of the packaged desktop UI. It does not back up the signed library, keys, models, or unsaved edits. Active SQLite databases are unencrypted. Private temporary plaintext snapshots may remain after a process crash, and deletion is not secure erasure; use trusted directories on an encrypted disk and appropriate OS permissions. Directory fsync/power-loss durability and hostile local filesystem races are not guaranteed. Unit tests exercise actual SQLite and mock the interactive process boundary; Rust encryption has its own tests. Real interactive restore acceptance remains required.
