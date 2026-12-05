"""Opt-in encrypted knowledge session for the loopback workspace."""
import json
import pathlib
import secrets
import subprocess
import threading
import time
from urllib.parse import parse_qs
from ide_store import private_file, Locked
from workspace_backup import path_outside_library
from workspace import esc

class Session:
    def __init__(self,binary,path,library,password,idle_seconds=300,*,author_key=None,author_password=None):
        self.binary=pathlib.Path(binary).resolve(strict=True)
        self.path=path_outside_library(path,library)
        private_file(self.path)
        if not 1<=idle_seconds<=3600 or not 12<=len(password)<=1024:
            raise ValueError("invalid private library session")
        if bool(author_key)!=bool(author_password):raise ValueError("author key and password must be paired")
        self.author_key=path_outside_library(author_key,library) if author_key else None
        if self.author_key:
            private_file(self.author_key)
            if self.author_key==self.path or not 12<=len(author_password)<=1024:raise ValueError("invalid author configuration")
        self._key_password=bytearray(author_password or b"")
        self.author=None
        self._password=bytearray(password)
        self._mutex=threading.RLock()
        self._timer=None
        self._deadline=None
        self._generation=0
        self._closed=False
        self._idle=idle_seconds
        try:
            self.query({"action":"status"})
            if self.author_key:
                author=self._run({"action":"author"},write=True)["author_fingerprint"]
                if not valid_id(author):raise ValueError("invalid author fingerprint")
                self.author=author
        except BaseException:
            self.close()
            raise
    def close(self):
        with self._mutex:
            self._closed=True
            self._generation+=1
            if self._timer:self._timer.cancel()
            self._timer=None
            self._deadline=None
            for i in range(len(self._password)):self._password[i]=0
            self._password.clear()
            for i in range(len(self._key_password)):self._key_password[i]=0
            self._key_password.clear()
    @property
    def is_locked(self):
        with self._mutex:
            if self._deadline is not None and time.monotonic()>=self._deadline:self.close()
            return self._closed
    def _expire(self,generation):
        with self._mutex:
            if generation==self._generation:self.close()
    def _arm(self):
        self._generation+=1
        if self._timer:self._timer.cancel()
        self._deadline=time.monotonic()+self._idle
        self._timer=threading.Timer(self._idle,self._expire,(self._generation,))
        self._timer.daemon=True
        self._timer.start()
    def query(self,request):
        if request.get("action")=="publish":
            if not self.author:raise ValueError("private publishing disabled")
            return self._run({"action":"publish","expected_author":self.author,"publication":request["publication"]},write=True)
        if request.get("action") not in ("status","browse","read","search"):raise ValueError("invalid query")
        return self._run(request)
    def _run(self,request,write=False):
        with self._mutex:
            if self.is_locked:raise Locked("Private library locked")
            private_file(self.path)
            raw=json.dumps(request,ensure_ascii=False,separators=(",",":")).encode("utf-8")
            if len(raw)>(1024*1024 if write else 32768):raise ValueError("request too large")
            frame=bytearray(len(self._password).to_bytes(4,"big"))
            frame.extend(self._password)
            args=[str(self.binary),"library-vault-query-pipe",str(self.path)]
            if write:
                private_file(self.author_key)
                frame.extend(len(self._key_password).to_bytes(4,"big"));frame.extend(self._key_password)
                args=[str(self.binary),"library-vault-publish-pipe",str(self.path),str(self.author_key)]
            frame.extend(raw)
            try:
                result=subprocess.run(args,
                                      input=frame,capture_output=True,timeout=120)
                if result.returncode or len(result.stdout)>8*1024*1024:
                    raise ValueError("private library operation rejected")
                response=json.loads(result.stdout)
                self._arm()
                return response
            finally:
                for i in range(len(frame)):frame[i]=0

MAX_FORM=512*1024
def valid_id(value):
    return isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)
