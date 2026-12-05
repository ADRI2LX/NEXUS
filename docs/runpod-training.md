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
