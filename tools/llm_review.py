"""Conservative synthetic benchmark candidate review; never activates weights."""
import math

def review(before,after):
    fresh=after["structured_benchmark"]
    reasons=[]
    def check_counts(summary):
        n=summary["samples"]
        if type(n) is not int or n<=0:raise ValueError("invalid count")
        for key in ("pass","valid","unknown_citation"):
            if type(summary[key]) is not int or not 0<=summary[key]<=n:raise ValueError("invalid metric")
        return n
    n=check_counts(fresh["overall"])
    if fresh["overall"]["pass"]<math.ceil(.9*n):reasons.append("fresh strict accuracy below 90%")
    for name in ("answered","insufficient","conflict"):
        s=fresh["by_status"][name]
        count=check_counts(s)
        if s["pass"]<math.ceil(.85*count):reasons.append(name+" below 85%")
    regressions={}
    for name,b in before.items():
        if not name.endswith("_regression"):continue
        a=after[name]
        bn=check_counts(b["overall"]);an=check_counts(a["overall"])
        if bn!=an:raise ValueError("regression size changed")
        delta=a["overall"]["pass"]-b["overall"]["pass"]
        regressions[name]={"samples":an,"before":b["overall"]["pass"],"after":a["overall"]["pass"],"delta":delta}
        if delta<0:reasons.append(name+" strict regression")
    if not regressions:raise ValueError("missing regression evidence")
    for name,a in after.items():
        if name!="structured_benchmark" and not name.endswith("_regression"):continue
        overall=a["overall"];count=check_counts(overall)
        if overall["valid"]!=count:reasons.append(name+" invalid output")
        if overall["unknown_citation"]:reasons.append(name+" unknown citation")
    return {"format":"nexus-llm-synthetic-review-v1","eligible_for_further_review":not reasons,"reasons":reasons,"regressions":regressions,"production_eligible":False,"activated":False}
