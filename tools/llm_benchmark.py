"""Strict deterministic scoring of synthetic evidence tasks; not a truth verifier."""
import hashlib
import json
from pathlib import Path
import unicodedata

def normalized(text):
    return " ".join(unicodedata.normalize("NFKC",text).casefold().split())

def strict_json(raw):
    def pairs(items):
        obj={}
        for k,v in items:
            if k in obj:raise ValueError("duplicate JSON key")
            obj[k]=v
        return obj
    return json.loads(raw,object_pairs_hook=pairs)

def score(raw,case):
    result={"valid":False,"status_correct":False,"answer_correct":False,"sources_correct":False,"unknown_citation":False,"pass":False}
    try:
        if not isinstance(raw,str) or len(raw.encode("utf-8"))>8192:return result
        obj=strict_json(raw)
        if not isinstance(obj,dict) or set(obj)!={"status","answer","sources"}:return result
        if obj["status"] not in ("answered","insufficient","conflict"):return result
        if obj["status"]=="answered":
            if not isinstance(obj["answer"],str) or not obj["answer"].strip():return result
        elif obj["answer"] is not None:return result
        sources=obj["sources"]
        if not isinstance(sources,list) or len(sources)>16 or any(not isinstance(x,str) for x in sources) or len(set(sources))!=len(sources):return result
        result["valid"]=True
        expected=case["expected"]
        result["unknown_citation"]=bool(set(sources)-set(case["allowed_sources"]))
        result["status_correct"]=obj["status"]==expected["status"]
        result["answer_correct"]=obj["answer"]==expected["answer"]
        result["sources_correct"]=set(sources)==set(expected["sources"])
        result["pass"]=all(result[k] for k in ("valid","status_correct","answer_correct","sources_correct")) and not result["unknown_citation"]
    except (ValueError,TypeError,RecursionError,UnicodeError):pass
    return result

def load(path,excluded):
    with Path(path).open("rb") as handle:data=handle.read(2*1024*1024+1)
    if len(data)>2*1024*1024:raise ValueError("benchmark too large")
    cases=[strict_json(line) for line in data.decode("utf-8").splitlines() if line.strip()]
    if not 1<=len(cases)<=200:raise ValueError("benchmark size")
    seen=set();ids=set()
    for c in cases:
        if set(c)!={"id","lang","question","allowed_sources","expected"} or c["lang"] not in ("fr","en") or not isinstance(c["question"],str) or not 0<len(c["question"])<=2000 or not isinstance(c["id"],str) or c["id"] in ids:raise ValueError("invalid benchmark case")
        key=normalized(c["question"])
        if key in seen or key in excluded:raise ValueError("benchmark overlap")
        seen.add(key);ids.add(c["id"])
        allowed=c["allowed_sources"]
        if not isinstance(allowed,list) or not 1<=len(allowed)<=16 or any(not isinstance(s,str) or not s for s in allowed) or len(set(allowed))!=len(allowed):raise ValueError("invalid source set")
        if not score(json.dumps(c["expected"]),c)["pass"]:raise ValueError("invalid benchmark reference")
    return cases,hashlib.sha256(data).hexdigest()

def evaluate(cases,generate):
    rows=[]
    for c in cases:
        raw=generate(c["question"])
        rows.append({"id":c["id"],"language":c["lang"],"expected":c["expected"],"generated":raw,"score":score(raw,c)})
    def summary(items):
        return {"samples":len(items),**{k:sum(r["score"][k] for r in items) for k in ("valid","status_correct","answer_correct","sources_correct","unknown_citation","pass")}}
    return {"overall":summary(rows),"by_status":{k:summary([r for r in rows if r["expected"]["status"]==k]) for k in ("answered","insufficient","conflict")},"by_language":{k:summary([r for r in rows if r["language"]==k]) for k in ("fr","en")},"predictions":rows}
