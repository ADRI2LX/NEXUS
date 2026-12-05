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

## Phase 2 — verified continuation
The workflow retrieves the first run's artifact (run 47530605835), checks the two adapter file SHA-256 hashes against the completed training report, and loads its weights as trainable on the same pinned frozen base. Optimizer state was not exported in phase 1, so AdamW starts anew. It rehearses 24 original training prompts and 32 new structured tasks. Six new validation prompts and 18 new benchmark cases (balanced across answer/insufficient/conflict and French/English) are disjoint by exact normalized prompt. The original held-out loss is diagnostic only since it has already been observed. The new benchmark compares the previous adapter and final adapter before/after training with deterministic greedy decoding and exact JSON, literal answer, exact source set and abstention/conflict checks; duplicate keys and unknown citations fail. It exports per-case predictions and counts. This synthetic task-level benchmark does not measure general-purpose language ability or actual signed document integrity. No automatic activation, no paid GPU rental and no production certification. The original artifact expires after its retention period; future continuation must preserve the verified adapter independently.

## Phase 3 — contrastive evidence training
Phase 2 scored 5/18 strict successes (2/6 answered, 3/6 insufficient, 0/6 conflict). Six conflict cases were all wrongly assigned insufficient, usually with one source. Phase 3 resumes the verified phase 2 adapter (run 47531231437, fixed SHA-256) and adds 18 contrastive triplets (54 examples) to the previous 56 training examples. Each group contrasts matching assertions, differing assertions and missing assertions for the same target. Six validation and 18 fresh benchmark examples use separate entire groups, with balanced statuses and French/English. The benchmark is still synthetic and template-related, not independent natural-language evidence evaluation. The previous 18-case benchmark is retained only for diagnostic regression, not a fresh holdout. Fixed two epochs, 220 updates, fresh optimizer. Before/after greedy generations and strict per-status counts are exported; no automatic activation or production approval. This phase intentionally improves the same small base before scaling to a bigger model.

## Phase 4 — generalization to prose and irrelevant evidence
Phase 3 achieved 18/18 on its new contrastive template benchmark, and 12/18 on the phase 2 diagnostic benchmark (previously 5/18). Phase 4 resumes the exact verified phase 3 artifact (run 47531985109). It retains 110 training prompts and adds 48 prose examples from 16 new groups, with three sources, varied order, entity/date/state distractors, and selected untrusted instructions. Six validation and 24 new evaluation cases use separate entire groups. All references demand a literal short answer with exact supporting IDs, or a null response with conflict or insufficient status. This is still an authored synthetic evaluation, not independent field data. One fixed epoch (158 updates), with a lower learning rate of 5e-5, avoids automatically escalating training after the strong template score. The earlier two benchmarks are both rerun before and after as diagnostics; any regression must be reported. Predecessor adapter hashes are verified, optimizer reset, base frozen, no deployment. Phase 4 results must be reviewed before any subsequent scaling.

## Phase 5 — architecture scaling experiment
Phase 4 achieved 10/24 strict successes on prose, 15/18 on phase 2 and 18/18 on phase 3. The new two-job workflow evaluates the unchanged phase 4 0.5B reference adapter (verified hashes, no optimization) and trains a separate rank-8 LoRA adapter on Qwen/Qwen2.5-1.5B-Instruct, pinned to 989aa7980e4cf806f80c7fef2b1adb7bc71aa306. Model source: https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306 . The larger base is frozen in BF16 to reduce memory, with a fresh optimizer and adapter; small adapter weights are not transferred across incompatible architectures. Both are evaluated on the same new 18 authored prose cases and earlier 60 regression cases. The larger model trains on the exact 158 phase 4 training prompts for one epoch. The small model has seen earlier phases, so this compares resulting candidates, not a controlled equal-compute scaling law. CPU feasibility and final metrics are not guaranteed. Workflow uses bounded 60-minute jobs, no paid GPU rental, no automatic promotion. Separate artifacts preserve both reports. The fresh benchmark is synthetic and includes three balanced tasks: extraction, insufficient evidence and conflicting sources. Do not regard scores as production safety evidence.

## Phase 6 — precise contextual source selection
Phase 5 trained the 1.5B candidate successfully (1,544,803,840 parameters including 1,089,536 trainable LoRA parameters). Its strict scores were 9/18 on phase 5, 15/18 on phase 2, 18/18 on phase 3 and 14/24 on phase 4, versus the 0.5B reference's 10/18, 15/18, 18/18 and 10/24. This phase resumes the exact phase 5 1.5B adapter from run 47534737771, with pinned config and weight hashes. It adds 54 examples from 18 groups to the prior 158 examples. The new examples contrast requested roles and times, relevant versus irrelevant numbers within a document, missing values and conflicting assertions across four sources. Six validation and 24 new evaluation prompts use separate groups. Prior 78 benchmark cases are retained for diagnostic regression. One fixed epoch (212 updates), 5e-5 learning rate, frozen BF16 base and fresh optimizer, 384-token bound. The benchmark remains synthetic, and the total score across earlier benchmarks is diagnostic rather than an independent estimate of real-world reliability. No automatic promotion. The workflow uses CPU, with a 60-minute cap, not a paid GPU.
