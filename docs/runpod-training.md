# RunPod GPU preparation

Use the existing 3B phase 9 pilot to validate the CUDA environment before investing in 8B/32B. This guide does not deploy a Pod or incur GPU charges. Verify current prices in the RunPod console.

1. Use a CUDA-enabled PyTorch template and persistent storage mounted at /workspace. Do not install the CPU-only torch wheel from the GitHub workflow.
2. Clone ADRI2LX/NEXUS, select the exact commit for the experiment and obtain the verified phase 8 adapter from GitHub Actions run 47542855542 (artifact 15944999779). Unpack to /workspace/phase8-results/adapter. Private repository access requires your own authorized GitHub session. Never commit tokens.
3. Verify nvidia-smi and torch.cuda.is_available(). Install requirements-llm-3b.txt in an isolated environment using CUDA-compatible PyTorch. Run the same numerical reference and serialization tests as CI.
4. Run from the repository root:

```bash
export HF_HOME=/workspace/hf-cache
python -m pip install -r requirements-llm-3b.txt
python -m unittest discover -s tools -p 'test_llm_science.py'
python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0)); assert torch.cuda.is_bf16_supported()"
python -u tools/train_llm.py --phase9 --device cuda --epochs 1 \
  --resume-adapter /workspace/phase8-results/adapter \
  --output /workspace/nexus-phase9-gpu

```

5. Read report.json and its quality gate; retain recovery snapshots and adapter hashes. Back up the final results before stopping or deleting the Pod. Closing the browser is not stopping the rental; check persistent storage charges.

For 32B, choose a separately pinned, suitably licensed base; do not transplant SmolLM3 adapter weights into it. Before rental, implement and test 4-bit QLoRA, batch/gradient accumulation, bounded context, checkpoint restoration including optimizer/RNG state, resource preflight, independent evaluation, and explicit cost limits. The present 3B script does not implement these 32B capabilities. GPU execution remains unverified.

## Phase 10 — single-GPU QLoRA pilot

The separate tools/train_large_llm.py supports Qwen3-8B, Qwen3-14B and Qwen3-32B with a required immutable Hugging Face commit revision, NF4 double quantization, BF16 compute, LoRA rank 16, masked prompt labels, gradient accumulation and Trainer checkpoints. Use a CUDA PyTorch >=2.6 compatible with the GPU and requirements-llm-qlora.txt; this stack has not yet been exercised on a real GPU. Do not replace CUDA torch with the CPU wheel. The script defaults to offline data/config planning; it downloads no model and starts no training unless --execute is supplied. The revision must be obtained from the official model repository and independently checked before running. Example shell (set REVISION to the verified 40-character SHA, and use the actual hourly rate from your console):

```bash
export HF_HOME=/workspace/hf-cache
python -m pip install -r requirements-llm-qlora.txt
python tools/train_large_llm.py --model 32b --revision "$REVISION" \
  --train examples/llm/phase7-train.jsonl \
  --validation examples/llm/phase7-validation.jsonl \
  --output /workspace/nexus-32b-pilot \
  --context 512 --steps 100 --accumulation 4 --save-steps 20 \
  --minutes 60 --hourly-rate "$ACTUAL_HOURLY_RATE" --budget "$BUDGET"

```

Review the plan; add --execute only when ready to spend on the already-rented Pod. The example 272-row corpus is a smoke pilot, not a sufficient 32B training dataset. Use a larger rights-reviewed corpus and separate independent evaluation before any promotion. The stated time/budget checks are planning and cooperative stop checks only; downloads, evaluations, storage, and delayed stop can exceed the plan. They cannot stop RunPod billing. Stop or terminate the Pod yourself. Checkpoints include Trainer state, but exact resume is not implemented or validated yet. No multi-GPU support yet. Do not reuse adapters across architectures.

## Phase 11 — reproducible curriculum
Build locally with `python tools/build_large_corpus.py --output /workspace/nexus-corpus`. The generated dataset contains 2672 training, 246 validation and 360 heldout examples. The 272 legacy document training examples are retained; add 600 exact numerical examples and 1800 fictional document tasks. Validation retains six legacy examples. Each new split uses distinct entity groups and numerical ranges. Corpus and manifest are also published by the CPU preflight workflow. Use train.jsonl and validation.jsonl from this directory with the existing QLoRA runner; keep heldout.jsonl out of training and model selection. All generated records are synthetic, not authentic scientific documents or independent testing. No external corpus or paid GPU has been used. Template breadth and corpus licensing/provenance review must be expanded before real production training.

