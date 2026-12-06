"""Responsive offline workspace with server-rendered HTML."""
import html
from string import Template
from resources import resource
from urllib.parse import urlencode

def esc(x):
    return html.escape(str(x),quote=True)
def url(path,**params):
    return esc(path+"?"+urlencode(params))
SHELL=Template("""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NEXUS · $title</title><style>
$css
</style></head><body><div class="shell"><aside><div><div class="brand"><span class="mark">N</span>NEXUS</div><small>Knowledge without boundaries</small></div><div class="eyebrow">Workspace</div><nav aria-label="Main navigation">$nav</nav><div class="sidefoot"><span class="statusdot"></span>Local workspace<br><small>Offline-first · local workspace</small></div></aside><main><header class="top"><span class="muted">Workspace / $title</span><span class="pill">Local · $version</span></header>$content<footer class="foot">NEXUS · Signatures establish integrity, not factual truth.</footer></main></div></body></html>""")
STYLE=resource('tools/workspace.css').read_text(encoding='utf-8')
NAV=[("/","Overview"),("/library","Library"),("/private-library","Private library"),("/assistant","Assistant"),("/verification","Verification"),("/integrity","Integrity"),("/security","Security"),("/network","Network"),("/translate","Translate"),("/models","AI models"),("/updates","Updates")]
ICONS={"/":"⌂","/library":"▤","/private-library":"◇","/assistant":"✧","/verification":"∑","/integrity":"✓","/security":"◇","/network":"◎","/translate":"文","/models":"◈","/compose":"＋","/ide":"▱","/updates":"↻"}
def page(title,route,content,version,publishing_enabled=False,ide_enabled=False):
    nav="".join('<a href="'+p+'"'+(' class="active" aria-current="page"' if p==route or (p=='/ide' and route in ('/ide/edit','/ide/history')) or (p=='/library' and route in ('/document','/revision','/provenance')) else '')+'><span class="navicon" aria-hidden="true">'+ICONS[p]+'</span>'+n+'</a>' for p,n in NAV+([('/ide','Projects')] if ide_enabled else [])+([('/compose','Publish')] if publishing_enabled else []))
    return SHELL.substitute(title=esc(title),nav=nav,content=content,version=esc(version),css=STYLE)
def form(q="",action="/library"):
    return '<form class="search" action="'+esc(action)+'"><label class="sr" for="q">Search local knowledge</label><input id="q" name="q" maxlength="200" placeholder="Search local knowledge…" value="'+esc(q)+'"><button>Search</button></form>'
def stat(label,value,detail):
    return '<div class="stat"><small>'+esc(label)+'</small><b>'+esc(value)+'</b><small>'+esc(detail)+'</small></div>'
def cards(entries):
    return '<div class="cards">'+("".join('<article><span class="docicon" aria-hidden="true">▤</span><div class="eyebrow">'+("Attachment" if x.get("attachment") else "Signed revision")+'</div><h3>'+esc(x["title"])+'</h3><p>'+esc(x.get("excerpt",""))+'</p><small>'+esc(x["id"][:16])+'…</small><div class="cardactions"><a href="'+url("/document",id=x["id"])+'">Read document</a> · <a href="'+url("/revision",id=x["id"])+'">Inspect signed revision</a></div></article>' for x in entries) or '<div class="empty"><h3>No documents found.</h3><p>Search another term or add knowledge using the publishing workspace (when enabled) or CLI.</p><a href="/library">Open library</a></div>')+'</div>'
def tool_links():
    items=[("/assistant","Assistant","Knowledge assistant","Find relevant excerpts and use an optional local model."),("/verification","Laboratory","Verification","Reproduce bounded arithmetic calculations."),("/integrity","Trust","Integrity audit","Inspect local content, signatures and references."),("/translate","Languages","Offline translation","Look up phrases in the local dictionary."),("/models","AI models","AI models","Review local classifier candidates and evaluations."),("/network","Exchange","Network","Explore configuration for local knowledge exchange.")]
    return '<h2>Explore your workspace</h2><div class="toolgrid">'+''.join('<a class="toolcard'+(' ai' if path in ('/assistant','/models') else '')+'" href="'+path+'"><div class="eyebrow">'+esc(tag)+'</div><h3>'+esc(title)+'</h3><p>'+esc(desc)+'</p></a>' for path,tag,title,desc in items)+'</div>'
