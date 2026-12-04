"""Responsive offline workspace with server-rendered HTML."""
import html
from string import Template
from urllib.parse import urlencode

def esc(x):
    return html.escape(str(x),quote=True)
def url(path,**params):
    return esc(path+"?"+urlencode(params))
SHELL=Template("""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NEXUS · $title</title><style>
:root{color-scheme:dark;--bg:#0d131c;--panel:#151f2c;--line:#293849;--muted:#a5b4c5;--accent:#79dfbe;--ink:#edf3f8}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,sans-serif}a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}button,input{font:inherit}button{cursor:pointer}a:focus-visible,button:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:4px}.shell{display:grid;grid-template-columns:224px minmax(0,1fr);min-height:100vh}aside{background:#101823;border-right:1px solid var(--line);padding:25px 16px;display:flex;flex-direction:column;gap:24px}.brand{font-size:25px;font-weight:750;letter-spacing:.15em}.mark{color:var(--accent);border:2px solid var(--accent);border-radius:8px;padding:2px 7px;margin-right:8px;letter-spacing:0}.muted,small{color:var(--muted)}.eyebrow{font-size:11px;text-transform:uppercase;letter-spacing:.12em;color:var(--muted)}nav{display:grid;gap:5px}nav a{display:block;padding:10px 12px;border-radius:8px;color:var(--muted)}nav a.active{color:var(--accent);background:#1c352f}nav a:hover{background:#1e2c3b;text-decoration:none}.sidefoot{margin-top:auto;border-top:1px solid var(--line);padding-top:16px}main{width:100%;max-width:1300px;padding:26px 36px;margin:auto;align-self:start;min-width:0}.top{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding-bottom:16px;margin-bottom:24px;gap:10px}.pill{font-size:12px;border:1px solid #35584b;border-radius:20px;padding:5px 10px;color:var(--accent)}h1,h2,h3,p{margin:0 0 12px}h1{font-size:clamp(27px,4vw,40px);letter-spacing:-.04em;line-height:1.15}h2{font-size:22px}h3{font-size:17px}.hero{background:linear-gradient(135deg,#1d3738,#172431 75%);border:1px solid #365753;border-radius:16px;padding:28px;margin-bottom:20px}.hero p{color:#c1cfdb;max-width:640px}.grid,.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px;margin-bottom:24px}.cards{grid-template-columns:repeat(auto-fit,minmax(230px,1fr))}.panel,.stat,article{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px;min-width:0;overflow-wrap:anywhere}.panel,article{margin-bottom:12px}.stat b{font-size:28px;display:block;margin:4px 0}.row{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}.search{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}input{border:1px solid #3b4d60;background:#101823;border-radius:8px;padding:11px;color:var(--ink);min-width:0;max-width:100%}.search input{flex:1 1 180px}button,.btn{display:inline-block;border:1px solid var(--accent);border-radius:8px;background:var(--accent);color:#102720;padding:10px 14px;font-weight:650}.notice{background:#27251e;border-left:3px solid #e0b66d;padding:12px 16px;margin:12px 0;border-radius:6px;color:#ead7b8}.fields{display:grid;gap:12px;max-width:640px}.fields label{display:grid;gap:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.65 system-ui}code{overflow-wrap:anywhere}.foot{border-top:1px solid var(--line);margin-top:24px;padding-top:14px;color:var(--muted);font-size:12px}.sr{position:absolute;left:-10000px}@media(max-width:720px){.shell{grid-template-columns:1fr}aside{padding:12px 16px;gap:10px;border-right:0;border-bottom:1px solid var(--line)}nav{display:flex;overflow-x:auto}nav a{white-space:nowrap;padding:8px}.sidefoot,aside .eyebrow,aside small{display:none}main{padding:18px 16px}.hero{padding:20px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.cards{grid-template-columns:1fr}.stat{padding:14px}}
</style></head><body><div class="shell"><aside><div><div class="brand"><span class="mark">N</span>NEXUS</div><small>Knowledge without boundaries</small></div><div class="eyebrow">Workspace</div><nav aria-label="Main navigation">$nav</nav><div class="sidefoot">● Local workspace<br><small>Offline-first · local workspace</small></div></aside><main><header class="top"><span class="muted">Workspace / $title</span><span class="pill">Local · $version</span></header>$content<footer class="foot">NEXUS · Signatures establish integrity, not factual truth.</footer></main></div></body></html>""")
NAV=[("/","Overview"),("/library","Library"),("/assistant","Assistant"),("/verification","Verification"),("/integrity","Integrity"),("/network","Network"),("/translate","Translate"),("/models","AI models")]
def page(title,route,content,version,publishing_enabled=False):
    nav="".join('<a href="'+p+'"'+(' class="active" aria-current="page"' if p==route else '')+'>'+n+'</a>' for p,n in NAV+([('/compose','Publish')] if publishing_enabled else []))
    return SHELL.substitute(title=esc(title),nav=nav,content=content,version=esc(version))
