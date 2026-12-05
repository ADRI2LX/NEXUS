"""Opt-in knowledge classification using a separately evaluated local candidate.

Approval is an explicit operator action, not independent attestation. Predictions
are suggestions only; never modify signed documents, trust or training data.
"""
import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
import evaluate_model
import learning
import neural
import registry

def gate(report,min_samples,min_accuracy):
    if type(min_samples) is not int or min_samples<1 or not 0<=min_accuracy<=1:raise ValueError("invalid approval policy")
    if report["samples"]<min_samples or report["accuracy"]<min_accuracy or report["balanced_accuracy"]<min_accuracy or report["accuracy"]<=report["majority_baseline"]:
        raise ValueError("held-out evaluation does not satisfy approval policy")

def approve(root,ident,train,test,min_samples=100,min_accuracy=0.8):
    report=evaluate_model.evaluate(root,ident,train,test)
    gate(report,min_samples,min_accuracy)
    root=Path(root)
    approval={"format":"nexus-classifier-approval-v1","model_id":ident,"min_samples":min_samples,"min_accuracy":min_accuracy,"report":report,"attested":False}
    data=json.dumps(approval,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
    if len(data)>learning.MAX_MODEL_BYTES:raise ValueError("approval exceeds limit")
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as handle:
        tmp=Path(handle.name)
        try:
            handle.write(data);handle.flush();os.fsync(handle.fileno());handle.close()
            os.replace(tmp,root/"approved-classifier.json")
        finally:tmp.unlink(missing_ok=True)
    return {"model_id":ident,"approval_sha256":hashlib.sha256(data).hexdigest(),"samples":report["samples"],"accuracy":report["accuracy"],"balanced_accuracy":report["balanced_accuracy"],"attested":False}

def classify(root,text):
    if not isinstance(text,str) or not text.strip() or len(text)>learning.MAX_TEXT:raise ValueError("invalid input")
    active=registry.active(root)
    if active and "controlled_review_sha256" in active:
        # The controlled registry is authoritative once selected. Never fall
        # back to an older approval if its review is missing or corrupted.
        import controlled_learning
        report=active["review"]
        ident=active["id"]
        if active.get("operator_approved") is not True or active.get("evaluation_attested") is not False or controlled_learning.digest(report)!=active["controlled_review_sha256"] or report.get("candidate")!=ident or report.get("eligible") is not True or report.get("policy")!=controlled_learning.POLICY:
            raise ValueError("controlled review invalid")
        candidate=registry.read(root,ident);metrics=report["metrics"]
        if metrics.get("model_id")!=ident or metrics.get("training_sha256")!=candidate["evaluation"]["training_sha256"] or report.get("validation_sha256")!=candidate["evaluation"]["test_sha256"] or metrics.get("evaluation_sha256") in (metrics.get("training_sha256"),report.get("validation_sha256")):
            raise ValueError("controlled review does not match model")
        gate(metrics,controlled_learning.POLICY["min_samples"],controlled_learning.POLICY["min_accuracy"])
        model=candidate["model"];evaluate_model.validate_model(model)
        pred=neural.predict(model,text) if model["format"]=="nexus-mlp-v1" else learning.predict(model,text)
        return {"model_id":ident,"approval_sha256":active["controlled_review_sha256"],"label":pred["label"] if pred["status"]=="prediction" else None,"status":pred["status"],"evaluation_sha256":metrics["evaluation_sha256"],"verified":False,"scope":"controlled local label suggestion; not a factual claim or automatic publication"}
    data=learning.bounded_read(Path(root)/"approved-classifier.json",learning.MAX_MODEL_BYTES)
    approval=json.loads(data)
    if approval.get("format")!="nexus-classifier-approval-v1" or approval.get("attested") is not False:raise ValueError("invalid approval")
    ident=approval["model_id"];report=approval["report"];candidate=registry.read(root,ident)
    if report.get("format")!="nexus-independent-evaluation-v1" or report.get("model_id")!=ident or report.get("training_sha256")!=candidate["evaluation"]["training_sha256"] or report.get("evaluation_sha256")==candidate["evaluation"]["test_sha256"]:raise ValueError("approval does not match model")
    for field in ("accuracy","balanced_accuracy","majority_baseline"):
        value=report[field]
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:raise ValueError("invalid approval metrics")
    if type(report["samples"]) is not int:raise ValueError("invalid sample count")
    gate(report,approval["min_samples"],approval["min_accuracy"])
    model=candidate["model"];evaluate_model.validate_model(model)
    pred=neural.predict(model,text) if model["format"]=="nexus-mlp-v1" else learning.predict(model,text)
    return {"model_id":ident,"approval_sha256":hashlib.sha256(data).hexdigest(),"label":pred["label"] if pred["status"]=="prediction" else None,"status":pred["status"],"evaluation_sha256":report["evaluation_sha256"],"verified":False,"scope":"local label suggestion; not a factual claim or automatic publication"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",required=True,type=Path)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("approve");a.add_argument("id");a.add_argument("--train",required=True,type=Path);a.add_argument("--test",required=True,type=Path);a.add_argument("--min-samples",type=int,default=100);a.add_argument("--min-accuracy",type=float,default=0.8)
    c=sub.add_parser("classify");c.add_argument("text")
    args=p.parse_args()
    result=approve(args.root,args.id,args.train,args.test,args.min_samples,args.min_accuracy) if args.action=="approve" else classify(args.root,args.text)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
