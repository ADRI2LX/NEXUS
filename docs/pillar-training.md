# NEXUS pillar classifier pilot

This first dedicated training run starts two classifiers from scratch on original
authored bilingual examples for Network, Truth, Memory, Verify, Intelligence and
Learning. The three explicit splits contain 96 training, 36 validation and 120
held-out examples, respectively (16/6/20 per class). The examples are synthetic,
short, narrowly scoped and may share topic vocabulary across splits. Exact
normalized overlap is rejected; semantic leakage is not independently measured.
No private or external datasets are used. This is a pipeline pilot, not a
representative evaluation of a conversational language model.

Run locally from the repository:

    python tools/train_pillars.py --output pilot-results --epochs 60

The GitHub Actions NEXUS pillar training workflow runs this same procedure on
CPU and uploads the candidate weights, per-example predictions (text
fingerprints, actual labels and predictions), confusion matrices, held-out
metrics, dataset hashes and controlled reviews. No model is activated even if
the numerical policy passes. Any subsequent activation requires a separate,
representative, independently curated benchmark and explicit operator review.
The workflow does not train an LLM, use a GPU or download external models.