## Phase 12 — expanded curriculum and guarded resume
The default corpus builder now emits 12,272 training, 1,206 validation and 1,800 heldout examples (15,278 total). Previous phase 11 examples remain in their original splits. Six new numerical families (fraction addition, mean, energy, work, triangle area and simple interest) and domain-specific fictional count records supplement the earlier templates. These are still synthetic data, not independent scientific or conversational corpora.

The large-model runner seals Trainer checkpoints with SHA-256 hashes of the local adapter, optimizer, scheduler, RNG and Trainer state, together with the training plan identity and dependency versions. To resume an interrupted, incomplete run, reuse the same output path, corpus, model revision, context, total planned steps and optimizer settings. Select the latest complete checkpoint using `--resume-step 20 --trust-local-checkpoint` (replace 20 with the actual step). First omit `--execute` to validate the local state without GPU imports; then add it only on the already-rented GPU. Never resume downloaded/untrusted Trainer state: optimizer/RNG serialization can execute code, and hashes are integrity checks, not authentication. A later incomplete checkpoint must be inspected and moved aside manually; completed reports cannot be resumed. Keep the output on persistent storage. Budget/time limits apply per invocation and do not stop Pod billing. Full GPU restoration, multi-GPU, independent evaluation and exact numerical reproducibility have not yet been validated. Use a single process per output directory.

A cooperative time stop writes a separate partial-report-STEP-TIMESTAMP.json instead of report.json, so a subsequent trusted resume remains possible. Only reaching the original planned optimizer step count creates report.json and marks training_complete. A partial session report is not a quality certification.

## Phase 13 — public human-authored data
Run `python -m pip install -r requirements-public-corpus.txt`, then `python tools/build_large_corpus.py --output synthetic-corpus` and `python tools/import_public_corpus.py --synthetic synthetic-corpus --output public-corpus`. Downloads are pinned to openai/gsm8k revision 740312add88f781978c0658806c59bc2815b9866 (MIT, main) and google-research-datasets/mbpp revision 4bb6404fdc6cacfda99d4ac4205087b89d32030c (CC BY 4.0, sanitized). Preserve attribution, license and dataset cards; the upstream test partitions are excluded from training, and GSM8K validation is drawn deterministically from official training data. Exact normalized duplicates are dropped prioritizing test and validation. Check manifest counts and hashes before training; use combined train.jsonl and validation.jsonl only, and hold public-test.jsonl/provenance and synthetic-heldout.jsonl separately. Increase context only after tokenizer-length preflight; no truncation. These are public benchmarks, possibly seen during base pretraining, not an independent blind benchmark. `tools/evaluate_public_corpus.py` scores externally generated predictions in exact input order by example SHA-256: GSM8K final-number equality and MBPP syntax only (no execution of untrusted programs). Functional code evaluation requires a separate isolated sandbox; GPU generation and multi-GPU remain pending. No GPU rental.

## Phase 14 — paired model evaluation
After completing a QLoRA run with the phase 13 combined corpus, use `tools/compare_large_llm.py` with `--model 32b --revision SHA --corpus /workspace/public-corpus --run /workspace/nexus-32b-pilot --output /workspace/paired-eval --hourly-rate RATE --budget BUDGET`. Default is a CPU-only integrity and selection plan. Add --execute only on your already rented compatible CUDA GPU. It verifies corpus and adapter digests, completed run and matching training split identity, separates public and synthetic held-out inputs, selects up to 20 cases per six groups by prompt hash, and compares the same NF4 base with LoRA disabled and enabled at identical greedy generation settings. It logs complete pairs before final reporting; incomplete evaluation has no final report. Scores: exact GSM8K final number, exact synthetic numeric result, strict document answer/citations, and MBPP syntax validity only. No generated code executes. A favorable gate permits further review only; no promotion. Public data may have contaminated base pretraining. Time checks are cooperative, not a billing shutdown. Actual GPU generation remains untested; current tests use CPU fixtures, never fake model metrics.
