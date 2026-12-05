"""Atomic, adapter-only recovery snapshots. Never mark a snapshot evaluated."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

def save_checkpoint(model,root,step,base_model,base_revision):
    if type(step) is not int or step<1:raise ValueError("invalid checkpoint step")
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    target=root/f"step-{step:06d}"
    if target.exists():raise FileExistsError(target)
    temp=Path(tempfile.mkdtemp(prefix=".pending-",dir=root))
    try:
        model.save_pretrained(temp/"adapter",safe_serialization=True)
        hashes={}
        for name in ("adapter_config.json","adapter_model.safetensors"):
            p=temp/"adapter"/name
            if not p.is_file() or p.stat().st_size==0 or p.stat().st_size>64*1024*1024:
                raise ValueError("missing or oversized adapter component")
            hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
        manifest={"format":"nexus-llm-recovery-v1","step":step,"base_model":base_model,"base_revision":base_revision,"adapter_sha256":hashes,"evaluation_complete":False,"optimizer_saved":False,"production_eligible":False,"activated":False}
        (temp/"recovery.json").write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding="utf-8")
        temp.rename(target)
        print(f"saved recovery adapter at step {step}",flush=True)
        return target
    finally:
        if temp.exists():shutil.rmtree(temp)
