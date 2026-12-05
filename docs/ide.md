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

Concurrent edits use version checks; a stale form returns HTTP 409 and shows the rejected text to copy. The workspace accepts no arbitrary filesystem paths from browser forms. It does not execute code, and Markdown preview does not render active HTML or links. It is not a full Markdown parser. The loopback service is not intended for network exposure or untrusted local devices. The database is not encrypted. Back it up only while closed. Limit: 100 projects, 2000 documents, 128 KiB per document. Native iOS/Android project integration is still pending.

## Saved versions (0.62)
Open Version history from an existing document. Select a retained version to compare it to the current state; Restore this version creates a new version, not an overwrite of the history. Up to 50 saved states are retained. Very large diffs show previous content instead. Earlier text remains in history, so this feature is not a secure deletion mechanism.
