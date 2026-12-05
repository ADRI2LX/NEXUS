"""Recompute a registered candidate's predictions on an operator-supplied held-out dataset.
A separate dataset digest and exact normalized disjointness are checked; semantic leakage,
dataset provenance and representativeness are not guaranteed.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import learning
import neural
import registry

def validate_model(model):
    vocab=model.get("vocabulary")
    limit=512 if model["format"]=="nexus-mlp-v1" else learning.MAX_VOCAB
    if not isinstance(vocab,list) or not 1<=len(vocab)<=limit or any(not isinstance(t,str) or not t or len(t)>learning.MAX_TEXT for t in vocab) or len(set(vocab))!=len(vocab):
        raise ValueError("invalid vocabulary")
    if model["format"]=="nexus-mlp-v1":
        labels=model.get("labels")
        if not isinstance(labels,list) or not 2<=len(labels)<=32 or any(not isinstance(x,str) or not x or len(x)>100 for x in labels) or len(set(labels))!=len(labels) or "__abstain__" in labels:raise ValueError("invalid labels")
        def vector(values,n):
            if not isinstance(values,list) or len(values)!=n or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e6 for v in values):raise ValueError("invalid weights")
        for name,rows,cols in (("w1",16,len(vocab)),("w2",len(labels),16)):
            matrix=model.get(name)
            if not isinstance(matrix,list) or len(matrix)!=rows:raise ValueError("invalid shape")
            for row in matrix:vector(row,cols)
        vector(model.get("b1"),16);vector(model.get("b2"),len(labels))
    elif model["format"]=="nexus-naive-bayes-v1":
        docs=model.get("documents");counts=model.get("counts")
        if not isinstance(docs,dict) or not 2<=len(docs)<=128 or not isinstance(counts,dict) or set(counts)!=set(docs) or "__abstain__" in docs:raise ValueError("invalid class counts")
        vocabulary=set(vocab)
        for label,n in docs.items():
            if not label or len(label)>100 or type(n) is not int or not 1<=n<=learning.MAX_RECORDS:raise ValueError("invalid class size")
            row=counts[label]
            if not isinstance(row,dict) or len(row)>len(vocab) or any(t not in vocabulary or type(v) is not int or not 0<=v<=learning.MAX_RECORDS*4096 for t,v in row.items()):raise ValueError("invalid token counts")
        labels=sorted(docs)
    else:raise ValueError("unsupported model")
    return labels

def evaluate(root,ident,train_path,test_path,validation_path=None):
    candidate=registry.read(root,ident)
    model=candidate["model"]
    labels=validate_model(model)
    train,train_hash=learning.load_dataset(train_path)
    test,test_hash=learning.load_dataset(test_path)
    if train_hash!=candidate["evaluation"]["training_sha256"]:raise ValueError("training digest does not match candidate")
    if test_hash==candidate["evaluation"]["test_sha256"]:raise ValueError("supply a separate held-out evaluation dataset")
    if validation_path is not None:
        validation,validation_hash=learning.load_dataset(validation_path)
        if validation_hash!=candidate["evaluation"]["test_sha256"]:raise ValueError("validation digest does not match candidate")
        sets=[{learning.fingerprint(t) for t,_ in rows} for rows in (train,validation,test)]
        if any(sets[i]&sets[j] for i,j in ((0,1),(0,2),(1,2))):raise ValueError("training, validation and held-out overlap")
    if len(test)>10000:raise ValueError("evaluation limited to 10000 rows")
    if {learning.fingerprint(t) for t,_ in train}&{learning.fingerprint(t) for t,_ in test}:raise ValueError("training and evaluation overlap")
    if set(y for _,y in train)!=set(labels) or set(y for _,y in test)!=set(labels):raise ValueError("datasets must cover model classes")
    confusion={y:{p:0 for p in labels+["__abstain__"]} for y in labels}
    predictions=[]
    for text,y in test:
        pred=neural.predict(model,text) if model["format"]=="nexus-mlp-v1" else learning.predict(model,text)
        choice=pred["label"] if pred["status"]=="prediction" else "__abstain__"
        confusion[y][choice]+=1
        predictions.append({"text_sha256":learning.fingerprint(text),"actual":y,"prediction":choice})
    n=len(test);correct=sum(confusion[y][y] for y in labels)
    majority=max(sorted(labels),key=lambda y:sum(t==y for _,t in train))
    recall={y:confusion[y][y]/sum(confusion[y].values()) for y in labels}
    return {"format":"nexus-independent-evaluation-v1","model_id":ident,"training_sha256":train_hash,"evaluation_sha256":test_hash,"samples":n,"accuracy":correct/n,"balanced_accuracy":sum(recall.values())/len(labels),"majority_baseline":sum(y==majority for _,y in test)/n,"abstained":sum(row["__abstain__"] for row in confusion.values()),"recall":recall,"confusion":confusion,"predictions":predictions,"independence":"separate supplied test file; exact overlap with supplied training checked, not independently attested"}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    p.add_argument("--id",required=True)
    p.add_argument("--train",required=True,type=Path)
    p.add_argument("--test",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    report=evaluate(a.root,a.id,a.train,a.test)
    learning.write_new(a.output,report)
    print(json.dumps({k:v for k,v in report.items() if k!="predictions"},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
