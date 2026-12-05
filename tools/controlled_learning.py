"""Explicit local classifier review and activation from recomputed predictions.
Never trains, promotes, or fetches automatically. Not an independent attestation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import evaluate_model
import learning
import registry

POLICY={"min_samples":100,"min_per_class":20,"min_accuracy":0.8,"min_balanced_accuracy":0.8,"min_recall":0.65,"max_abstention":0.1}

def review(root,ident,training,validation,heldout):
    r=evaluate_model.evaluate(root,ident,training,heldout,validation_path=validation)
    metrics={k:v for k,v in r.items() if k!="predictions"}
    reasons=[]
    if r["samples"]<POLICY["min_samples"]:reasons.append("insufficient held-out samples")
    if min(sum(row.values()) for row in r["confusion"].values())<POLICY["min_per_class"]:reasons.append("insufficient per-class samples")
    if r["accuracy"]<POLICY["min_accuracy"] or r["accuracy"]<=r["majority_baseline"]:reasons.append("accuracy gate")
    if r["balanced_accuracy"]<POLICY["min_balanced_accuracy"]:reasons.append("balanced accuracy gate")
    if min(r["recall"].values())<POLICY["min_recall"]:reasons.append("class recall gate")
    if r["abstained"]/r["samples"]>POLICY["max_abstention"]:reasons.append("abstention gate")
    prior=registry.active(root)
    report={"format":"nexus-controlled-review-v1","candidate":ident,"previous_active":prior["id"] if prior else None,
            "previous_record_sha256":digest(prior),"validation_sha256":registry.read(root,ident)["evaluation"]["test_sha256"],
            "policy":dict(POLICY),"metrics":metrics,"eligible":not reasons,"reasons":reasons,
            "evaluation_attested":False,"automatic_promotion":False}
    return report

def digest(report):
    return hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def activate(root,ident,training,validation,heldout,approval):
    if not isinstance(approval,str) or not registry.ID.fullmatch(approval):raise ValueError("invalid approval digest")
    root=Path(root)
    # Cooperative serialization with legacy activation; crash leaves a lock
    # requiring operator inspection rather than automatic lock deletion.
    with registry.activation_lock(root):
        report=review(root,ident,training,validation,heldout)
        if digest(report)!=approval or not report["eligible"]:raise ValueError("review changed or failed; activation rejected")
        record={"id":ident,"previous_id":report["previous_active"],"controlled_review_sha256":approval,
                "review":report,"evaluation_attested":False,"operator_approved":True}
        registry.write_active(root,record)
    return record

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",required=True,type=Path)
    parser.add_argument("--id",required=True)
    parser.add_argument("--train",required=True,type=Path)
    parser.add_argument("--validation",required=True,type=Path)
    parser.add_argument("--heldout",required=True,type=Path)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("review")
    activate_parser=sub.add_parser("activate")
    activate_parser.add_argument("--approve",required=True)
    args=parser.parse_args()
    params=(args.root,args.id,args.train,args.validation,args.heldout)
    if args.action=="review":
        report=review(*params)
        result={"approval_sha256":digest(report),"review":report}
    else:result=activate(*params,args.approve)
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=="__main__":main()
