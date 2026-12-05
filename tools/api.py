"""Versioned local, read-only API adapter."""
import re
ID=re.compile(r"[0-9a-f]{64}")
class BadRequest(ValueError):pass
def one(params,name,default=None):
    values=params.get(name,[default])
    if len(values)!=1:raise BadRequest("duplicate parameter")
    return values[0]
def integer(params,name,default,low,high):
    try:value=int(one(params,name,str(default)))
    except (ValueError,TypeError):raise BadRequest("invalid integer") from None
    if not low<=value<=high:raise BadRequest("integer out of range")
    return str(value)
def dispatch(route,params,run,report,library,version):
    if route=="/api/v1/version":
        return {"api_version":1,"engine_version":version,"mode":"loopback_read_only"}
    if route=="/api/v1/browse":
        return run("browse",str(library),integer(params,"offset",0,0,1000000),integer(params,"limit",20,1,100))
    if route=="/api/v1/search":
        query=one(params,"q","")
        mode=one(params,"mode","lexical")
        if not query.strip() or len(query)>1000 or mode not in ("lexical","vector"):raise BadRequest("invalid query or search mode")
        return run("search-vector" if mode=="vector" else "search",str(library),query)
    if route in ("/api/v1/document","/api/v1/provenance"):
        ident=one(params,"id","")
        if not ID.fullmatch(ident):raise BadRequest("invalid revision ID")
        return run("read-document" if route.endswith("/document") else "trace",str(library),ident)
    if route=="/api/v1/quote":
        ident=one(params,"id","");quote=one(params,"quote","")
        if not ID.fullmatch(ident) or not quote.strip() or len(quote.encode("utf-8"))>8192:raise BadRequest("invalid revision or quote")
        return run("quote-evidence",str(library),ident,quote)
    if route=="/api/v1/experiment":
        ident=one(params,"id","")
        if not ID.fullmatch(ident):raise BadRequest("invalid revision ID")
        return report("reproduce",str(library),ident)
    if route=="/api/v1/audit":return report("audit",str(library))
    raise KeyError("unknown API endpoint")