def overview(data,heads):
    return '<section class="hero"><div class="eyebrow">Your knowledge workspace</div><h1>Knowledge without boundaries.</h1><p>Explore signed documents, follow their history and verify evidence without an Internet connection.</p>'+form()+'<a class="btn" href="/library">Browse library</a></section><div class="grid">'+stat("Revisions",data["total"],"Local library")+stat("Heads",len(heads),"Revision tips")+stat("Transport","TLS","Available via CLI")+stat("Mode","Local","No cloud required")+'</div><div class="row"><h2>Library snapshot</h2><a href="/library">View all</a></div>'+cards(data["entries"])+tool_links()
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
    body='<h1 class="ai-heading">Knowledge assistant</h1><div class="notice">'+notice+'</div><p class="muted">Retrieval: '+(esc(embedding_model)+" · neural embeddings" if embedding_model else "local lexical search")+'</p><p class="muted">Supported standalone exact calculations run locally without a model. Example: Résous 3x + 5 = 12 pour x.</p>'+form(q,"/assistant")
    if result is not None and result["mode"]=="exact_calculation":
        calculation=result["calculation"]
        body+='<div class="panel"><h2>Exact local calculation</h2><p>'+esc(result["answer"])+'</p><small>Formula: '+esc(calculation["formula"])+' · Operands: '+esc(", ".join(map(str,calculation["operands"])))+' · '+esc(calculation["provenance"])+'</small><p>Computed from the stated inputs, not a verified documentary claim. No model or document used.</p></div>'
    elif result is not None:
        body+='<div class="panel"><h2>'+("Generated answer · unverified" if result["mode"]=="local_generation" else "Retrieved evidence")+'</h2><p>'+esc(result["answer"])+'</p></div>'+cards([dict(id=x["revision_id"],title=x["title"],excerpt=x["excerpt"]+((" · Author policy: "+x["author_status"]) if "author_status" in x else "")) for x in result["sources"]])
    if result is not None:
        for source in result["sources"]:
            if source.get("excerpt_byte_offset") is not None and source.get("excerpt"):
                body+='<div class="panel"><small>Literal signed text · byte '+esc(source["excerpt_byte_offset"])+' · '+esc(source["author_fingerprint"][:16])+'…</small><p>'+esc(source["excerpt"])+'</p><a href="'+url("/quote",id=source["revision_id"],quote=source["excerpt"])+'">Check quotation against source</a></div>'
    if result is not None and result.get("citation_check"):
        check=result["citation_check"]
        body+='<div class="panel"><h3>Citation ID check</h3><p>'+esc(len(check["known"]))+' known · '+esc(len(check["unknown"]))+' unknown IDs. '+("No full revision ID cited." if check["missing"] else "")+'</p><small>Matching IDs do not verify factual claims.</small></div>'
    return body
def verification(fields,report,error,scientific='',science_result=None,science_error=None):
    body='<h1>Verification laboratory</h1><p class="muted">Bounded integer calculations using the Rust engine.</p><div class="panel"><form class="fields" action="/verification"><label>Reverse Polish expression<input name="expr" maxlength="4096" value="'+esc(fields.get("expr","2 3 + 4 *"))+'"></label><label>Expected integer<input name="expected" maxlength="24" value="'+esc(fields.get("expected","20"))+'"></label><div><button>Verify result</button></div></form></div>'
    if error:body+='<div class="notice">'+esc(error)+'</div>'
    if report is not None:body+='<div class="panel"><h2>'+("Result matches" if report["matches"] else "Result differs")+'</h2><p>Actual: '+esc(report["actual"])+' · Expected: '+esc(report["expected"])+'</p></div>'
    body+='<div class="panel"><h2>Exact scientific calculations</h2><p>Fractions, linear equations, GCD/LCM, statistics and polynomial evaluation. No silent rounding.</p><form class="fields" action="/verification"><label>Scientific expression<input name="science" maxlength="4096" value="'+esc(scientific or "fraction 1 3 1 6 +")+'"></label><button>Calculate locally</button></form><pre>fraction 1 3 1 6 +\nlinear 3 2\ngcd 12 18\nlcm 12 18\nstats 1 4 2 3\npoly 2 3 4 5</pre>'
    if science_error:body+='<div class="notice">'+esc(science_error)+'</div>'
    if science_result is not None:body+='<h3>Exact result</h3><pre>'+esc(science_result)+'</pre>'
    return body+'</div>'
