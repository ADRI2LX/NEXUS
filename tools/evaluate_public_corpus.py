"""Offline scoring of supplied predictions; no imported or generated code execution."""
import argparse
import ast
import json
from pathlib import Path
from import_public_corpus import final_number,compact,sha
from llm_benchmark import strict_json

def read(path):
    with Path(path).open("rb") as f:raw=f.read(64*1024*1024+1)
    if len(raw)>64*1024*1024:raise ValueError("evaluation input too large")
    return [strict_json(x) for x in raw.decode().splitlines() if x.strip()]

def evaluate(examples,meta,predictions):
    if not examples or len(examples)!=len(meta) or len(examples)!=len(predictions):raise ValueError("prediction coverage mismatch")
    scores={"gsm8k":{"samples":0,"exact_final":0,"valid_final":0},"mbpp":{"samples":0,"python_syntax_valid":0}}
    for example,info,pred in zip(examples,meta,predictions):
        if sha(compact(example).encode())!=info["example_sha256"] or not isinstance(pred,dict) or set(pred)!={"example_sha256","generated"} or pred["example_sha256"]!=info["example_sha256"]:raise ValueError("prediction identity mismatch")
        output=pred["generated"]
        if not isinstance(output,str) or len(output)>12000:raise ValueError("invalid prediction")
        if info["source"]=="gsm8k":
            s=scores["gsm8k"];s["samples"]+=1
            expected=final_number(example["answer"])
            if expected is None or expected!=info["final_number"]:raise ValueError("reference mismatch")
            got=final_number(output)
            s["valid_final"]+=int(got is not None);s["exact_final"]+=int(got==expected)
        elif info["source"]=="mbpp":
            s=scores["mbpp"];s["samples"]+=1
            try:
                tree=ast.parse(output)
                s["python_syntax_valid"]+=int(bool(tree.body))
            except (SyntaxError,ValueError,RecursionError):pass
        else:raise ValueError("unknown source")
    return {"format":"nexus-public-predictions-v1","scores":scores,"limitations":"GSM8K final-number exact match only; MBPP syntax validity is NOT functional correctness. No code executed. Public benchmarks may have appeared in base pretraining.","production_eligible":False,"activated":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--examples",required=True,type=Path)
    p.add_argument("--provenance",required=True,type=Path)
    p.add_argument("--predictions",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args();report=evaluate(read(a.examples),read(a.provenance),read(a.predictions))
    with a.output.open("x",encoding="utf-8") as f:json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps(report,indent=2))