def form(q="",action="/library"):
    return '<form class="search" action="'+esc(action)+'"><label class="sr" for="q">Search local knowledge</label><input id="q" name="q" maxlength="200" placeholder="Search local knowledge…" value="'+esc(q)+'"><button>Search</button></form>'
def stat(label,value,detail):
    return '<div class="stat"><small>'+esc(label)+'</small><b>'+esc(value)+'</b><small>'+esc(detail)+'</small></div>'
def cards(entries):
    return '<div class="cards">'+("".join('<article><div class="eyebrow">'+("Attachment" if x.get("attachment") else "Signed revision")+'</div><h3>'+esc(x["title"])+'</h3><p>'+esc(x.get("excerpt",""))+'</p><small>'+esc(x["id"][:16])+'…</small><p><a href="'+url("/document",id=x["id"])+'">Read document</a> · <a href="'+url("/revision",id=x["id"])+'">Inspect signed revision</a></p></article>' for x in entries) or '<p>No documents found.</p>')+'</div>'
def overview(data,heads):
    return '<section class="hero"><div class="eyebrow">Your knowledge workspace</div><h1>Knowledge without boundaries.</h1><p>Explore signed documents, follow their history and verify evidence without an Internet connection.</p>'+form()+'<a class="btn" href="/library">Browse library</a></section><div class="grid">'+stat("Revisions",data["total"],"Local library")+stat("Heads",len(heads),"Revision tips")+stat("Transport","TLS","Available via CLI")+stat("Mode","Local","No cloud required")+'</div><div class="row"><h2>Library snapshot</h2><a href="/library">View all</a></div>'+cards(data["entries"])
def library(data,q,offset,mode="lexical"):
    body='<h1>Knowledge library</h1><p class="muted">Browse signed revisions and search local content.</p>'+form(q)+cards(data["entries"])
    if q:
        body+='<div class="panel"><p>Search method: '+esc(mode)+'</p><a href="'+url("/library",q=q,mode="lexical")+'">Lexical search</a> · <a href="'+url("/library",q=q,mode="vector")+'">TF-IDF vector search</a></div>'
    if not q:
        body+='<div class="row panel"><span>'+esc(data["total"])+' revisions</span>'
        if offset>0:body+='<a href="'+url("/library",offset=max(0,offset-20))+'">← Previous</a>'
        if offset+20<data["total"]:body+='<a href="'+url("/library",offset=offset+20)+'">Next →</a>'
        body+='</div>'
    return body
def assistant_view(q,result,model=None,embedding_model=None):
    notice=("Local generation enabled: "+esc(model)+". Generated output is unverified.") if model else "Retrieval mode: no generated answer. Start the hub with --model to enable installed local Ollama generation."
    body='<h1>Knowledge assistant</h1><div class="notice">'+notice+'</div><p class="muted">Retrieval: '+(esc(embedding_model)+" · neural embeddings" if embedding_model else "local lexical search")+'</p>'+form(q,"/assistant")
    if result is not None:
        body+='<div class="panel"><h2>'+("Generated answer · unverified" if result["mode"]=="local_generation" else "Retrieved evidence")+'</h2><p>'+esc(result["answer"])+'</p></div>'+cards([dict(id=x["revision_id"],title=x["title"],excerpt=x["excerpt"]+((" · Author policy: "+x["author_status"]) if "author_status" in x else "")) for x in result["sources"]])
    if result is not None and result.get("citation_check"):
        check=result["citation_check"]
        body+='<div class="panel"><h3>Citation ID check</h3><p>'+esc(len(check["known"]))+' known · '+esc(len(check["unknown"]))+' unknown IDs. '+("No full revision ID cited." if check["missing"] else "")+'</p><small>Matching IDs do not verify factual claims.</small></div>'
    return body
def verification(fields,report,error):
    body='<h1>Verification laboratory</h1><p class="muted">Bounded integer calculations using the Rust engine.</p><div class="panel"><form class="fields" action="/verification"><label>Reverse Polish expression<input name="expr" maxlength="4096" value="'+esc(fields.get("expr","2 3 + 4 *"))+'"></label><label>Expected integer<input name="expected" maxlength="24" value="'+esc(fields.get("expected","20"))+'"></label><div><button>Verify result</button></div></form></div>'
    if error:body+='<div class="notice">'+esc(error)+'</div>'
    if report is not None:body+='<div class="panel"><h2>'+("Result matches" if report["matches"] else "Result differs")+'</h2><p>Actual: '+esc(report["actual"])+' · Expected: '+esc(report["expected"])+'</p></div>'
    return body
def integrity(report):
    return '<h1>Library integrity</h1><div class="grid">'+stat("Objects",report["objects"],"Stored blobs")+stat("Revisions",report["revisions"],"Signed history")+stat("Issues",len(report["issues"]),"Detected by audit")+stat("Unreferenced",report["orphan_objects"],"Informational only")+'</div><div class="panel"><h2>'+("Issues detected" if report["issues"] else "No issues detected by this audit")+'</h2><ul>'+''.join('<li>'+esc(x)+'</li>' for x in report["issues"][:100])+'</ul><p>Not a security certification. Never delete unreferenced objects automatically.</p></div>'
