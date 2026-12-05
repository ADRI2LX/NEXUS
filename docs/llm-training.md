# NEXUS generative language model pilot

The pilot adapts Qwen/Qwen2.5-0.5B-Instruct (approximately 490 million base
parameters; Apache-2.0 model card) using rank-8 LoRA on query/value projections.
The exact upstream revision is pinned in tools/train_llm.py and only safetensors
weights are loaded; remote model code is disabled. Original base weights are
frozen. The 24 training, 6 validation and 8 held-out examples are original
authored synthetic French/English instruction-response pairs, not private
documents or a representative production benchmark. Prompt tokens are masked
from the supervised loss. The fixed final checkpoint is evaluated against the
pre-update baseline by answer-token NLL, with example generations for review.
Exact normalized question overlaps are rejected, not semantic leakage.

GitHub Actions runs a bounded CPU pilot. To repeat on a CUDA machine, install
a compatible CUDA build of PyTorch (rather than the CPU-only wheel), install
requirements-llm.txt, and run:

    python tools/train_llm.py --output llm-results --epochs 1 --device cuda

No GPU rental is started by this repository. Outputs are candidate LoRA
safetensors, tokenizer files, source revision, hashes, metrics and generations.
The base model is not redistributed in the artifact. Token loss does not prove
accuracy, reliability, safety or readiness; no automatic activation occurs.
A larger model, representative datasets, independent evaluation and real
hardware resource measurements are separate future work.
