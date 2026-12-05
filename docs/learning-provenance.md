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

## Controlled classifier activation
Use the existing registered candidate, original training and validation datasets, and a distinct held-out dataset. Run:

    python tools/controlled_learning.py --root models --id MODEL_ID --train train.jsonl --validation validation.jsonl --heldout heldout.jsonl review

Review the computed metrics, per-class coverage, abstention and rejection reasons. The fixed minimum policy requires 100 held-out samples, 20 per class, 80% accuracy and balanced accuracy, 65% minimum class recall, improvement over majority baseline and at most 10% abstention. For explicit activation, repeat the same command with activate --approve REVIEW_SHA256 instead of review. It recomputes predictions and binds the approval to the candidate, datasets, metrics, policy and previous active record. Changed review or rejected metrics prevent publication. A cooperative lock serializes registry activations; a stale lock after a crash requires manual inspection. Legacy activation cannot replace a controlled active record through the supported command. Registry files must be in a trusted locally controlled directory; direct filesystem edits remain outside this protection. This is not independent attestation, a comparison against incumbent performance, or proof of dataset representativeness; semantic leakage remains possible. No LLM weights are updated or automatic learning enabled.

The controlled active record is now used by the existing classifier inference and Web/Desktop model registry; the UI displays recomputed accuracy, balanced accuracy and held-out size. A corrupted controlled review fails closed rather than falling back to an older approved classifier. The active record is bounded before atomic publication and read using the same size limit. Legacy classifier approval remains supported before controlled activation. Direct edits to local registry files are not cryptographic operator authentication.
