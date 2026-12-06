"""Integrity checks for locally created Trainer checkpoints.

Hashes detect corruption, not malicious replacement. Trainer optimizer/RNG files
can be pickle-based: resume only from your own trusted run on controlled storage.
"""
import hashlib
import json
from pathlib import Path
import re
from llm_benchmark import strict_json

PLAN_KEYS=("model","revision","train_sha256","validation_sha256","train_samples","validation_samples","context","steps","accumulation","save_steps","lr","quantization","seed")
REQUIRED={"adapter_config.json","adapter_model.safetensors","optimizer.pt","scheduler.pt","rng_state.pth","trainer_state.json"}
SEAL="nexus-checkpoint.json"

def identity(plan):
    subset={k:plan[k] for k in PLAN_KEYS}
    return hashlib.sha256(json.dumps(subset,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def digest(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>8*1024**3:raise ValueError("invalid checkpoint file")
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def entries(root):
    if root.is_symlink() or not root.is_dir():raise ValueError("invalid checkpoint directory")
    paths=list(root.iterdir())
    if len(paths)>64 or any(p.is_symlink() or not p.is_file() for p in paths):raise ValueError("unexpected checkpoint entries")
    return {p.name:digest(p) for p in paths if p.name!=SEAL}

def checkpoint_step(root):
    match=re.fullmatch(r"checkpoint-([1-9][0-9]*)",root.name)
    if not match:raise ValueError("invalid checkpoint path")
    step=int(match.group(1))
    state=root/"trainer_state.json"
    if state.is_symlink() or not state.is_file() or state.stat().st_size>16*1024*1024:raise ValueError("invalid trainer state")
    obj=strict_json(state.read_text(encoding="utf-8"))
    if type(obj.get("global_step")) is not int or obj["global_step"]!=step:raise ValueError("trainer step mismatch")
    return step

def seal(root,plan,versions):
    root=Path(root)
    step=checkpoint_step(root);hashes=entries(root)
    if not REQUIRED<=hashes.keys():raise ValueError("incomplete Trainer checkpoint")
    if not 1<=step<=plan["steps"]:raise ValueError("checkpoint step outside plan")
    obj={"format":"nexus-large-checkpoint-v1","step":step,"plan_sha256":identity(plan),"versions":versions,"files":hashes,"production_eligible":False,"activated":False}
    path=root/SEAL
    if path.exists():raise FileExistsError(path)
    tmp=root/".seal.tmp"
    with tmp.open("x",encoding="utf-8") as f:json.dump(obj,f,sort_keys=True,indent=2,allow_nan=False)
    tmp.replace(path)
    return obj

def validate(root,plan,versions=None):
    root=Path(root)
    step=checkpoint_step(root)
    path=root/SEAL
    if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:raise ValueError("missing checkpoint seal")
    obj=strict_json(path.read_text(encoding="utf-8"))
    hashes=entries(root)
    if not REQUIRED<=hashes.keys() or obj.get("format")!="nexus-large-checkpoint-v1" or obj.get("step")!=step or obj.get("plan_sha256")!=identity(plan) or obj.get("files")!=hashes:
        raise ValueError("checkpoint integrity or plan mismatch")
    if not 1<=step<plan["steps"]:raise ValueError("checkpoint already reached planned final step")
    if versions is not None and obj.get("versions")!=versions:raise ValueError("training dependency versions changed")
    return obj

def select(out,plan,step,versions=None):
    out=Path(out);root=out/"checkpoints"
    if out.is_symlink() or root.is_symlink() or not root.is_dir():raise ValueError("invalid recovery location")
    candidates=[]
    for p in root.iterdir():
        m=re.fullmatch(r"checkpoint-([1-9][0-9]*)",p.name)
        if m:candidates.append(int(m.group(1)))
    if not candidates or max(candidates)!=step:raise ValueError("select latest checkpoint; inspect any newer incomplete checkpoint manually")
    target=root/f"checkpoint-{step}"
    validate(target,plan,versions)
    return target


def write_session_report(out,report):
    import os
    import tempfile
    import time
    out=Path(out)
    step=report["optimizer_steps"]
    target=report["steps"]
    if type(step) is not int or type(target) is not int or not 0<=step<=target or report["training_complete"] is not (step==target):
        raise ValueError("inconsistent training completion")
    name="report.json" if step==target else f"partial-report-{step}-{time.time_ns()}.json"
    path=out/name
    if path.exists():raise FileExistsError(path)
    fd,tmp=tempfile.mkstemp(prefix=".report-",dir=out)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(report,f,indent=2,allow_nan=False)
            f.flush();os.fsync(f.fileno())
        Path(tmp).replace(path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return path
