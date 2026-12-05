"""Read-only, loopback-only NEXUS browser interface. Python 3 stdlib."""
import argparse
import html
import json
import pathlib
import subprocess
from string import Template
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs
import workspace
import assistant
import translate
import registry
import api
import publishing
import secrets
from resources import resource

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NEXUS Knowledge Library</title>
<style>
body{font:16px system-ui;background:#101827;color:#e6edf5;margin:0}
main{max-width:900px;margin:auto;padding:32px 20px}h1{letter-spacing:.12em}
p{line-height:1.6}form{display:flex;gap:8px}input,button{font:inherit;padding:12px;border-radius:8px;border:1px solid #40536b}
input{flex:1;min-width:0;background:#182638;color:#fff}button{background:#a5e4d4;color:#132525}
article{border:1px solid #35445a;border-radius:12px;padding:18px;margin:14px 0;overflow-wrap:anywhere}
small{color:#a6b6c7}a{color:#a5e4d4}pre{white-space:pre-wrap;overflow-wrap:anywhere}
</style></head><body><main><h1>NEXUS</h1><p>Offline knowledge library · signed revisions · local search</p>
<form action="/" method="get"><input name="q" maxlength="200" placeholder="Search local knowledge" value="$query"><button>Search</button></form>
$content<p><small>Signatures validate authorship relative to keys, not factual truth.</small></p></main></body></html>"""

def document_html(doc):
    esc=lambda value: html.escape(str(value),quote=True)
    heading="<h2>"+esc(doc["title"])+"</h2><small>Author fingerprint: "+esc(doc["author"])+"</small>"
    if doc["kind"]=="text":
        body="<article><pre>"+esc(doc["text"])+"</pre></article>"
        if doc["truncated"]: body+="<p>Preview truncated to 100,000 characters.</p>"
    else:
        body="<p>"+esc(doc["kind"])+" · "+esc(doc["bytes"])+" bytes. Use the CLI to extract attachments.</p>"
    sources="".join("<li>"+esc(source)+"</li>" for source in doc["sources"])
    parents="".join('<li><a href="/document?id='+esc(parent)+'">'+esc(parent)+'</a></li>' for parent in doc["parents"] if len(parent)==64 and all(c in "0123456789abcdef" for c in parent))
    return '<p><a href="/">Back</a></p>'+heading+body+"<h3>Declared sources</h3><ul>"+sources+"</ul><h3>Parent revisions</h3><ul>"+parents+"</ul>"

def make_handler(binary, library, model=None, model_registry=None, embedding_index=None, embedding_model=None, publish_key=None, trust_policy=None, trusted_only=False):
    if trusted_only and trust_policy is None:raise ValueError("trusted-only requires policy")
    signing_key=publishing.key_path(publish_key,library) if publish_key else None
    csrf=secrets.token_hex(32)
    if bool(embedding_index)!=bool(embedding_model):raise ValueError("embedding options must be paired")
    registry_root=pathlib.Path(model_registry) if model_registry is not None else pathlib.Path(library).parent/"models"
    def run(*args):
        completed = subprocess.run([str(binary), *args], capture_output=True, timeout=20, check=True, text=True,encoding="utf-8")
        return json.loads(completed.stdout)
    version=subprocess.run([str(binary),"version"],capture_output=True,text=True,encoding="utf-8",check=True,timeout=10).stdout.strip()
    def report(*args):
        p=subprocess.run([str(binary),*args],capture_output=True,text=True,encoding="utf-8",timeout=30)
        return json.loads(p.stdout)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Avoid recording query strings, document IDs or local model questions.
            return
        def api_response(self,status,payload):
            body=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8")
            if len(body)>8*1024*1024:
                status=413
                body=b'{"error":"response exceeds API limit"}'
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)
        def do_POST(self):
            allowed_hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
            host=self.headers.get("Host")
            if self.path!="/compose" or signing_key is None:
                self.send_error(404)
                return
            if host not in allowed_hosts or self.headers.get("Origin")!="http://"+host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                self.send_error(403)
                return
            if self.headers.get_content_type()!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding"):
                self.send_error(415)
                return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=publishing.MAX_BODY:raise ValueError("invalid body length")
                self.connection.settimeout(15)
                raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError("incomplete body")
                fields=publishing.parse(raw)
                if not publishing.ID.fullmatch(fields.get("csrf","")) or not secrets.compare_digest(fields["csrf"],csrf):
                    self.send_error(403)
                    return
                ident=publishing.publish(binary,library,signing_key,fields)
            except (OSError,ValueError,subprocess.SubprocessError):
                self.send_error(400,"Publication failed")
                return
            self.send_response(303)
            self.send_header("Location","/document?id="+ident)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length","0")
            self.end_headers()
        def do_GET(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}:
                self.send_error(403)
                return
            parsed=urlsplit(self.path)
            if len(self.path)>16384:
                self.send_error(414)
                return
            try:params=parse_qs(parsed.query,max_num_fields=32)
            except ValueError:
                self.send_error(400)
                return
            if parsed.path.startswith("/api/"):
                if self.headers.get("Sec-Fetch-Site")=="cross-site":
                    self.api_response(403,{"error":"cross-site access denied"})
                    return
                try:payload=api.dispatch(parsed.path,params,run,report,library,version)
                except api.BadRequest as e:self.api_response(400,{"error":str(e)})
                except KeyError:self.api_response(404,{"error":"unknown API endpoint"})
                except (OSError,ValueError,subprocess.SubprocessError):self.api_response(503,{"error":"local engine unavailable"})
                else:self.api_response(200,payload)
                return
            q=params.get("q",[""])[0][:200]
            try:
                route=parsed.path
                if route=="/" and not q.strip():
                    content=workspace.overview(run("browse",str(library),"0","6"),run("heads",str(library)))
                    title="Overview"
                elif route in ("/","/library"):
                    offset=int(params.get("offset",["0"])[0])
                    if offset<0 or offset>1000000:raise ValueError("offset")
                    mode=params.get("mode",["lexical"])[0]
                    if mode not in ("lexical","vector"):raise ValueError("unknown search mode")
                    search_cmd="search-vector" if mode=="vector" else "search"
                    data={"entries":run(search_cmd,str(library),q)} if q.strip() else run("browse",str(library),str(offset),"20")
                    content=workspace.library(data,q,offset,mode)
                    title="Library"
                elif route=="/assistant":
                    content=workspace.assistant_view(q,assistant.answer(binary,library,q,model,embedding_index,embedding_model,trust_policy=trust_policy,trusted_only=trusted_only) if q.strip() else None,model,embedding_model)
                    title="Assistant"
                elif route=="/verification":
                    fields={k:params[k][0] for k in ("expr","expected") if k in params}
                    result=None
                    error=None
                    if fields:
                        try:
                            expr=fields.get("expr","")
                            expected=fields.get("expected","")
                            if len(expr)>4096 or len(expected)>24:raise ValueError("limit")
                            result=report("verify-arithmetic",expr,expected)
                        except (ValueError,subprocess.SubprocessError):error="Invalid expression or expected integer."
                    content=workspace.verification(fields,result,error)
                    title="Verification"
                elif route=="/integrity":
                    content=workspace.integrity(report("audit",str(library)))
                    title="Integrity"
                elif route=="/translate":
                    fields={k:params[k][0] for k in ("source","target","text") if k in params}
                    result=None
                    error=None
                    if fields:
                        try:
                            book=translate.load(resource("examples/phrasebook.json"))
                            result=translate.translate(book,fields.get("text",""),fields.get("source","fr"),fields.get("target","sw"))
                        except (ValueError,OSError):
                            error="Invalid request or phrasebook unavailable."
                    content=workspace.translation_view(fields,result,error)
                    title="Translate"
                elif route=="/compose" and signing_key is not None:
                    content=workspace.compose(csrf)
                    title="Publish"
                elif route=="/models":
                    content=workspace.models(registry.inventory(registry_root),registry.active(registry_root))
                    title="AI models"
                elif route=="/network":
                    content=workspace.network()
                    title="Network"
                elif route=="/experiment":
                    rid=api.one(params,"id","")
                    if not api.ID.fullmatch(rid):self.send_error(400);return
                    content=workspace.experiment_view(report("reproduce",str(library),rid))
                    title="Experiment"
                elif parsed.path in ("/revision","/document","/provenance"):
                    rid=params.get("id",[""])[0]
                    if len(rid)!=64 or any(c not in "0123456789abcdef" for c in rid):
                        self.send_error(400)
                        return
                    title="Document" if parsed.path=="/document" else ("Provenance" if parsed.path=="/provenance" else "Revision")
                    if parsed.path=="/provenance":
                        content=workspace.provenance(run("trace",str(library),rid))
                    elif parsed.path=="/document":
                        doc=run("read-document",str(library),rid)
                        content=document_html(doc)+'<p><a href="/provenance?id='+rid+'">Trace provenance</a></p>'
                        if "urn:nexus:experiment:arithmetic-v1" in doc["sources"]:
                            content+='<p><a class="btn" href="/experiment?id='+rid+'">Reproduce signed experiment</a></p>'
                    else:
                        content='<p><a href="/">Back</a></p><pre>'+html.escape(json.dumps(run("inspect",str(library),rid),indent=2,ensure_ascii=False))+'</pre>'
                else:
                    self.send_error(404)
                    return
                body=workspace.page(title,route,content,version,publishing_enabled=signing_key is not None).encode()
            except (OSError,ValueError,subprocess.SubprocessError):
                self.send_error(503,"Local library unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","same-origin" if route=="/compose" else "no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(body)
    return Handler

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--binary",required=True,type=pathlib.Path)
    parser.add_argument("--library",required=True,type=pathlib.Path)
    parser.add_argument("--port",type=int,default=8080)
    parser.add_argument("--model",help="Optional installed local Ollama model; no cloud requests")
    parser.add_argument("--model-registry",type=pathlib.Path,help="Local model registry directory")
    parser.add_argument("--embedding-index",type=pathlib.Path)
    parser.add_argument("--embedding-model")
    parser.add_argument("--publish-key",type=pathlib.Path,help="Explicitly enable local signing using a dedicated raw key")
    parser.add_argument("--trust-policy",type=pathlib.Path)
    parser.add_argument("--trusted-only",action="store_true")
    args=parser.parse_args()
    server=HTTPServer(("127.0.0.1",args.port),make_handler(args.binary.resolve(strict=True),args.library.resolve(),args.model,args.model_registry,args.embedding_index,args.embedding_model,args.publish_key,args.trust_policy,args.trusted_only))
    print(f"NEXUS Hub: http://127.0.0.1:{server.server_port}")
    server.serve_forever()

if __name__=="__main__":
    main()
