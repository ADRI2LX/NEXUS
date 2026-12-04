"""Local phrasebook lookup and optional offline neural translation via installed Argos models."""
import argparse
import json
import re
import unicodedata
from pathlib import Path

LANG=re.compile(r"^[a-z]{2,3}$")
MAX_TEXT=4000
def normalize(text):
    return " ".join(unicodedata.normalize("NFC",text).casefold().split())
def load(path):
    with Path(path).open("rb") as f:raw=f.read(2*1024*1024+1)
    if len(raw)>2*1024*1024:raise ValueError("phrasebook too large")
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)>10000:raise ValueError("invalid phrasebook")
    book={}
    for row in rows:
        if not isinstance(row,dict):raise ValueError("invalid row")
        src,dst,text,translation=(row.get(k) for k in ("source","target","text","translation"))
        if not all(isinstance(x,str) for x in (src,dst,text,translation)) or not LANG.fullmatch(src) or not LANG.fullmatch(dst) or not normalize(text) or not translation.strip() or max(len(text),len(translation))>MAX_TEXT:raise ValueError("invalid phrasebook row")
        key=(src,dst,normalize(text))
        if key in book and book[key]!=translation:raise ValueError("conflicting phrasebook entry")
        book[key]=translation
    return book
def translate(book,text,source,target,engine="phrasebook"):
    if not LANG.fullmatch(source) or not LANG.fullmatch(target) or not text.strip() or len(text)>MAX_TEXT:raise ValueError("invalid translation request")
    if source==target:return {"mode":"identity","translation":text,"verified":False}
    key=(source,target,normalize(text))
    if key in book:return {"mode":"phrasebook","translation":book[key],"verified":False}
    if engine=="phrasebook":return {"mode":"unavailable","translation":None,"verified":False}
    if engine!="argos":raise ValueError("unknown engine")
    try:from argostranslate import translate as argos
    except ImportError as e:raise ValueError("optional Argos Translate package is not installed") from e
    langs={x.code:x for x in argos.get_installed_languages()}
    if source not in langs or target not in langs:raise ValueError("language models are not installed")
    result=langs[source].get_translation(langs[target])
    if result is None:raise ValueError("translation pair unavailable")
    return {"mode":"local_model","translation":result.translate(text),"verified":False}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True)
    p.add_argument("--target",required=True)
    p.add_argument("--phrasebook",type=Path,default=Path(__file__).resolve().parent.parent/"examples"/"phrasebook.json")
    p.add_argument("--engine",choices=["phrasebook","argos"],default="phrasebook")
    p.add_argument("text")
    a=p.parse_args()
    print(json.dumps(translate(load(a.phrasebook),a.text,a.source,a.target,a.engine),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