def parse(raw,csrf):
    if len(raw)>MAX_FORM:raise ValueError("form too large")
    values=parse_qs(raw.decode("utf-8"),keep_blank_values=True,max_num_fields=8,errors="strict")
    if any(len(v)!=1 for v in values.values()):raise ValueError("duplicate field")
    fields={k:v[0] for k,v in values.items()}
    token=fields.pop("csrf","")
    if not secrets.compare_digest(token.encode("utf-8"),csrf.encode("ascii")):raise PermissionError("csrf")
    action=fields.pop("action","")
    if action=="lock" and not fields:return {"action":"lock"}
    if action=="browse" and set(fields)=={"offset"}:
        offset=int(fields["offset"])
        if not 0<=offset<=8192:raise ValueError("offset")
        return {"action":"browse","offset":offset,"limit":20}
    if action=="read" and set(fields)=={"id"}:
        ident=fields["id"]
        if len(ident)!=64 or any(c not in "0123456789abcdef" for c in ident):raise ValueError("id")
        return {"action":"read","id":ident}
    if action=="search" and set(fields)=={"query"}:
        if not 0<len(fields["query"].encode("utf-8"))<=4096:raise ValueError("query")
        return {"action":"search","query":fields["query"],"limit":20}
    if action=="publish" and set(fields)=={"title","text","parent","source","confirm"}:
        title=fields["title"].strip();text=fields["text"]
        parent=fields["parent"].strip();source=fields["source"].strip()
        if fields["confirm"]!="yes" or not title or len(title.encode("utf-8"))>800 or not text.strip() or len(text.encode("utf-8"))>128*1024 or "\0" in title or "\0" in text:
            raise ValueError("invalid publication")
        if parent and not valid_id(parent):raise ValueError("invalid parent")
        if len(source.encode("utf-8"))>4096 or any(c in source for c in "\0\r\n") or source.startswith("urn:nexus:"):raise ValueError("invalid source")
        return {"action":"publish","publication":{"title":title,"text":text,"parents":[parent] if parent else [],"sources":[source] if source else []}}
    if action=="compose" and set(fields)=={"parent"}:
        if fields["parent"] and not valid_id(fields["parent"]):raise ValueError("invalid parent")
        return {"action":"compose","parent":fields["parent"]}
    raise ValueError("invalid private action")

def form(csrf,action,content):
    return '<form class="fields" method="post" action="/private-library"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><input type="hidden" name="action" value="'+esc(action)+'">'+content+'</form>'

def button(csrf,action,label,**fields):
    return form(csrf,action,''.join('<input type="hidden" name="'+esc(k)+'" value="'+esc(v)+'">' for k,v in fields.items())+'<button>'+esc(label)+'</button>')

def editor(csrf,publication=None):
    data=publication or {}
    parents=data.get("parents",[]);sources=data.get("sources",[])
    return '<section class="panel"><h2>Publish signed knowledge</h2><p>Creates a new immutable revision, not an overwrite. Save a checkpoint first if needed.</p>'+form(csrf,"publish",
        '<label>Title<input name="title" maxlength="200" required value="'+esc(data.get("title",""))+'"></label>'
        '<label>Document<textarea name="text" rows="16" required>'+esc(data.get("text",""))+'</textarea></label>'
        '<label>Parent revision (optional)<input name="parent" maxlength="64" value="'+esc(parents[0] if parents else "")+'"></label>'
        '<label>Declared source (optional)<input name="source" maxlength="1024" value="'+esc(sources[0] if sources else "")+'"></label>'
        '<label><input type="checkbox" name="confirm" value="yes" required> Sign and append this revision to my encrypted library</label><button>Sign and publish</button>')+'</section>'