def integrity(report):
    return '<h1>Library integrity</h1><div class="grid">'+stat("Objects",report["objects"],"Stored blobs")+stat("Revisions",report["revisions"],"Signed history")+stat("Issues",len(report["issues"]),"Detected by audit")+stat("Unreferenced",report["orphan_objects"],"Informational only")+'</div><div class="panel"><h2>'+("Issues detected" if report["issues"] else "No issues detected by this audit")+'</h2><ul>'+''.join('<li>'+esc(x)+'</li>' for x in report["issues"][:100])+'</ul><p>Not a security certification. Never delete unreferenced objects automatically.</p></div>'
def network(peers=None):
    body='<h1>Network workspace</h1><div class="notice">No live peer telemetry. Configure network engines using the CLI.</div><div class="cards"><article><h3>Signed peer discovery</h3><p>Discover LAN devices without automatically trusting them. Compare the displayed identity and certificate fingerprints via a trusted channel before connecting.</p><code>nexus discover-peers 255.255.255.255:45879 2</code></article><article><h3>Mutual TLS</h3><p>Authenticated encrypted transfer. Use pull-paired-tls with an independently approved certificate fingerprint for selective exchange.</p><code>nexus serve-tls STORE IP:PORT CA CERT KEY</code></article><article><h3>Offline exchange</h3><p>Import signed revisions via a trusted folder or USB.</p><code>nexus sync-history SOURCE DEST</code></article></div>'
    if peers is None:
        return body+'<div class="panel"><h2>Known devices</h2><p>Start the local workspace with --peer-registry pointing to an existing private device registry.</p></div>'
    approved=sum(not p["revoked"] for p in peers)
    body+='<div class="panel"><h2>Known devices</h2><p class="muted">Local approvals, not live presence or trust in document authors. Manage approval and revocation using the CLI.</p><div class="grid">'+stat("Approved",approved,"Stored approvals")+stat("Revoked",len(peers)-approved,"Blocked managed access")+'</div>'
    if not peers:body+='<p>No registered devices.</p>'
    for p in peers:
        body+='<article class="ide-file"><h3>'+esc(p["label"])+'</h3><p>'+("Revoked" if p["revoked"] else "Approved")+' · '+esc(p["hostname"])+'</p><small>Identity</small><code style="overflow-wrap:anywhere">'+esc(p["identity"])+'</code><small>TLS certificate</small><code style="overflow-wrap:anywhere">'+esc(p["certificate"])+'</code></article>'
    return body+'</div>'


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

def models(rows,active,classification=None):
    body='<h1 class="ai-heading">AI model registry</h1><p class="muted">Locally registered classifier candidates and evaluation reports.</p><div class="notice">Evaluation metrics are supplied by local training reports and are not independently attested. Activation is performed explicitly through the CLI.</div>'
    body+='<div class="grid">'+stat("Candidates",len(rows),"Registered models")+stat("Active",1 if active else 0,"Local selection")+'</div>'
    body+='<div class="panel"><h2>Knowledge classification</h2><p class="muted">Requires an explicitly approved classifier and a separate held-out evaluation. Suggestions never alter the library.</p><form class="fields" action="/models"><label>Text<textarea name="classify" maxlength="4000" rows="4" required></textarea></label><button>Suggest a label</button></form></div>'
    if active and "controlled_review_sha256" in active:
        review=active["review"];metrics=review["metrics"]
        body+='<section class="panel"><h2>Controlled active classifier</h2><p>Recomputed held-out evaluation; operator-approved review, not independently attested.</p><small>'+esc(active["controlled_review_sha256"])+'</small><div class="grid">'+stat("Accuracy",f'{100*metrics["accuracy"]:.1f}%',"Recomputed")+stat("Balanced accuracy",f'{100*metrics["balanced_accuracy"]:.1f}%',"Recomputed")+stat("Held-out samples",metrics["samples"],"Separate dataset")+'</div></section>'
    if classification is not None:
        body+='<div class="panel"><h3>Label suggestion</h3><p>'+esc(classification.get("label") or classification.get("message") or "Insufficient vocabulary")+'</p><small>Unverified · no publication performed</small></div>'
    if not rows:return body+'<div class="panel"><p>No registered models.</p><code>python tools/registry.py --root models register neural.json</code></div>'
    for item in rows:
        e=item["evaluation"]
        selected=bool(active and active["id"]==item["id"])
        body+='<article><div class="eyebrow">'+("Active" if selected else "Candidate")+'</div><h3>'+esc(item["format"])+'</h3><small>'+esc(item["id"])+'</small><div class="grid">'+stat("Reported accuracy",f'{100*e["accuracy"]:.1f}%',"Unattested")+stat("Baseline",f'{100*e["majority_baseline"]:.1f}%',"Majority class")+stat("Test samples",e.get("test_samples",e.get("samples")),"Reported count")+'</div></article>'
    return body