def network():
    return '<h1>Network workspace</h1><div class="notice">No live peer telemetry. Configure network engines using the CLI.</div><div class="cards"><article><h3>Mutual TLS</h3><p>Authenticated encrypted transfer.</p><code>nexus serve-tls STORE IP:PORT CA CERT KEY</code></article><article><h3>Offline exchange</h3><p>Import signed revisions via a trusted folder or USB.</p><code>nexus sync-history SOURCE DEST</code></article></div>'

def provenance(graph):
    body='<h1>Provenance graph</h1><p class="muted">Signed ancestry and repeated declared sources. A shared citation is not independent corroboration.</p><div class="grid">'+stat("Revisions",len(graph["nodes"]),"Signed ancestry")+stat("Edges",len(graph["edges"]),"Parent links")+stat("Shared citations",len(graph["shared_sources"]),"Repeated declarations")+'</div>'
    body+='<h2>Revision nodes</h2>'+cards(graph["nodes"])
    body+='<h2>Parent connections</h2><div class="panel"><ul>'+''.join('<li><a href="'+url("/document",id=e["child"])+'">'+esc(e["child"][:12])+'</a> → <a href="'+url("/document",id=e["parent"])+'">'+esc(e["parent"][:12])+'</a></li>' for e in graph["edges"])+'</ul></div>'
    return body+'<h2>Repeated declared sources</h2><div class="panel"><ul>'+''.join('<li>'+esc(source)+' · '+esc(len(ids))+' revisions</li>' for source,ids in graph["shared_sources"].items())+'</ul></div>'

def translation_view(fields,result,error):
    langs={"fr":"French","en":"English","sw":"Swahili","ln":"Lingala"}
    def options(selected):
        return "".join('<option value="'+code+'"'+(" selected" if code==selected else "")+'>'+name+'</option>' for code,name in langs.items())
    body='<h1>Offline translation</h1><p class="muted">Local phrasebook · no Internet required.</p><div class="notice">Exact phrase lookup only. Unknown phrases are not guessed. Neural translation using installed Argos models remains available through the CLI.</div><div class="panel"><form class="fields" action="/translate"><label>Source<select name="source">'+options(fields.get("source","fr"))+'</select></label><label>Target<select name="target">'+options(fields.get("target","sw"))+'</select></label><label>Text<input name="text" maxlength="4000" value="'+esc(fields.get("text","Merci"))+'"></label><div><button>Translate</button></div></form></div>'
    if error:body+='<div class="notice">'+esc(error)+'</div>'
    if result is not None:
        body+='<div class="panel"><h2>Translation</h2><p>'+esc(result["translation"] if result["translation"] is not None else "Phrase unavailable in the local dictionary.")+'</p><small>Mode: '+esc(result["mode"])+' · not independently verified</small></div>'
    return body

def models(rows,active):
    body='<h1>AI model registry</h1><p class="muted">Locally registered classifier candidates and evaluation reports.</p><div class="notice">Evaluation metrics are supplied by local training reports and are not independently attested. Activation is performed explicitly through the CLI.</div>'
    body+='<div class="grid">'+stat("Candidates",len(rows),"Registered models")+stat("Active",1 if active else 0,"Local selection")+'</div>'
    if not rows:return body+'<div class="panel"><p>No registered models.</p><code>python tools/registry.py --root models register neural.json</code></div>'
    for item in rows:
        e=item["evaluation"]
        selected=bool(active and active["id"]==item["id"])
        body+='<article><div class="eyebrow">'+("Active" if selected else "Candidate")+'</div><h3>'+esc(item["format"])+'</h3><small>'+esc(item["id"])+'</small><div class="grid">'+stat("Reported accuracy",f'{100*e["accuracy"]:.1f}%',"Unattested")+stat("Baseline",f'{100*e["majority_baseline"]:.1f}%',"Majority class")+stat("Test samples",e.get("test_samples",e.get("samples")),"Reported count")+'</div></article>'
    return body

def compose(csrf):
    return '<h1>Publish knowledge</h1><div class="notice">Publishing creates a permanent signed revision. Use your dedicated local key only for material you intend to sign. Existing revisions are not overwritten.</div><div class="panel"><form class="fields" method="post" action="/compose"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><label>Title<input name="title" maxlength="200" required></label><label>Document<textarea name="text" rows="12" maxlength="32768" required style="width:100%;background:#101823;color:#edf3f8;border:1px solid #3b4d60;border-radius:8px;padding:12px;font:inherit"></textarea></label><label>Parent revision ID (optional)<input name="parent" maxlength="64"></label><label>Declared source (optional)<input name="source" maxlength="2048"></label><div><button>Sign and publish</button></div></form></div>'
