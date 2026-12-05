"""Opt-in encrypted knowledge session for the loopback workspace."""
import json
from email import policy
from email.parser import BytesParser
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
        if request.get("action") not in ("status","browse","read","search","provenance","quote","compare","compare_field"):raise ValueError("invalid query")
        return self._run(request)
    def attach(self,metadata,data):
        if not self.author:raise ValueError("private publishing disabled")
        if len(data)>MAX_ATTACHMENT:raise ValueError("attachment too large")
        request=dict(metadata,expected_author=self.author)
        raw=json.dumps(request,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        if len(raw)>32768:raise ValueError("metadata too large")
        return self._binary("library-vault-attach-pipe",raw,data,write=True)
    def download(self,ident):
        if not valid_id(ident):raise ValueError("invalid attachment ID")
        return self._binary("library-vault-attachment-pipe",ident.encode("ascii"),b"",write=False)
    def _binary(self,command,raw,data,*,write):
        with self._mutex:
            if self.is_locked:raise Locked("Private library locked")
            private_file(self.path)
            frame=bytearray()
            try:
                frame.extend(len(self._password).to_bytes(4,"big"));frame.extend(self._password)
                args=[str(self.binary),command,str(self.path)]
                if write:
                    private_file(self.author_key)
                    args.append(str(self.author_key))
                    frame.extend(len(self._key_password).to_bytes(4,"big"));frame.extend(self._key_password)
                    frame.extend(len(raw).to_bytes(4,"big"))
                frame.extend(raw);frame.extend(data)
                result=subprocess.run(args,input=frame,capture_output=True,timeout=120)
                if result.returncode or len(result.stdout)>MAX_ATTACHMENT:raise ValueError("attachment operation rejected")
                response=json.loads(result.stdout) if write else result.stdout
                self._arm()
                return response
            finally:
                for i in range(len(frame)):frame[i]=0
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

MAX_ATTACHMENT=8*1024*1024
MAX_UPLOAD=MAX_ATTACHMENT+65536
MAX_FORM=512*1024
def parse_upload(content_type,raw,csrf):
    # Browser multipart only. Do not use cgi, temporary files, client filenames,
    # nested MIME, or content-transfer decoding for untrusted uploads.
    if len(raw)>MAX_UPLOAD or len(content_type)>256 or "\r" in content_type or "\n" in content_type:
        raise ValueError("invalid multipart request")
    message=BytesParser(policy=policy.default).parsebytes(b"Content-Type: "+content_type.encode("ascii")+b"\r\nMIME-Version: 1.0\r\n\r\n"+raw)
    if message.get_content_type()!="multipart/form-data" or not message.is_multipart() or message.defects:
        raise ValueError("invalid multipart")
    parts=list(message.iter_parts())
    if len(parts)!=5:raise ValueError("invalid upload fields")
    fields={}
    for part in parts:
        if part.is_multipart() or part.defects or part.get_content_disposition()!="form-data" or part.get("Content-Transfer-Encoding") is not None:
            raise ValueError("invalid upload part")
        name=part.get_param("name",header="content-disposition")
        if name not in ("csrf","title","parent","confirm","file") or name in fields:
            raise ValueError("invalid upload field")
        data=part.get_payload(decode=True)
        if not isinstance(data,bytes):raise ValueError("invalid part")
        if name=="file":
            if part.get_filename() is None or len(data)>MAX_ATTACHMENT:raise ValueError("invalid attachment")
            fields[name]=data
        else:
            if part.get_filename() is not None or len(data)>4096:raise ValueError("invalid metadata")
            fields[name]=data.decode("utf-8","strict")
    if not secrets.compare_digest(fields["csrf"].encode("utf-8"),csrf.encode("ascii")):raise PermissionError("csrf")
    title=fields["title"].strip();parent=fields["parent"].strip()
    if fields["confirm"]!="yes" or not title or len(title.encode("utf-8"))>800 or "\0" in title or (parent and not valid_id(parent)):
        raise ValueError("invalid attachment metadata")
    return {"title":title,"parents":[parent] if parent else []},fields["file"]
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
    if action in ("read","download","provenance") and set(fields)=={"id"}:
        ident=fields["id"]
        if len(ident)!=64 or any(c not in "0123456789abcdef" for c in ident):raise ValueError("id")
        return {"action":action,"id":ident}
    if action=="ask" and set(fields) in ({"question"},{"question","local_model"}):
        question=fields["question"]
        if not question.strip() or len(question.encode("utf-8"))>2000 or fields.get("local_model","yes")!="yes":raise ValueError("invalid private question")
        return {"action":"ask","question":question,"use_model":"local_model" in fields}
    if action=="compare_field" and set(fields) in ({"before","after","label"},{"before","after","label","context_label"}):
        label=fields["label"]
        context=fields.get("context_label","")
        def valid_label(value):
            return bool(value) and len(value.encode("utf-8"))<=256 and value.strip()==value and ":" not in value and not any(ord(c)<32 or 127<=ord(c)<=159 for c in value)
        if not valid_id(fields["before"]) or not valid_id(fields["after"]) or not valid_label(label) or (context and (not valid_label(context) or context==label)):
            raise ValueError("invalid field comparison")
        request={"action":"compare_field","before":fields["before"],"after":fields["after"],"label":label}
        if context:request["context_label"]=context
        return request
    if action=="compare" and set(fields)=={"before","after"}:
        if not valid_id(fields["before"]) or not valid_id(fields["after"]):raise ValueError("invalid comparison IDs")
        return {"action":"compare","before":fields["before"],"after":fields["after"]}
    if action=="quote" and set(fields)=={"id","quote"}:
        if not valid_id(fields["id"]) or not fields["quote"].strip() or len(fields["quote"].encode("utf-8"))>8192:
            raise ValueError("invalid quotation")
        return {"action":"quote","id":fields["id"],"quote":fields["quote"]}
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

def attachment_form(csrf):
    return '<section class="panel"><h2>Publish private attachment</h2><p>Up to 8 MiB per upload. File name and MIME type are not trusted or retained. The title is signed.</p><form method="post" enctype="multipart/form-data" action="/private-library/upload" class="fields"><input type="hidden" name="csrf" value="'+esc(csrf)+'"><label>Title<input name="title" maxlength="200" required></label><label>Parent revision (optional)<input name="parent" maxlength="64"></label><label>File<input type="file" name="file" required></label><label><input type="checkbox" name="confirm" value="yes" required> Sign and store this file in the encrypted library</label><button>Upload signed attachment</button></form></section>'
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
def load_trust_policy(policy_path):
    """Bounded read of the explicitly configured policy."""
    policy=None
    state="not configured"
    if policy_path is not None:
        try:
            path=pathlib.Path(policy_path)
            private_file(path)
            with path.open("rb") as stream:raw=stream.read(1024*1024+1)
            if len(raw)>1024*1024:raise ValueError("policy size")
            def unique(pairs):
                out={}
                for k,value in pairs:
                    if k in out:raise ValueError("duplicate policy field")
                    out[k]=value
                return out
            parsed=json.loads(raw,object_pairs_hook=unique)
            if not isinstance(parsed,dict) or set(parsed)!={"authors"} or not isinstance(parsed["authors"],dict):
                raise ValueError("invalid policy")
            policy=parsed["authors"]
            if any(not valid_id(k) or not isinstance(value,str) or value not in ("trusted","blocked","unknown") for k,value in policy.items()):
                raise ValueError("invalid policy entry")
            state="configured"
        except (OSError,ValueError,RecursionError):
            state="unavailable"
            policy=None
    return policy,state

def trust_summary(result,action,policy_path):
    if action not in ("provenance","quote"):return result
    result=dict(result)
    policy,state=load_trust_policy(policy_path)
    def status(fingerprint):
        return policy.get(fingerprint,"unknown") if policy is not None else "not assessed"
    result["policy_state"]=state
    if action=="provenance":
        result["authors"]=[dict(author,trust_status=status(author["fingerprint"])) for author in result["authors"]]
        counts={name:0 for name in ("trusted","blocked","unknown","not assessed")}
        for author in result["authors"]:counts[author["trust_status"]]+=author["revisions"]
        result["trust_counts"]=counts
    else:result["author_trust_status"]=status(result["source_author"])
    return result

def view(session,csrf,request=None,result=None,*,private_model=None):
    body='<section class="hero"><div class="eyebrow">Private knowledge</div><h1>Encrypted library</h1><p>Signed knowledge in a separately configured encrypted vault.</p></section>'
    if session is None:return body+'<div class="notice">Not configured. Start NEXUS with --signed-library-vault pointing to an existing vault. The ordinary library is separate.</div>'
    if session.is_locked:return body+'<div class="notice">Private library locked. Restart NEXUS from the terminal to unlock.</div>'
    body+='<div class="notice">Local session only. Documents displayed here are plaintext in the browser. Locking cannot erase already displayed pages. No network exchange through this screen. Explicit downloads are plaintext files.</div>'
    body+=button(csrf,"lock","Lock private library")
    body+=form(csrf,"search",'<label>Search private knowledge<input name="query" maxlength="1024" autocomplete="off" required></label><button>Search</button>')
    body+=button(csrf,"browse","Browse signed documents",offset=0)
    consent='<label><input type="checkbox" name="local_model" value="yes"> Send selected private excerpts and question to configured Ollama service ('+esc(private_model)+'). Only enable if you trust its model and offline configuration.</label>' if private_model else ""
    body+=form(csrf,"ask",'<label>Ask private knowledge<textarea name="question" maxlength="1000" autocomplete="off" required></textarea></label>'+consent+'<button>Find authenticated evidence</button>')
    if session.author:
        body+='<p>Enabled signing identity: <code>'+esc(session.author)+'</code></p>'+button(csrf,"compose","New signed document",parent="")
        body+=attachment_form(csrf)
    else:body+='<p class="muted">Read-only session. Protected signing key not configured.</p>'
    if request is None:return body
    action=request["action"]
    if action=="compose":
        if session.author:body+=editor(csrf,{"parents":[request["parent"]] if request["parent"] else []})
    elif action=="ask":
        body+='<section class="panel"><h2>Private evidence assistant</h2><p>Mode: '+esc(result["mode"])+'</p>'
        if not result["sources"]:body+='<p>No usable evidence selected. Insufficient evidence to answer.</p>'
        for source in result["sources"]:
            body+='<article><h3>'+esc(source["title"])+'</h3><p>Author: <code>'+esc(source["author"])+'</code> · Trust '+esc(source["trust"])+' · Byte offset '+esc(source["offset"])+'</p><pre>'+esc(source["excerpt"])+'</pre>'+button(csrf,"read","Read signed source",id=source["id"])+'</article>'
        body+='<div class="notice">Verbatim evidence only. A local model may select excerpts, but cannot establish relevance or factual truth. No automatic training or saved conversation.</div></section>'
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
    elif action=="compare_field":
        verdict={"literal_agreement":"Literal values agree","potential_discrepancy":"Potential discrepancy: literal values differ","inconclusive":"Inconclusive: unique values unavailable","context_mismatch":"Not comparable: declared contexts differ","context_unavailable":"Inconclusive: declared context unavailable","numeric_agreement":"Exact normalized values agree","numeric_discrepancy":"Potential discrepancy: normalized values differ","incompatible_dimensions":"Not comparable: incompatible measurement dimensions","temporal_agreement":"Exact calendar intervals agree","temporal_overlap":"Calendar intervals overlap but differ","temporal_disjoint":"Calendar intervals are disjoint","uncertainty_equal":"Declared uncertainty intervals agree","uncertainty_overlap":"Declared uncertainty intervals overlap","uncertainty_disjoint":"Declared uncertainty intervals are disjoint","uncertainty_incompatible":"Not comparable: incompatible uncertainty dimensions"}
        body+='<section class="panel"><h2>Structured claim review</h2><p>Field: '+esc(result["field"])+'</p><h3>'+esc(verdict[result["verdict"]])+'</h3>'
        for key,title in (("before","Before"),("after","After")):
            evidence=result[key]
            body+='<h3>'+title+'</h3><p>Author: <code>'+esc(evidence["author"])+'</code></p><p>Field status: '+esc(evidence["status"])+' · Matches: '+esc(evidence["occurrences"])+'</p>'
            if evidence["line"] is not None:body+='<p>Line '+esc(evidence["line"])+'</p><pre>'+esc(evidence["excerpt"])+'</pre>'
            body+=button(csrf,"read","Read signed source",id=evidence["revision_id"])
        measure=result.get("measurement")
        if measure is not None:
            body+='<h3>Exact normalized measurements</h3><p>Before: '+esc(measure["before_normalized"])+' '+esc(measure["before_unit"])+' ('+esc(measure["before_dimension"])+')</p><p>After: '+esc(measure["after_normalized"])+' '+esc(measure["after_unit"])+' ('+esc(measure["after_dimension"])+')</p>'
        temporal=result.get("temporal")
        if temporal is not None:
            body+='<h3>Normalized calendar intervals (inclusive)</h3><p>Before: '+esc(temporal["before_start"])+' / '+esc(temporal["before_end"])+'</p><p>After: '+esc(temporal["after_start"])+' / '+esc(temporal["after_end"])+'</p>'
        uncertainty=result.get("uncertainty")
        if uncertainty is not None:
            body+='<h3>Normalized declared uncertainty intervals (inclusive)</h3>'
            for side,title in (("before","Before"),("after","After")):
                body+='<p>'+title+': ['+esc(uncertainty[side+"_low"])+', '+esc(uncertainty[side+"_high"])+'] '+esc(uncertainty[side+"_unit"])+' ('+esc(uncertainty[side+"_dimension"])+')</p>'
            body+='<p>Interval overlap is not a statistical significance test. No confidence level or measurement model is inferred.</p>'
        context=result.get("context")
        if context is not None:
            body+='<h3>Declared context: '+esc(context["label"])+'</h3><p>Context status: '+esc(context["status"])+'</p>'
            for key,title in (("before","Before context"),("after","After context")):
                evidence=context[key]
                body+='<p>'+title+' · '+esc(evidence["status"])+'</p>'
                if evidence["line"] is not None:body+='<p>Line '+esc(evidence["line"])+'</p><pre>'+esc(evidence["excerpt"])+'</pre>'
        else:body+='<p>No context label supplied; comparability has not been checked.</p>'
        body+='<div class="notice">Literal fields, supported exact measurements, explicit symmetric margins and ISO calendar intervals only. Even matching declared context does not establish semantic equivalence. Check entity, date and measurement unit before judging a contradiction. Neither value is established as true.</div></section>'
    elif action=="compare":
        body+='<section class="panel"><h2>Authenticated revision comparison</h2><p>Before: '+esc(result["before_title"])+' · After: '+esc(result["after_title"])+'</p>'
        body+=button(csrf,"read","Read before",id=result["before_id"])+button(csrf,"read","Read after",id=result["after_id"])
        body+='<p>Before author: <code>'+esc(result["before_author"])+'</code></p><p>After author: <code>'+esc(result["after_author"])+'</code></p>'
        body+='<p>'+("Same signed content object" if result["same_content"] else "Different signed content objects")+' · '+("Direct child" if result["direct_child"] else "Direct parent" if result["direct_parent"] else "Same revision" if result["same_revision"] else "No direct parent-child link")+'</p>'
        for key,label in (("sources_added","Sources added"),("sources_removed","Sources removed")):
            body+='<h3>'+label+'</h3><ul>'+''.join('<li>'+esc(source)+'</li>' for source in result[key])+'</ul>'
        diff=result["diff"]
        if diff is not None:
            body+='<h3>Text changes</h3><p>'+esc(diff["added"])+' added lines · '+esc(diff["removed"])+' removed lines</p>'
            for change in diff["changes"]:
                body+='<p>'+esc(change["kind"])+' · Line '+esc(change["line"])+'</p><pre>'+esc(change["text"])+('</pre><p>Line preview truncated.</p>' if change["truncated"] else '</pre>')
            if diff["omitted_changes"]:body+='<p>'+esc(diff["omitted_changes"])+' additional changes not displayed.</p>'
        else:body+='<p>Metadata-only comparison: '+esc(result["diff_status"])+'. No textual differences assessed.</p>'
        body+=form(csrf,"compare_field",'<input type="hidden" name="before" value="'+esc(result["before_id"])+'"><input type="hidden" name="after" value="'+esc(result["after_id"])+'"><label>Exact field label (e.g. Participants)<input name="label" maxlength="64" required></label><label>Optional context field (e.g. Study or Date)<input name="context_label" maxlength="64"></label><p>Both documents must contain a unique line in the form Label: value. When a context label is supplied, its unique values must agree.</p><button>Review structured claim</button>')
        body+='<div class="notice">Content changes and declared sources do not establish factual contradiction or truth.</div></section>'
    elif action=="provenance":
        revision=result["revision"]
        body+='<section class="panel"><h2>Verified revision provenance</h2><p>'+esc(revision["title"])+'</p><div class="notice">Signature and stored history verified. Declared sources, author credibility and factual truth are not verified.</div>'
        body+='<p>Ancestors: '+esc(result["ancestor_count"])+' · Direct children: '+esc(result["children_total"])+'</p>'
        body+=button(csrf,"read","Read current revision",id=revision["id"])
        body+='<h3>Direct parents</h3>'
        for ident in revision["parents"]:
            body+=button(csrf,"provenance",ident,id=ident)+button(csrf,"compare","Compare parent to current",before=ident,after=revision["id"])
        body+='<h3>Direct children (up to 100)</h3>'
        for ident in result["direct_children"]:
            body+=button(csrf,"provenance",ident,id=ident)+button(csrf,"compare","Compare current to child",before=revision["id"],after=ident)
        body+='<h3>Authors of this revision and its ancestors</h3><ul>'
        for author in result["authors"]:
            status=author.get("trust_status","not assessed")
            body+='<li><code>'+esc(author["fingerprint"])+'</code> · '+esc(author["revisions"])+' revisions · '+esc("Trust "+status)+'</li>'
        body+='</ul>'
        if result.get("policy_state")=="configured":
            counts=result["trust_counts"]
            body+='<p>Revision policy counts: '+esc(counts["trusted"])+' trusted · '+esc(counts["blocked"])+' blocked · '+esc(counts["unknown"])+' unknown.</p>'
            if counts["blocked"] or counts["unknown"]:body+='<div class="notice">This ancestry includes blocked or unknown authors. Review the history before trusting or sharing it.</div>'
        elif result.get("policy_state")=="unavailable":body+='<div class="notice">Local trust policy unavailable or invalid. No author assessment performed.</div>'
        body+='<h3>Declared sources</h3><ul>'+''.join('<li>'+esc(s)+'</li>' for s in revision["sources"])+'</ul></section>'
    elif action=="quote":
        body+='<section class="panel"><h2>Literal quotation verification</h2><p>'+("Exact quotation found" if result["exact_match"] else "Exact quotation not found")+'</p>'
        body+='<p>Source author: <code>'+esc(result["source_author"])+'</code> · '+esc("Trust "+result.get("author_trust_status","not assessed"))+'</p>'
        if result.get("policy_state")=="unavailable":body+='<p>Local trust policy unavailable or invalid.</p>'
        if result["exact_match"]:body+='<p>Byte offset: '+esc(result["byte_offset"])+'</p><pre>'+esc(result["context"])+'</pre>'
        body+='<div class="notice">Literal matching only. No assessment of paraphrases, credibility or factual truth.</div>'+button(csrf,"read","Return to source",id=result["source_revision"])+'</section>'
    elif action=="read":
        body+='<section class="panel"><h2>'+esc(result["title"])+'</h2><p>Author fingerprint: <code>'+esc(result["author"])+'</code></p><p>'+esc(result["kind"])+' · '+esc(result["bytes"])+' bytes</p>'
        body+=button(csrf,"provenance","Explore verified provenance",id=result["id"])
        body+=form(csrf,"compare",'<input type="hidden" name="before" value="'+esc(result["id"])+'"><label>Compare to revision ID<input name="after" maxlength="64" required></label><button>Compare revisions</button>')
        if result["text"] is not None:
            body+='<pre>'+esc(result["text"])+'</pre>'
            body+=form(csrf,"quote",'<input type="hidden" name="id" value="'+esc(result["id"])+'"><label>Verify literal quotation<textarea name="quote" maxlength="2048" required></textarea></label><button>Verify exact quotation</button>')
        if result["kind"]=="attachment":
            if result["bytes"]<=MAX_ATTACHMENT:body+=button(csrf,"download","Download plaintext attachment",id=result["id"])
            else:body+='<p>Use the terminal to extract this larger attachment.</p>'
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