def compose(csrf,draft=None):
    draft=draft or {}
    return '<h1>Publish knowledge</h1><div class="notice">Publishing creates a permanent signed revision. Use your dedicated local key only for material you intend to sign. Existing revisions are not overwritten.</div><div class="panel"><form class="fields" method="post" action="/compose"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><label>Title<input name="title" maxlength="200" required value="'+esc(draft.get("title",""))+'"></label><label>Document<textarea name="text" rows="12" maxlength="32768" required style="width:100%;min-height:14em">'+esc(draft.get("body",""))+'</textarea></label><label>Parent revision ID (optional)<input name="parent" maxlength="64"></label><label>Declared source (optional)<input name="source" maxlength="2048"></label><div><button>Sign and publish</button></div></form></div>'

def experiment_view(report):
    return '<p><a href="'+url("/document",id=report["revision"])+'">Back to signed document</a></p><h1>Reproduce experiment</h1><p class="muted">Recomputed from the signed revision using the shared Rust kernel.</p><div class="panel"><h2>'+("Result matches" if report["matches"] else "Result differs")+'</h2><div class="grid">'+stat("Computed",report["actual"],"Integer result")+stat("Expected",report["expected"],"Signed expectation")+'</div><h3>Expression</h3><pre>'+esc(report["expression"])+'</pre><small>Revision: '+esc(report["revision"])+'</small><p><small>Signer: '+esc(report["author"])+'</small></p></div><div class="notice">'+esc(report["scope"])+'</div>'

def quote_view(ident,quote,report):
    body='<p><a href="'+url("/document",id=ident)+'">Read signed source</a></p><h1>Quotation verification</h1><p class="muted">Check literal text in a signed local source. This does not establish factual truth.</p><div class="panel"><form class="fields" action="/quote"><input type="hidden" name="id" value="'+esc(ident)+'"><label>Quotation<textarea name="quote" rows="6" maxlength="2000" required>'+esc(quote)+'</textarea></label><button>Verify quotation</button></form></div>'
    if report is not None:
        body+='<div class="panel"><h2>'+("Exact quotation found" if report["exact_match"] else "Exact quotation not found")+'</h2><p>'+esc(report["verdict"])+'</p><small>Source author: '+esc(report["source_author"])+'</small>'
        if report["exact_match"]:body+='<p>Byte offset: '+esc(report["byte_offset"])+'</p><pre>'+esc(report["context"])+'</pre>'
        body+='</div>'
    return body

def updates(version,csrf,result=None,error=None):
    body='<h1>Application updates</h1><p class="muted">Installed engine: '+esc(version)+'</p><div class="panel"><h2>Official releases</h2><p>Open GitHub manually when Internet access is available. No automatic download or installation.</p><a href="https://github.com/ADRI2LX/NEXUS/releases" rel="noreferrer">Open official Releases page</a></div><div class="panel"><h2>Verify signed release metadata offline</h2><p>Obtain the full release signer fingerprint independently. A valid manifest does not prove the downloaded package matches it. There is no built-in production release key yet.</p><form class="fields" method="post" action="/updates"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><label>Trusted signer fingerprint<input name="signer" maxlength="64" required></label><label>Platform<select name="platform"><option>windows</option><option>linux</option><option>macos</option><option>web</option><option>android</option><option>ios</option></select></label><label>Signed manifest JSON<textarea name="manifest" rows="8" maxlength="16384" required></textarea></label><button>Verify manifest</button></form></div>'
    if error:body+='<div class="notice">'+esc(error)+'</div>'
    if result:
        body+='<div class="panel"><h2>'+esc(result["status"].replace("_"," "))+'</h2><p>'+esc(result["version"])+' · '+esc(result["platform"])+' · '+esc(result["artifact"])+'</p><small>BLAKE3</small><pre>'+esc(result["blake3"])+'</pre><p>Package not verified. Use verify-update-package before manual installation.</p></div>'
    return body
