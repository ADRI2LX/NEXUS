"""Local project explorer and editor. All user content is escaped."""
import re
import difflib
from urllib.parse import parse_qs
from workspace import esc,url
MAX_FORM=512*1024
def parse(raw):
    if len(raw)>MAX_FORM:raise ValueError("form too large")
    values=parse_qs(raw.decode("utf-8"),keep_blank_values=True,max_num_fields=10,encoding="utf-8",errors="strict")
    if set(values)-{"csrf","action","project","id","version","title","body","name","previous"} or any(len(v)!=1 for v in values.values()):raise ValueError("invalid form")
    return {k:v[0] for k,v in values.items()}
def hidden(name,value):return '<input type="hidden" name="'+esc(name)+'" value="'+esc(value)+'">'
def form(csrf,action,fields):
    return '<form class="fields" method="post" action="/ide">'+hidden("csrf",csrf)+hidden("action",action)+fields+'</form>'
def preview(text):
    result=[];code=False;lines=[]
    for line in text.splitlines():
        if line.startswith("```"):
            if code:result.append("<pre><code>"+esc("\n".join(lines))+"</code></pre>");lines=[]
            code=not code;continue
        if code:lines.append(line);continue
        m=re.match(r"^(#{1,3})\s+(.+)$",line)
        if m:
            level=len(m.group(1))+1
            result.append(f"<h{level}>"+esc(m.group(2))+f"</h{level}>")
        elif line.startswith("- "):result.append('<p class="preview-bullet">• '+esc(line[2:])+"</p>")
        elif line.strip():result.append("<p>"+esc(line)+"</p>")
    if code:result.append("<pre><code>"+esc("\n".join(lines))+"</code></pre>")
    return "".join(result) or '<p class="muted">Nothing to preview yet.</p>'
def explorer(store,csrf,project="",query="",archived=False):
    projects=store.projects()
    body='<h1>Project workspace</h1><p class="muted">Private working documents · unsigned until explicitly published.</p><div class="ide-layout"><section class="panel"><h2>Projects</h2>'
    for p in projects:
        body+='<p><a href="'+url("/ide",project=p["id"])+'">'+esc(p["name"])+'</a> <small>'+esc(p["documents"])+'</small></p>'
    body+=form(csrf,"project",'<label>New project<input name="name" maxlength="200" required></label><button>Create project</button>')+'</section><section class="panel">'
    selected=next((p for p in projects if p["id"]==project),None)
    if selected is None:return body+'<h2>Your workspace starts here</h2><p>Create or select a project to organize your notes and research.</p></section></div>'
    body+='<div class="row"><h2>'+esc(selected["name"])+'</h2><a class="btn" href="'+url("/ide/edit",project=project)+'">New document</a></div>'
    body+='<form class="search" action="/ide">'+hidden("project",project)+hidden("archived",int(archived))+'<input aria-label="Search project" name="q" maxlength="200" value="'+esc(query)+'"><button>Search</button></form>'
    body+='<p><a href="'+url("/ide",project=project,archived=int(not archived))+'">'+("Active documents" if archived else "Archived documents")+'</a></p>'
    rows=store.documents(project,query,archived)
    body+='<p class="muted">'+str(len(rows))+' documents</p>'
    for d in rows:
        body+='<div class="ide-file"><a href="'+url("/ide/edit",id=d["id"])+'">'+esc(d["title"])+'</a><small>v'+esc(d["version"])+' · '+esc(d["updated"])+' UTC</small></div>'
    return body+'</section></div>'
def editor(store,csrf,project="",key="",submitted=None,error=None,publishing_enabled=False):
    if key:d=store.read(key)
    else:
        p=next((p for p in store.projects() if p["id"]==project),None)
        if p is None:raise ValueError("project missing")
        d={"id":"","project":project,"project_name":p["name"],"title":"","body":"","version":0,"archived":0}
    content=submitted or d
    body='<p><a href="'+url("/ide",project=d["project"])+'">← '+esc(d["project_name"])+'</a></p><h1>'+esc(d["title"] or "New document")+'</h1>'
    if error:body+='<div class="notice">'+esc(error)+' Your submitted text is shown below; copy it before reopening the current document.</div>'
    fields=hidden("project",d["project"])+hidden("id",d["id"])+hidden("version",content.get("version",d["version"]))
    fields+='<label>Title<input name="title" maxlength="200" required value="'+esc(content["title"])+'"></label><label>Markdown / plain text<textarea class="ide-editor" name="body" rows="20" maxlength="131072">'+esc(content["body"])+'</textarea></label>'
    if not d["archived"] and not error:fields+='<button>Save document</button>'
    body+='<div class="ide-layout editor-layout"><section class="panel">'+form(csrf,"save",fields)+'</section><section class="panel"><h2>Saved preview</h2><div class="ide-preview">'+preview(d["body"])+'</div></section></div>'
    if key and not error:
        body+='<p><a href="'+url("/ide/history",id=key)+'">Version history</a></p>'
        body+=form(csrf,"restore" if d["archived"] else "archive",hidden("id",key)+hidden("version",d["version"])+'<div><button>'+("Restore document" if d["archived"] else "Archive document")+'</button></div>')
        if publishing_enabled and not d["archived"]:body+='<p><a href="'+url("/compose",draft=key)+'">Review and sign saved document</a></p>'
    return body

def history_view(store,csrf,key,selected=None):
    doc=store.read(key)
    rows=store.history(key)
    body='<p><a href="'+url("/ide/edit",id=key)+'">← Back to editor</a></p><h1>Version history</h1><p class="muted">'+esc(doc["title"])+' · last 50 saved states, including archive changes.</p><div class="ide-layout"><section class="panel"><h2>Saved versions</h2>'
    for row in rows:
        body+='<div class="ide-file"><a href="'+url("/ide/history",id=key,previous=row["version"])+'">Version '+esc(row["version"])+'</a><small>'+esc(row["updated"])+' UTC · '+("Archived" if row["archived"] else "Active")+'</small></div>'
    body+='</section><section class="panel">'
    if selected is None:return body+'<h2>Select a version</h2><p>Compare a saved state with the current document.</p></section></div>'
    old=store.revision(key,selected)
    body+='<h2>Version '+esc(selected)+' → '+esc(doc["version"])+'</h2><p>Title: '+esc(old["title"])+' → '+esc(doc["title"])+'</p>'
    left=old["body"].splitlines();right=doc["body"].splitlines()
    if len(left)+len(right)>2000 or len(old["body"])+len(doc["body"])>65536:
        body+='<p class="notice">Diff limit exceeded. Previous content is shown below.</p><pre>'+esc(old["body"])+'</pre>'
    else:
        diff=list(difflib.unified_diff(left,right,fromfile="Previous",tofile="Current",lineterm=""))
        body+='<pre class="ide-diff">'+("\n".join('<span class="'+("diff-add" if line.startswith("+") else "diff-remove" if line.startswith("-") else "diff-context")+'">'+esc(line)+'</span>' for line in diff) or "No text differences.")+'</pre>'
    if not doc["archived"] and selected!=doc["version"]:
        body+='<p>Restoration creates a new version; current content remains in retained history.</p>'+form(csrf,"restore-version",hidden("id",key)+hidden("version",doc["version"])+hidden("previous",selected)+'<button>Restore this version</button>')
    return body+'</section></div>'
