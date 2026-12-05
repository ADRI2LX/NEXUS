"""Reproducible CPU pilot: train two candidate classifiers, never activate them."""
import argparse
import hashlib
import json
import platform
import time
from pathlib import Path
import controlled_learning
import evaluate_model
import learning
import neural
import registry

def run(data,out,epochs):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    paths=[Path(data)/f"pillars-{s}.jsonl" for s in ("train","validation","heldout")]
    splits=[learning.load_dataset(p) for p in paths]
    sets=[{learning.fingerprint(t) for t,_ in rows} for rows,_ in splits]
    if any(sets[i]&sets[j] for i,j in ((0,1),(0,2),(1,2))):raise ValueError("overlapping pilot splits")
    report={"format":"nexus-pillar-pilot-v1","dataset_origin":"authored synthetic bilingual examples; not representative production data","automatic_promotion":False,"python":platform.python_version(),"splits":{s:{"samples":len(rows),"sha256":digest} for s,(rows,digest) in zip(("train","validation","heldout"),splits)},"models":[]}
    for name in ("naive_bayes","neural"):
        started=time.monotonic()
        candidate=learning.train_and_evaluate(*paths[:2]) if name=="naive_bayes" else neural.train_and_evaluate(*paths[:2],epochs=epochs)
        model_file=out/(name+".json")
        learning.write_new(model_file,candidate)
        ident=registry.register(out/"registry",model_file)
        evaluation=evaluate_model.evaluate(out/"registry",ident,paths[0],paths[2],validation_path=paths[1])
        learning.write_new(out/(name+"-predictions.json"),evaluation)
        review=controlled_learning.review(out/"registry",ident,*paths)
        learning.write_new(out/(name+"-review.json"),review)
        report["models"].append({"name":name,"id":ident,"training_seconds_including_evaluation":round(time.monotonic()-started,3),"validation":candidate["evaluation"],"heldout":{k:v for k,v in evaluation.items() if k!="predictions"},"gate_eligible_on_synthetic_data":review["eligible"],"reasons":review["reasons"],"activated":False})
    if registry.active(out/"registry") is not None:raise RuntimeError("pilot must never activate a model")
    learning.write_new(out/"report.json",report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data",default="examples/learning",type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--epochs",type=int,default=60)
    a=p.parse_args()
    run(a.data,a.output,a.epochs)
