# Learning from curated signed knowledge

Use an explicit JSON array of entries:
```json
[{"revision_id":"FULL_64_HEX_REVISION_ID","label":"science","rights":"Curator declaration of permission to train"}]
```
Replace the placeholder with a real revision ID. Build separate training, test and held-out datasets with separately curated selections:
```sh
python tools/curated_dataset.py --binary target/debug/nexus --library library build selection.json train.jsonl
python tools/curated_dataset.py --binary target/debug/nexus --library library verify train.jsonl
```
Optionally add --trusted-policy trust.json before build/verify to require locally trusted authors. A dataset retains exact signed text, revision ID, author fingerprint, parents, declared sources and a curator-supplied label and rights declaration. It can be verified again against the original library. Labels and rights are not verified by the software and are not signed by the original author. Do not train on private or restricted material without permission. No automatic ingestion or promotion. Existing train/test overlap checks only catch normalized text duplication, not semantic leakage or all shared ancestry. The dataset itself is not signed; preserve its SHA-256 in an independently trusted record if tamper evidence for curator metadata is needed.
