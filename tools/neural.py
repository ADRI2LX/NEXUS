"""Small deterministic two-layer text classifier trained from scratch, CPU-only.

This is a candidate model, not a language model. Uses the standard library.
"""
import argparse
from collections import Counter
import json
import math
import random
import learning

def features(text,index):
    counts=Counter(index[t] for t in learning.tokens(text) if t in index)
    total=sum(counts.values())
    return {i:n/total for i,n in counts.items()} if total else {}

def forward(model,x):
    hidden=[math.tanh(b+sum(row[i]*v for i,v in x.items())) for row,b in zip(model["w1"],model["b1"])]
    scores=[b+sum(w*h for w,h in zip(row,hidden)) for row,b in zip(model["w2"],model["b2"])]
    top=max(scores)
    exp=[math.exp(s-top) for s in scores]
    total=sum(exp)
    return hidden,[v/total for v in exp]

def fit(rows,epochs=100,seed=42):
    if not 1<=epochs<=100 or not 2<=len(rows)<=2000:raise ValueError("training bounds exceeded")
    labels=sorted(set(label for _,label in rows))
    if not 2<=len(labels)<=32 or "__abstain__" in labels:raise ValueError("invalid class count or name")
    freq=Counter(t for text,_ in rows for t in learning.tokens(text))
    vocab=sorted(t for t,_ in sorted(freq.items(),key=lambda item:(-item[1],item[0]))[:512])
    if not vocab:raise ValueError("empty vocabulary")
    rng=random.Random(seed)
    index={t:i for i,t in enumerate(vocab)}
    hidden=16
    model={"format":"nexus-mlp-v1","vocabulary":vocab,"labels":labels,
           "w1":[[rng.uniform(-0.3,0.3) for _ in vocab] for _ in range(hidden)],"b1":[0.0]*hidden,
           "w2":[[rng.uniform(-0.3,0.3) for _ in range(hidden)] for _ in labels],"b2":[0.0]*len(labels)}
    examples=[(features(text,index),labels.index(label)) for text,label in rows]
    losses=[]
    lr=0.15
    for epoch in range(epochs):
        rng.shuffle(examples)
        loss=0.0
        for x,y in examples:
            h,p=forward(model,x)
            loss-=math.log(max(p[y],1e-15))
            delta=[v-float(j==y) for j,v in enumerate(p)]
            back=[(1-v*v)*sum(model["w2"][j][k]*delta[j] for j in range(len(labels))) for k,v in enumerate(h)]
            for j,d in enumerate(delta):
                model["b2"][j]-=lr*d
                for k,v in enumerate(h):model["w2"][j][k]-=lr*d*v
            for k,d in enumerate(back):
                model["b1"][k]-=lr*d
                for i,v in x.items():model["w1"][k][i]-=lr*d*v
        losses.append(loss/len(examples))
    return model,losses

def predict(model,text):
    if model.get("format")!="nexus-mlp-v1" or len(text)>learning.MAX_TEXT:raise ValueError("invalid model or input")
    x=features(text,{t:i for i,t in enumerate(model["vocabulary"])})
    if not x:return {"label":None,"status":"insufficient_vocabulary"}
    _,p=forward(model,x)
    j=max(range(len(p)),key=p.__getitem__)
    return {"label":model["labels"][j],"status":"prediction","uncalibrated_score":p[j]}

def train_and_evaluate(train_path,test_path,epochs=100):
    training,train_sha=learning.load_dataset(train_path)
    testing,test_sha=learning.load_dataset(test_path)
    if {learning.fingerprint(t) for t,_ in training}&{learning.fingerprint(t) for t,_ in testing}:raise ValueError("normalized train/test leakage")
    if set(y for _,y in training)!=set(y for _,y in testing):raise ValueError("test classes must match training")
    model,losses=fit(training,epochs)
    labels=model["labels"]
    confusion={y:{p:0 for p in labels+["__abstain__"]} for y in labels}
    for text,y in testing:
        pred=predict(model,text)
        confusion[y][pred["label"] or "__abstain__"]+=1
    correct=sum(confusion[y][y] for y in labels)
    majority=max(labels,key=lambda y:sum(label==y for _,label in training))
    report={"status":"candidate_only","architecture":"16-unit tanh MLP / softmax","seed":42,
            "epochs":epochs,"training_samples":len(training),"test_samples":len(testing),
            "training_sha256":train_sha,"test_sha256":test_sha,
            "initial_loss":losses[0],"final_loss":losses[-1],
            "accuracy":correct/len(testing),"majority_baseline":sum(y==majority for _,y in testing)/len(testing),
            "confusion":confusion,"limitations":"Tiny CPU classifier; scores not calibrated; exact leakage check only."}
    return {"model":model,"evaluation":report}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    train=sub.add_parser("train")
    train.add_argument("--train",required=True)
    train.add_argument("--test",required=True)
    train.add_argument("--output",required=True)
    train.add_argument("--epochs",type=int,default=100)
    infer=sub.add_parser("predict")
    infer.add_argument("--model",required=True)
    infer.add_argument("text")
    args=p.parse_args()
    if args.mode=="train":
        result=train_and_evaluate(args.train,args.test,args.epochs)
        learning.write_new(args.output,result)
        print(json.dumps(result["evaluation"],indent=2))
    else:
        model=json.loads(learning.bounded_read(args.model,learning.MAX_MODEL_BYTES))["model"]
        print(json.dumps(predict(model,args.text),ensure_ascii=False))
if __name__=="__main__":main()
