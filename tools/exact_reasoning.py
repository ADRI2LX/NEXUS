"""Conservative bilingual exact numerical routing; no eval or generated code."""
import json
import re
from fractions import Fraction
from llm_science import PREFIX

# Full-string patterns only. Unrecognized questions must not be guessed.
N=r"([0-9]{1,5})"
PATTERNS=(
    ("arithmetic",rf"Calcule \({N} × {N}\) \+ {N}\.",rf"Calculate \({N} \* {N}\) \+ {N}\."),
    ("equation",rf"Résous {N}x \+ {N} = {N} pour x\.",rf"Solve {N}x \+ {N} = {N} for x\."),
    ("percentage",rf"Quelle est la valeur de {N} % de {N} \?",rf"What is {N}% of {N}\?"),
    ("conversion",rf"Convertis {N} mètres et {N} centimètres en centimètres\.",rf"Convert {N} meters and {N} centimeters to centimeters\."),
    ("speed",rf"Un objet parcourt {N} mètres en {N} secondes\. Quelle est sa vitesse moyenne en m/s \?",rf"An object travels {N} meters in {N} seconds\. What is its average speed in m/s\?"),
    ("density",rf"Un échantillon a une masse de {N} g et un volume de {N} cm³\. Quelle est sa masse volumique en g/cm³ \?",rf"A sample has a mass of {N} g and a volume of {N} cm³\. What is its density in g/cm³\?"),
)

def solve(question):
    if not isinstance(question,str) or len(question)>2000:return None
    q=question.strip()
    for prefix in PREFIX.values():
        if q.startswith(prefix):
            q=q[len(prefix):]
            break
    for task,*patterns in PATTERNS:
        for pattern in patterns:
            match=re.fullmatch(pattern,q,re.IGNORECASE)
            if not match:continue
            args=tuple(map(int,match.groups()))
            if any(not 1<=n<=10000 for n in args):return None
            a,b=args[:2]
            if task=="arithmetic":result=Fraction(a*b+args[2]);formula="a*b+c"
            elif task=="equation":result=Fraction(args[2]-b,a);formula="(c-b)/a"
            elif task=="percentage":result=Fraction(a*b,100);formula="percent*amount/100"
            elif task=="conversion":result=Fraction(a*100+b);formula="meters*100+centimeters"
            elif task=="speed":result=Fraction(a,b);formula="distance/time"
            else:result=Fraction(a,b);formula="mass/volume"
            return {"result":str(result),"task":task,"operands":list(args),"formula":formula,"provenance":"deterministic_fraction_v1"}
    return None

def route(question):
    result=solve(question)
    if result is None:return {"status":"unsupported","result":None,"provenance":None}
    return {"status":"computed",**result}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("question")
    a=p.parse_args()
    print(json.dumps(route(a.question),ensure_ascii=False,indent=2))
