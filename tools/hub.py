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
import classifier
import api
import publishing
import secrets
import time
import ide_store
import ide_view
import security_center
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

import private_library

def make_handler(binary, library, model=None, model_registry=None, embedding_index=None, embedding_model=None, publish_key=None, trust_policy=None, trusted_only=False, workspace_db=None, peer_registry=None, workspace_store=None, signed_library_session=None):
    if peer_registry is not None:
        peer_registry=pathlib.Path(peer_registry).absolute()
        if peer_registry.is_symlink() or not peer_registry.is_file() or peer_registry.resolve().is_relative_to(pathlib.Path(library).resolve()):raise ValueError("peer registry must be a private regular file outside the library")
        peer_registry=peer_registry.resolve()
    if workspace_store is not None and workspace_db is not None:raise ValueError("choose one workspace storage mode")
    ide=workspace_store if workspace_store is not None else (ide_store.Store(workspace_db,library) if workspace_db else None)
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
    def security_report():
        return security_center.status(ide,publishing=signing_key is not None,signing_key=signing_key,
                                      trust_policy=trust_policy is not None,trusted_only=trusted_only,
                                      peers=peer_registry is not None,private_library=signed_library_session)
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
        def html_response(self,status,body,route):
            data=body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","same-origin" if route in ("/compose","/ide","/ide/edit","/ide/history","/updates","/security","/private-library") else "no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(data)
        def reject_post(self,status):
            # For a small ordinary request, discard the unread body before closing
            # so the client can reliably receive the rejection (not a TCP reset).
            # Never parse or execute rejected content; cap both bytes and time.
            try:
                length=int(self.headers.get("Content-Length","0"))
                if 0<length<=65536 and not self.headers.get("Transfer-Encoding"):
                    end=time.monotonic()+1
                    while length:
                        remaining=end-time.monotonic()
                        if remaining<=0:break
                        self.connection.settimeout(remaining)
                        chunk=self.rfile.read1(min(length,8192))
                        if not chunk:break
                        length-=len(chunk)
            except (OSError,ValueError):pass
            self.connection.settimeout(2)
            self.close_connection=True
            self.send_error(status)
        def vault_locked(self, submitted=None):
            content='<h1>Workspace vault locked</h1><p class="notice">Restart NEXUS from the terminal and enter your passphrase to unlock. The vault has not been opened.</p>'
            # Reflect only the text supplied in this rejected, CSRF-checked request.
            # Never read saved content or persist the unsaved text while locked.
            if submitted is not None:
                content+='<p class="notice">Your edit was not saved. Copy your submitted text before closing this page. It has not been written to the vault.</p>'
                content+='<label>Submitted title<input readonly value="'+workspace.esc(submitted.get("title",""))+'"></label>'
                content+='<label>Submitted text<textarea readonly rows="20">'+workspace.esc(submitted.get("body",""))+'</textarea></label>'
            self.html_response(423,workspace.page("Vault locked","/ide",content,version,publishing_enabled=signing_key is not None,ide_enabled=True),"/ide")
        def ide_post(self):
            if ide is None:self.reject_post(404);return
            host=self.headers.get("Host")
            if host not in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"} or self.headers.get("Origin")!="http://"+host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                self.reject_post(403);return
            if self.headers.get_content_type()!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding"):
                self.reject_post(415);return
            fields={}
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=ide_view.MAX_FORM:raise ValueError("invalid form size")
                self.connection.settimeout(15);raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError("incomplete form")
                fields=ide_view.parse(raw)
                token=fields.get("csrf","")
                if not publishing.ID.fullmatch(token) or not secrets.compare_digest(token,csrf):self.send_error(403);return
                action=fields.get("action")
                if action=="lock-vault" and workspace_store is not None and hasattr(ide,"close"):
                    if set(fields)!={"action","csrf"}:raise ValueError("invalid lock form")
                    ide.close();location="/ide"
                elif action=="project":
                    project=ide.create_project(fields["name"]);location="/ide?project="+project
                elif action=="save":
                    key=ide.save(fields["project"],fields["title"],fields["body"],fields.get("id") or None,int(fields["version"]))
                    location="/ide/edit?id="+key
                elif action=="restore-version":
                    key=fields["id"];ide.restore_revision(key,int(fields["version"]),int(fields["previous"]));location="/ide/edit?id="+key
                elif action in ("archive","restore"):
                    key=fields["id"];ide.archive(key,int(fields["version"]),action=="archive")
                    location="/ide/edit?id="+key
                else:raise ValueError("unknown action")
            except ide_store.Locked:
                self.vault_locked(fields if fields.get("action")=="save" else None);return
            except ide_store.Conflict as e:
                if fields.get("action")=="save":
                    content='<h1>Edit conflict</h1><div class="notice">'+workspace.esc(str(e))+' Copy your submitted text before reopening.</div><p>'+workspace.esc(fields["title"])+'</p><pre>'+workspace.esc(fields["body"])+'</pre><p><a href="'+workspace.url("/ide/edit",id=fields["id"])+'">Reopen current document</a></p>'
                else:content='<div class="notice">Document changed. <a href="/ide">Reopen workspace</a>.</div>'
                self.html_response(409,workspace.page("Edit conflict","/ide",content,version,publishing_enabled=signing_key is not None,ide_enabled=True),"/ide");return
            except (KeyError,ValueError,OSError,ide_store.sqlite3.Error):
                self.send_error(400,"Workspace operation rejected");return
            self.send_response(303);self.send_header("Location",location);self.send_header("Cache-Control","no-store");self.send_header("Content-Length","0");self.end_headers()
        def update_post(self):
            host=self.headers.get("Host")
            if host not in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"} or self.headers.get("Origin")!="http://"+host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                self.reject_post(403);return
            if self.headers.get_content_type()!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding"):
                self.reject_post(415);return
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=65536:raise ValueError("size")
                self.connection.settimeout(15);raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError("incomplete")
                form=parse_qs(raw.decode("utf-8"),max_num_fields=4,keep_blank_values=True,errors="strict")
                if set(form)!={"csrf","signer","platform","manifest"} or any(len(v)!=1 for v in form.values()):raise ValueError("form")
                if not secrets.compare_digest(form["csrf"][0],csrf):self.send_error(403);return
                signer,platform,manifest=(form[k][0] for k in ("signer","platform","manifest"))
                if not api.ID.fullmatch(signer) or platform not in ("windows","linux","macos","web","android","ios") or len(manifest.encode("utf-8"))>16384:raise ValueError("manifest")
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    path=pathlib.Path(tmp)/"manifest.json";path.write_bytes(manifest.encode("utf-8"))
                    checked=run("check-update",str(path),signer,version,platform)
                content=workspace.updates(version,csrf,checked)
            except (OSError,ValueError,subprocess.SubprocessError):
                self.html_response(400,workspace.page("Updates","/updates",workspace.updates(version,csrf,error="Invalid or untrusted update manifest."),version,publishing_enabled=signing_key is not None,ide_enabled=ide is not None),"/updates");return
            self.html_response(200,workspace.page("Updates","/updates",content,version,publishing_enabled=signing_key is not None,ide_enabled=ide is not None),"/updates")
        def private_library_post(self):
            if signed_library_session is None:self.reject_post(404);return
            host=self.headers.get("Host")
            if host not in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"} or self.headers.get("Origin")!="http://"+host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                self.reject_post(403);return
            upload=self.path=="/private-library/upload"
            expected="multipart/form-data" if upload else "application/x-www-form-urlencoded"
            if self.headers.get_content_type()!=expected or self.headers.get("Transfer-Encoding"):
                self.reject_post(415);return
            request=None
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=(private_library.MAX_UPLOAD if upload else private_library.MAX_FORM):raise ValueError("form size")
                self.connection.settimeout(15);raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError("incomplete form")
                if upload:
                    metadata,data=private_library.parse_upload(self.headers["Content-Type"],raw,csrf)
                    result=signed_library_session.attach(metadata,data)
                    request={"action":"publish"}
                    content=private_library.view(signed_library_session,csrf,request,result,private_model=model)
                else:request=private_library.parse(raw,csrf)
                if upload:pass
                elif request["action"]=="download":
                    data=signed_library_session.download(request["id"])
                    self.send_response(200)
                    self.send_header("Content-Type","application/octet-stream")
                    self.send_header("Content-Disposition",'attachment; filename="nexus-'+request["id"][:16]+'.bin"')
                    self.send_header("Content-Length",str(len(data)))
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Referrer-Policy","no-referrer")
                    self.send_header("X-Content-Type-Options","nosniff")
                    self.send_header("Content-Security-Policy","default-src 'none'; sandbox")
                    self.end_headers();self.wfile.write(data);return
                elif request["action"]=="lock":
                    signed_library_session.close()
                    content=private_library.view(signed_library_session,csrf,private_model=model)
                elif request["action"]=="ask":
                    import private_ai
                    result=private_ai.answer(signed_library_session,request["question"],policy_loader=private_library.load_trust_policy,policy_path=trust_policy,trusted_only=trusted_only,model=model,use_model=request["use_model"])
                    content=private_library.view(signed_library_session,csrf,request,result,private_model=model)
                elif request["action"]=="compose":
                    if signed_library_session.is_locked:raise ide_store.Locked("locked")
                    if not signed_library_session.author:raise ValueError("private publishing disabled")
                    content=private_library.view(signed_library_session,csrf,request,private_model=model)
                else:
                    result=signed_library_session.query(request)
                    result=private_library.trust_summary(result,request["action"],trust_policy)
                    content=private_library.view(signed_library_session,csrf,request,result,private_model=model)
                status=200
            except PermissionError:
                self.send_error(403);return
            except ide_store.Locked:
                status=423;content=private_library.rejected_publication(csrf,request,True) if request and request.get("publication") is not None else private_library.view(signed_library_session,csrf,private_model=model)
            except (OSError,ValueError,subprocess.SubprocessError):
                status=400;content=private_library.rejected_publication(csrf,request,False) if request and request.get("publication") is not None else '<h1>Private operation rejected</h1><p>Check the vault and try again.</p><a href="/private-library">Return</a>'
            self.html_response(status,workspace.page("Encrypted library","/private-library",content,version,publishing_enabled=signing_key is not None,ide_enabled=ide is not None),"/private-library")
        def do_POST(self):
            if self.path in ("/private-library","/private-library/upload"):return self.private_library_post()
            if self.path=="/updates":return self.update_post()
            if self.path=="/ide":return self.ide_post()
            allowed_hosts={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
            host=self.headers.get("Host")
            if self.path!="/compose" or signing_key is None:
                self.reject_post(404)
                return
            if host not in allowed_hosts or self.headers.get("Origin")!="http://"+host or self.headers.get("Sec-Fetch-Site")=="cross-site":
                self.reject_post(403)
                return
            if self.headers.get_content_type()!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding"):
                self.reject_post(415)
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
                try:
                    if parsed.path=="/api/v1/security":
                        if params or parsed.query:raise api.BadRequest("security report does not accept parameters")
                        payload=security_report()
                    else:payload=api.dispatch(parsed.path,params,run,report,library,version)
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
                    scientific=params.get("science",[""])[0]
                    science_result=None
                    science_error=None
                    if scientific:
                        try:
                            if len(scientific)>4096:raise ValueError("limit")
                            science_result=subprocess.run([str(binary),"scientific",scientific],check=True,capture_output=True,encoding="utf-8",timeout=10).stdout.strip()
                        except (ValueError,OSError,subprocess.SubprocessError):science_error="Invalid scientific expression or overflow."
                    content=workspace.verification(fields,result,error,scientific,science_result,science_error)
                    title="Verification"
                elif route=="/private-library":
                    if self.headers.get("Sec-Fetch-Site")=="cross-site":
                        self.send_error(403);return
                    if parsed.query:
                        self.send_error(400);return
                    content=private_library.view(signed_library_session,csrf,private_model=model)
                    title="Encrypted library"
                elif route=="/security":
                    if self.headers.get("Sec-Fetch-Site")=="cross-site":
                        self.send_error(403);return
                    if params or parsed.query:raise ValueError("security page does not accept parameters")
                    content=security_center.view(security_report(),csrf)
                    title="Security center"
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
                elif route=="/ide" and ide is not None:
                    content=ide_view.explorer(ide,csrf,api.one(params,"project",""),q,api.one(params,"archived","0")=="1")
                    title="Projects"
                elif route=="/ide/history" and ide is not None:
                    selected=api.one(params,"previous","")
                    content=ide_view.history_view(ide,csrf,api.one(params,"id",""),int(selected) if selected else None)
                    title="Version history"
                elif route=="/ide/edit" and ide is not None:
                    content=ide_view.editor(ide,csrf,api.one(params,"project",""),api.one(params,"id",""),publishing_enabled=signing_key is not None)
                    title="Editor"
                elif route=="/compose" and signing_key is not None:
                    draft=api.one(params,"draft","")
                    content=workspace.compose(csrf,ide.read(draft) if draft and ide is not None else None)
                    title="Publish"
                elif route=="/models":
                    query=api.one(params,"classify","");classification=None
                    if query.strip():
                        try:classification=classifier.classify(registry_root,query)
                        except (OSError,ValueError,KeyError,TypeError):classification={"message":"No approved classifier available or input rejected."}
                    content=workspace.models(registry.inventory(registry_root),registry.active(registry_root),classification)
                    title="AI models"
                elif route=="/updates":
                    content=workspace.updates(version,csrf)
                    title="Updates"
                elif route=="/network":
                    rows=run("peer-list",str(peer_registry)) if peer_registry is not None else None
                    content=workspace.network(rows)
                    title="Network"
                elif route=="/quote":
                    rid=api.one(params,"id","");quote=api.one(params,"quote","")
                    if not api.ID.fullmatch(rid) or len(quote.encode("utf-8"))>8192:self.send_error(400);return
                    result=run("quote-evidence",str(library),rid,quote) if quote.strip() else None
                    content=workspace.quote_view(rid,quote,result)
                    title="Quotation verification"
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
                        if doc["kind"]=="text":content+='<p><a href="/quote?id='+rid+'">Verify a literal quotation</a></p>'
                        if "urn:nexus:experiment:arithmetic-v1" in doc["sources"]:
                            content+='<p><a class="btn" href="/experiment?id='+rid+'">Reproduce signed experiment</a></p>'
                    else:
                        content='<p><a href="/">Back</a></p><pre>'+html.escape(json.dumps(run("inspect",str(library),rid),indent=2,ensure_ascii=False))+'</pre>'
                else:
                    self.send_error(404)
                    return
                if route in ("/ide","/ide/edit","/ide/history") and workspace_store is not None and hasattr(ide,"close"):
                    content=ide_view.form(csrf,"lock-vault",'<p class="muted">Save edits before locking. Unsaved text in other tabs is not saved automatically.</p><button>Lock private workspace</button>')+content
                body=workspace.page(title,route,content,version,publishing_enabled=signing_key is not None,ide_enabled=ide is not None)
            except ide_store.Locked:
                self.vault_locked();return
            except (OSError,ValueError,subprocess.SubprocessError,ide_store.sqlite3.Error):
                self.send_error(503,"Local library unavailable")
                return
            self.html_response(200,body,route)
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
    parser.add_argument("--workspace-db",type=pathlib.Path,help="Enable private editable project workspace")
    parser.add_argument("--peer-registry",type=pathlib.Path,help="Optional read-only display of an existing local device registry")
    parser.add_argument("--signed-library-vault",type=pathlib.Path)
    parser.add_argument("--signed-library-author-key",type=pathlib.Path)
    parser.add_argument("--signed-library-idle-minutes",type=int,default=5)
    args=parser.parse_args()
    if not 1<=args.signed_library_idle_minutes<=60:parser.error("invalid private library timeout")
    if args.signed_library_author_key and not args.signed_library_vault:parser.error("author key requires signed library vault")
    private=None
    if args.signed_library_vault:
        private=private_library.open_configured(args.binary,args.signed_library_vault,args.library,args.signed_library_idle_minutes,args.signed_library_author_key)
    server=HTTPServer(("127.0.0.1",args.port),make_handler(args.binary.resolve(strict=True),args.library.resolve(),args.model,args.model_registry,args.embedding_index,args.embedding_model,args.publish_key,args.trust_policy,args.trusted_only,args.workspace_db,args.peer_registry,signed_library_session=private))
    print(f"NEXUS Hub: http://127.0.0.1:{server.server_port}")
    try:server.serve_forever()
    finally:
        server.server_close()
        if private:private.close()

if __name__=="__main__":
    main()
