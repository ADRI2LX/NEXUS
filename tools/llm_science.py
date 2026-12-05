"""Bounded exact rational reference computations for synthetic numerical tasks."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
from llm_benchmark import normalized,strict_json

TASKS=("arithmetic","equation","percentage","conversion","speed","density")
PREFIX={"fr":"Calcule exactement. Retourne uniquement un objet JSON avec la clé result et une valeur chaîne représentant un entier ou une fraction réduite p/q. Pas d'arrondi ni d'unité dans la valeur. ",
        "en":"Compute exactly. Return only a JSON object with key result and a string value containing an integer or reduced fraction p/q. No rounding or unit in the value. "}

def reference(case):
    task=case["task"];args=case["args"];lang=case["lang"]
    if task not in TASKS or lang not in PREFIX or not isinstance(args,list) or len(args)!=(3 if task in ("arithmetic","equation") else 2) or any(type(n) is not int or not 1<=n<=10000 for n in args):
        raise ValueError("invalid numerical task")
    a,b=args[:2]
    if task=="arithmetic":
        c=args[2];value=Fraction(a*b+c)
        fr=f"Calcule ({a} × {b}) + {c}."
        en=f"Calculate ({a} * {b}) + {c}."
    elif task=="equation":
        c=args[2];value=Fraction(c-b,a)
        fr=f"Résous {a}x + {b} = {c} pour x."
        en=f"Solve {a}x + {b} = {c} for x."
    elif task=="percentage":
        value=Fraction(a*b,100)
        fr=f"Quelle est la valeur de {b} % de {a} ?"
        en=f"What is {b}% of {a}?"
    elif task=="conversion":
        value=Fraction(a*100+b)
        fr=f"Convertis {a} mètres et {b} centimètres en centimètres."
        en=f"Convert {a} meters and {b} centimeters to centimeters."
    elif task=="speed":
        value=Fraction(a,b)
        fr=f"Un objet parcourt {a} mètres en {b} secondes. Quelle est sa vitesse moyenne en m/s ?"
        en=f"An object travels {a} meters in {b} seconds. What is its average speed in m/s?"
    else:
        value=Fraction(a,b)
        fr=f"Un échantillon a une masse de {a} g et un volume de {b} cm³. Quelle est sa masse volumique en g/cm³ ?"
        en=f"A sample has a mass of {a} g and a volume of {b} cm³. What is its density in g/cm³?"
    return PREFIX[lang]+(fr if lang=="fr" else en),str(value)

def load(path,excluded_prompts,excluded_tasks):
    with Path(path).open("rb") as f:raw=f.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError("numerical dataset too large")
    rows=[strict_json(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if not 1<=len(rows)<=200:raise ValueError("invalid numerical dataset size")
    cases=[];ids=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"id","lang","task","args"} or not isinstance(row["id"],str) or not row["id"] or row["id"] in ids:raise ValueError("invalid numerical record")
        prompt,result=reference(row)
        key=normalized(prompt);fingerprint=(row["task"],tuple(row["args"]))
        if key in excluded_prompts or fingerprint in excluded_tasks:raise ValueError("numerical split overlap")
        excluded_prompts.add(key);excluded_tasks.add(fingerprint);ids.add(row["id"])
        cases.append({**row,"question":prompt,"expected":result})
    if set(c["task"] for c in cases)!=set(TASKS):raise ValueError("missing task family")
    return cases,hashlib.sha256(raw).hexdigest()

def training_rows(cases):
    return [{"question":c["question"],"answer":json.dumps({"result":c["expected"]},separators=(",",":"))} for c in cases]

def score(raw,expected):
    result={"valid":False,"pass":False}
    try:
        if not isinstance(raw,str) or len(raw.encode("utf-8"))>1024:return result
        obj=strict_json(raw)
        if not isinstance(obj,dict) or set(obj)!={"result"} or not isinstance(obj["result"],str):return result
        value=obj["result"]
        if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})(?:/[1-9][0-9]{0,11})?",value):return result
        f=Fraction(value)
        if str(f)!=value:return result
        return {"valid":True,"pass":f==Fraction(expected)}
    except (ValueError,TypeError,ZeroDivisionError,RecursionError,UnicodeError):return result

def evaluate(cases,generate):
    predictions=[]
    for case in cases:
        raw=generate(case["question"])
        predictions.append({"id":case["id"],"task":case["task"],"lang":case["lang"],"args":case["args"],"expected":case["expected"],"generated":raw,"score":score(raw,case["expected"])})
    def counts(rows):
        return {"samples":len(rows),"valid":sum(r["score"]["valid"] for r in rows),"pass":sum(r["score"]["pass"] for r in rows)}
    return {"overall":counts(predictions),"by_task":{task:counts([r for r in predictions if r["task"]==task]) for task in TASKS},"by_language":{lang:counts([r for r in predictions if r["lang"]==lang]) for lang in PREFIX},"predictions":predictions}

def review(before,after):
    from math import ceil
    fresh=after["science_benchmark"];reasons=[];regressions={}
    if fresh["overall"]["pass"]<ceil(.9*fresh["overall"]["samples"]):reasons.append("numerical accuracy below 90%")
    if fresh["overall"]["valid"]!=fresh["overall"]["samples"]:reasons.append("invalid numerical output")
    for task in TASKS:
        row=fresh["by_task"][task]
        if row["pass"]<ceil(.75*row["samples"]):reasons.append(task+" below 75%")
    for name,old in before.items():
        if not name.endswith("_regression"):continue
        a=after[name]["overall"];b=old["overall"]
        if a["samples"]!=b["samples"]:raise ValueError("regression sample count changed")
        regressions[name]={"samples":a["samples"],"before":b["pass"],"after":a["pass"],"delta":a["pass"]-b["pass"]}
        if a["pass"]<b["pass"]:reasons.append(name+" regression")
        if a["valid"]!=a["samples"]:reasons.append(name+" invalid output")
        if a["unknown_citation"]:reasons.append(name+" unknown citation")
    if len(regressions)!=7:raise ValueError("missing document regressions")
    return {"format":"nexus-llm-science-review-v1","eligible_for_further_review":not reasons,"reasons":reasons,"regressions":regressions,"production_eligible":False,"activated":False}


def document_manifest(counts,loaded):
    """Use only the SHA-256 field, never the internal deduplication sets."""
    if len(counts)!=3 or len(loaded)!=3:raise ValueError("invalid document splits")
    report={}
    for name,n,(rows,keys,digest) in zip(("train","validation","heldout"),counts,loaded):
        if type(n) is not int or not 0<n<=len(rows) or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
            raise ValueError("invalid document digest or count")
        report[name]={"samples":n,"sha256":digest}
    return report