def rejected_publication(csrf,request,locked):
    data=request["publication"]
    heading="Private library locked" if locked else "Publication not confirmed"
    return '<h1>'+heading+'</h1><p class="notice">Check the library before retrying. Your submitted text is shown below for recovery; the server cannot confirm publication. Copy it before closing.</p><label>Title<input readonly value="'+esc(data["title"])+'"></label><label>Submitted document<textarea readonly rows="16">'+esc(data["text"])+'</textarea></label><a href="/private-library">Return</a>'
def view(session,csrf,request=None,result=None):
    body='<section class="hero"><div class="eyebrow">Private knowledge</div><h1>Encrypted library</h1><p>Signed knowledge in a separately configured encrypted vault.</p></section>'
    if session is None:return body+'<div class="notice">Not configured. Start NEXUS with --signed-library-vault pointing to an existing vault. The ordinary library is separate.</div>'
    if session.is_locked:return body+'<div class="notice">Private library locked. Restart NEXUS from the terminal to unlock.</div>'
    body+='<div class="notice">Local session only. Documents displayed here are plaintext in the browser. Locking cannot erase already displayed pages. No network exchange or attachment export through this screen.</div>'
    body+=button(csrf,"lock","Lock private library")
    body+=form(csrf,"search",'<label>Search private knowledge<input name="query" maxlength="1024" autocomplete="off" required></label><button>Search</button>')
    body+=button(csrf,"browse","Browse signed documents",offset=0)
    if session.author:
        body+='<p>Enabled signing identity: <code>'+esc(session.author)+'</code></p>'+button(csrf,"compose","New signed document",parent="")
    else:body+='<p class="muted">Read-only session. Protected signing key not configured.</p>'
    if request is None:return body
    action=request["action"]
    if action=="compose":
        if session.author:body+=editor(csrf,{"parents":[request["parent"]] if request["parent"] else []})
    elif action=="publish":
        body+='<section class="panel"><h2>'+("Signed revision published" if result["changed"] else "Revision already exists")+'</h2><p>'+esc(result["revision_id"])+'</p>'+button(csrf,"read","Read published revision",id=result["revision_id"])+'</section>'
    elif action in ("browse","search"):
        rows=result["entries"] if action=="browse" else result
        body+='<section class="panel"><h2>'+("Signed revisions" if action=="browse" else "Search results")+'</h2>'
        if not rows:body+='<p>No documents found.</p>'
        for row in rows:
            body+='<article><h3>'+esc(row["title"])+'</h3><p>'+esc(row.get("excerpt",""))+'</p>'
            body+=button(csrf,"read","Read document",id=row["id"])+'</article>'
        if action=="browse":
            offset=result["offset"]
            body+='<p>'+esc(result["total"])+' revisions</p>'
            if offset:body+=button(csrf,"browse","Previous page",offset=max(0,offset-20))
            if offset+20<result["total"]:body+=button(csrf,"browse","Next page",offset=offset+20)
        body+='</section>'
    elif action=="read":
        body+='<section class="panel"><h2>'+esc(result["title"])+'</h2><p>Author fingerprint: <code>'+esc(result["author"])+'</code></p><p>'+esc(result["kind"])+' · '+esc(result["bytes"])+' bytes</p>'
        if result["text"] is not None:body+='<pre>'+esc(result["text"])+'</pre>'
        if result["truncated"]:body+='<p>Preview truncated.</p>'
        body+='<h3>Declared sources</h3><ul>'+''.join('<li>'+esc(s)+'</li>' for s in result["sources"])+'</ul><h3>Parent revisions</h3>'
        if session.author:body+=button(csrf,"compose","Create child revision",parent=result["id"])
        for ident in result["parents"]:body+=button(csrf,"read","Read parent "+ident[:12],id=ident)
        body+='</section>'
    return body

def open_configured(binary,vault,library,idle_minutes,author_key=None):
    from workspace_vault import prompt
    password=prompt(label="Signed library passphrase: ")
    key_password=prompt(label="Protected author key passphrase: ") if author_key else None
    return Session(binary,vault,library,password,idle_minutes*60,author_key=author_key,author_password=key_password)
