"""Paired base/candidate evaluation. Default: CPU-only plan, no downloads.

GPU execution is opt-in. Generated Python is parsed, never executed.
No test targets are sent to the model. Public benchmark contamination is possible.
"""
import argparse
from contextlib import nullcontext
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time
from llm_benchmark import normalized,strict_json,score as evidence_score
from llm_science import score as numerical_score
from import_public_corpus import compact,sha,final_number
from evaluate_public_corpus import read,evaluate as public_evaluate
from train_large_llm import MODELS,SYSTEM,read_dataset
from large_checkpoint import digest

def verify_file(path,expected):
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected) or digest(path)!=expected:
        raise ValueError("file digest mismatch: "+str(path))

def load_report(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>4*1024*1024:
        raise ValueError("invalid report")
    data=strict_json(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):raise ValueError("invalid report object")
    return data

def prepare(a):
    root=Path(a.corpus)
    manifest=load_report(root/"manifest.json")
    if manifest.get("format")!="nexus-public-curriculum-v1":raise ValueError("unexpected curriculum")
    train,tkeys,td=read_dataset(root/"train.jsonl")
    val,vkeys,vd=read_dataset(root/"validation.jsonl")
    for k,n,h in (("train",len(train),td),("validation",len(val),vd)):
        if manifest["combined"][k]!={"samples":n,"sha256":h}:raise ValueError("combined split mismatch")
    public=manifest["public"]["test"]
    verify_file(root/"public-test.jsonl",public["sha256"])
    verify_file(root/"public-test-provenance.jsonl",public["provenance"]["sha256"])
    verify_file(root/"synthetic-heldout.jsonl",manifest["combined"]["synthetic_heldout"]["sha256"])
    examples=read(root/"public-test.jsonl");meta=read(root/"public-test-provenance.jsonl")
    synthetic,skeys,sd=read_dataset(root/"synthetic-heldout.jsonl")
    if len(examples)!=len(meta) or len(examples)!=public["samples"] or len(meta)!=public["provenance"]["samples"] or len(synthetic)!=manifest["combined"]["synthetic_heldout"]["samples"]:raise ValueError("test coverage mismatch")
    if tkeys&vkeys or (tkeys|vkeys)&skeys:raise ValueError("split overlap")
    seen=tkeys|vkeys|skeys
    for row,info in zip(examples,meta):
        if set(row)!={"question","answer"} or sha(compact(row).encode())!=info["example_sha256"] or info["source"] not in ("gsm8k","mbpp"):raise ValueError("invalid public identity")
        key=normalized(row["question"])
        if key in seen:raise ValueError("public test overlap")
        seen.add(key)
    report=load_report(Path(a.run)/"report.json")
    if report.get("training_complete") is not True or report.get("optimizer_steps")!=report.get("steps"):raise ValueError("completed training required")
    if report.get("model")!=MODELS[a.model][0] or report.get("revision")!=a.revision or report.get("train_sha256")!=td or report.get("validation_sha256")!=vd:raise ValueError("candidate training identity mismatch")
    if not re.fullmatch(r"[0-9a-f]{40}",a.revision):raise ValueError("immutable revision required")
    adapter=Path(a.run)/"adapter"
    hashes=report["adapter_sha256"]
    for name in ("adapter_config.json","adapter_model.safetensors"):
        verify_file(adapter/name,hashes[name])
    if adapter.is_symlink() or any(p.is_symlink() or not p.is_file() or p.name not in hashes for p in adapter.iterdir()):raise ValueError("unsealed adapter content")
    for name,h in hashes.items():
        if Path(name).name!=name:raise ValueError("invalid adapter filename")
        verify_file(adapter/name,h)
    config=load_report(adapter/"adapter_config.json")
    if config.get("base_model_name_or_path")!=report["model"] or config.get("peft_type")!="LORA":raise ValueError("adapter config mismatch")
    if not 1<=a.per_group<=2000 or not 64<=a.max_new_tokens<=1024 or not 256<=a.context<=8192 or not 1<=a.minutes<=1440:raise ValueError("evaluation bounds")
    if not all(math.isfinite(x) and x>0 for x in (a.hourly_rate,a.budget)) or a.hourly_rate*a.minutes/60>a.budget:raise ValueError("declared compute budget exceeded")
    # Deterministic stratification by prompt hash, not by correctness.
    groups={"gsm8k":[],"mbpp":[],"numeric":[],"answered":[],"insufficient":[],"conflict":[]}
    for row,info in zip(examples,meta):
        groups[info["source"]].append((row,info))
    for row in synthetic:
        expected=strict_json(row["answer"])
        if set(expected)=={"result"}:
            group="numeric"
        elif set(expected)=={"status","answer","sources"} and expected["status"] in ("answered","insufficient","conflict"):
            group=expected["status"]
        else:raise ValueError("unknown synthetic answer schema")
        groups[group].append((row,{"source":group,"example_sha256":sha(compact(row).encode())}))
    selected=[]
    for group,rows in groups.items():
        if not rows:raise ValueError("empty group")
        rows.sort(key=lambda x:sha(x[0]["question"].encode()))
        selected.extend((group,row,info) for row,info in rows[:a.per_group])
    plan={"format":"nexus-paired-eval-plan-v1","model":report["model"],"revision":a.revision,"adapter_sha256":hashes,"corpus_manifest_sha256":digest(root/"manifest.json"),"test_sha256":public["sha256"],"synthetic_heldout_sha256":sd,"selection_sha256":sha(compact([(g,i["example_sha256"]) for g,_,i in selected]).encode()),"counts":{k:sum(g==k for g,_,_ in selected) for k in groups},"max_new_tokens":a.max_new_tokens,"context":a.context,"minutes":a.minutes,"hourly_rate":a.hourly_rate,"budget":a.budget,"estimated_compute_cap":a.hourly_rate*a.minutes/60,"production_eligible":False,"activated":False}
    return plan,selected,adapter

def score_one(group,row,info,output):
    if group in ("gsm8k","mbpp"):
        result=public_evaluate([row],[info],[{"example_sha256":info["example_sha256"],"generated":output}])["scores"][group]
        if group=="gsm8k":return {"valid":bool(result["valid_final"]),"pass":bool(result["exact_final"])}
        return {"syntax_valid":bool(result["python_syntax_valid"])}
    expected=strict_json(row["answer"])
    if group=="numeric":return numerical_score(output,expected["result"])
    # Allowed IDs are independently parsed from the actual supplied evidence.
    payload=strict_json(row["question"].split("\n",1)[1])
    return evidence_score(output,{"expected":expected,"allowed_sources":[x["id"] for x in payload["evidence"]]})

def summarize(selected,base,candidate):
    if len(base)!=len(selected) or len(candidate)!=len(selected):raise ValueError("incomplete paired predictions")
    groups={}
    rows=[]
    for (group,row,info),b,c in zip(selected,base,candidate):
        if not isinstance(b,str) or not isinstance(c,str) or max(len(b),len(c))>12000:raise ValueError("invalid generated text")
        bs=score_one(group,row,info,b);cs=score_one(group,row,info,c)
        metric="syntax_valid" if group=="mbpp" else "pass"
        stats=groups.setdefault(group,{"samples":0,"metric":metric,"base":0,"candidate":0,"improved":0,"regressed":0,"base_invalid":0,"candidate_invalid":0,"base_unknown_citations":0,"candidate_unknown_citations":0})
        stats["samples"]+=1
        stats["base"]+=int(bs[metric]);stats["candidate"]+=int(cs[metric])
        stats["improved"]+=int(not bs[metric] and cs[metric]);stats["regressed"]+=int(bs[metric] and not cs[metric])
        stats["base_invalid"]+=int(not bs.get("valid",bs[metric]));stats["candidate_invalid"]+=int(not cs.get("valid",cs[metric]))
        stats["base_unknown_citations"]+=int(bs.get("unknown_citation",False));stats["candidate_unknown_citations"]+=int(cs.get("unknown_citation",False))
        rows.append({"group":group,"example_sha256":info["example_sha256"],"base_generated":b,"candidate_generated":c,"base_score":bs,"candidate_score":cs})
    reasons=[]
    for group,s in groups.items():
        s["delta"]=s["candidate"]-s["base"]
        if s["delta"]<0:reasons.append(group+" aggregate regression")
        if s["candidate_unknown_citations"]:reasons.append(group+" unknown citations")
        if group in ("numeric","answered","insufficient","conflict") and s["candidate_invalid"]:reasons.append(group+" invalid output")
    if not any(s["delta"]>0 for g,s in groups.items() if g!="mbpp"):reasons.append("no measured non-syntax improvement")
    return {"groups":groups,"reasons":reasons,"eligible_for_further_review":not reasons,"predictions":rows,"production_eligible":False,"activated":False}

def run(a):
    plan,selected,adapter=prepare(a)
    print(json.dumps(plan,indent=2,allow_nan=False),flush=True)
    if not a.execute:return
    started=time.monotonic();deadline=started+a.minutes*60
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM,BitsAndBytesConfig
    from peft import PeftModel
    if not torch.cuda.is_available() or torch.cuda.device_count()!=1 or int(os.environ.get("WORLD_SIZE","1"))!=1 or not torch.cuda.is_bf16_supported():raise RuntimeError("one BF16 CUDA GPU required")
    free,total=torch.cuda.mem_get_info()
    if total/1024**3<MODELS[a.model][1]*.95 or free/total<.9:raise RuntimeError("GPU memory preflight failed")
    out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    (out/"plan.json").write_text(json.dumps(plan,indent=2,allow_nan=False))
    tok=AutoTokenizer.from_pretrained(plan["model"],revision=a.revision,trust_remote_code=False)
    quant=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type="nf4",bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16)
    base=AutoModelForCausalLM.from_pretrained(plan["model"],revision=a.revision,trust_remote_code=False,use_safetensors=True,quantization_config=quant,device_map={"":0},torch_dtype=torch.bfloat16)
    model=PeftModel.from_pretrained(base,adapter,local_files_only=True,is_trainable=False);model.eval()
    before=[];after=[]
    def generate(question,disabled):
        if time.monotonic()>=deadline:raise TimeoutError("evaluation time limit")
        messages=[{"role":"system","content":SYSTEM},{"role":"user","content":question}]
        ids=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False,return_tensors="pt").to("cuda")
        if ids.shape[-1]+a.max_new_tokens>a.context:raise ValueError("evaluation context exceeded")
        with torch.inference_mode(),model.disable_adapter() if disabled else nullcontext():
            generated=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),do_sample=False,max_new_tokens=a.max_new_tokens,pad_token_id=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id,use_cache=True)
        return tok.decode(generated[0,ids.shape[-1]:],skip_special_tokens=True)
    with (out/"partial-pairs.jsonl").open("x",encoding="utf-8") as f:
        for group,row,info in selected:
            b=generate(row["question"],True);c=generate(row["question"],False)
            before.append(b);after.append(c)
            f.write(compact({"group":group,"example_sha256":info["example_sha256"],"base_generated":b,"candidate_generated":c})+"\n");f.flush()
            if len(before)%10==0:print(f"paired evaluations {len(before)}/{len(selected)}",flush=True)
    summary=summarize(selected,before,after)
    report={**plan,**summary,"elapsed_seconds":round(time.monotonic()-started,3),"evaluation_complete":True,"limitations":"Paired quantized base vs adapter, deterministic stratified public/synthetic subset. MBPP syntax is not code correctness. No independent blind test or safety certification."}
    with (out/"report.json").open("x",encoding="utf-8") as f:json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps(report["groups"],indent=2),flush=True)

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",choices=MODELS,required=True);p.add_argument("--revision",required=True)
    p.add_argument("--corpus",type=Path,required=True);p.add_argument("--run",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--per-group",type=int,default=20);p.add_argument("--context",type=int,default=2048);p.add_argument("--max-new-tokens",type=int,default=256)
    p.add_argument("--minutes",type=int,default=60);p.add_argument("--hourly-rate",type=float,required=True);p.add_argument("--budget",type=float,required=True);p.add_argument("--execute",action="store_true")
    return p
if __name__=="__main__":run(parser().parse_args())
