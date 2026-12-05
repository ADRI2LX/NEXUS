# Portable signed text exchange
On desktop, export selected signed text and its ancestors:
```sh
nexus export-text-bundle LIBRARY selection.json REVISION_ID
nexus inspect-text-bundle selection.json
```
Copy the JSON file to the phone using a trusted file transfer method. In Android choose Import signed batch; in iOS choose Importer un texte ou un lot signé. Confirm import. Each signature and content hash is verified. Existing documents are not overwritten. A mobile batch may lack ancestors, reported separately; missing-parent count describes the batch, not the full device library.
Export all mobile signed documents if they fit 1 MiB, or export an individual document. Copy the JSON back to desktop:
```sh
nexus import-text-bundle LIBRARY selection.json
```
Desktop import requires a complete ancestor graph in the batch. Mobile exports do not automatically add absent ancestors. Limits: 128 documents and 1 MiB serialized batch, 512 KiB individual capsule. Only ordinary UTF-8 signed texts. No attachments, encryption or automatic network synchronization. A storage failure can leave a partial set of valid imported documents; re-import is idempotent. Do not share sensitive contents without permission.
