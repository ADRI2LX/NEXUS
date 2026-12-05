"""Private, unsigned IDE workspace. Never stores signing keys or executes code."""
import sqlite3
import secrets
import re
import os
import stat
from pathlib import Path
from contextlib import contextmanager

ID=re.compile(r"[0-9a-f]{32}")
MAX_TEXT=128*1024
MAX_PROJECTS=100
MAX_DOCUMENTS=2000
MAX_HISTORY=50
APPLICATION_ID=0x4E585357  # NXSW
SCHEMA_VERSION=1
BASE_OBJECTS={("table","metadata"),("table","projects"),("table","documents"),("index","document_project")}
HISTORY_OBJECT=("table","document_history")
EXPECTED_SQL={
    ("table","metadata"):"CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)",
    ("table","projects"):"CREATE TABLE projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0)",
    ("table","documents"):"CREATE TABLE documents(id TEXT PRIMARY KEY,project TEXT NOT NULL REFERENCES projects(id),title TEXT NOT NULL,body TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,archived INTEGER NOT NULL DEFAULT 0)",
    ("index","document_project"):"CREATE INDEX document_project ON documents(project,archived,updated)",
    ("table","document_history"):"CREATE TABLE document_history(document TEXT NOT NULL REFERENCES documents(id),version INTEGER NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,updated TEXT NOT NULL,archived INTEGER NOT NULL,PRIMARY KEY(document,version))",
}

def schema_state(db, *, allow_legacy_missing_history=False, allow_empty=False):
    """Reject unrelated/unknown schema before any migration or writes."""
    application=db.execute("PRAGMA application_id").fetchone()[0]
    version=db.execute("PRAGMA user_version").fetchone()[0]
    if (application,version) not in ((0,0),(APPLICATION_ID,SCHEMA_VERSION)):
        raise ValueError("unrecognized workspace application or schema version")
    definitions={(row[0],row[1]):row[2] for row in db.execute("SELECT type,name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'")}
    objects=set(definitions)
    if any(key not in EXPECTED_SQL or EXPECTED_SQL[key]!=sql for key,sql in definitions.items()):
        raise ValueError("unexpected workspace schema definition")
    if not objects and allow_empty and (application,version)==(0,0):
        return "empty"
    if objects==BASE_OBJECTS|{HISTORY_OBJECT}:
        return "current"
    if allow_legacy_missing_history and objects==BASE_OBJECTS and (application,version)==(0,0):
        return "legacy"
    raise ValueError("unexpected workspace schema; use a verified backup or compatible migration")

def private_file(path, *, optional=False):
    try:
        info=path.lstat()
    except FileNotFoundError:
        if optional:return
        raise
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("workspace and SQLite sidecars must be regular files")
    if os.name=="posix" and (info.st_uid!=os.geteuid() or info.st_mode & 0o077):
        raise PermissionError("workspace files must be owned by the current user and private (chmod 600)")
class Conflict(ValueError):pass
class Locked(ValueError):pass

def ident(value):
    if not isinstance(value,str) or not ID.fullmatch(value):raise ValueError("invalid workspace ID")
    return value

def clean(value,limit):
    if not isinstance(value,str) or not value.strip() or "\0" in value or len(value.encode("utf-8"))>limit:raise ValueError("invalid text")
    return value.strip()

class Store:
    def __init__(self,path,library):
        path=Path(path).absolute()
        library=Path(library).resolve()
        if path.resolve().is_relative_to(library) or path.is_symlink():raise ValueError("workspace must be outside signed library")
        self.path=path
        self.scope=str(library)
        self._initializing=True
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        except FileExistsError:pass
        private_file(path)
        with self.connection() as db:
            state=schema_state(db,allow_legacy_missing_history=True,allow_empty=True)
            if state!="empty":
                scope=db.execute("SELECT value FROM metadata WHERE key='library'").fetchall()
                if [tuple(row) for row in scope]!=[(self.scope,)]:
                    raise ValueError("workspace belongs to a different library")
            db.execute("CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO metadata VALUES('library',?)",(self.scope,))
            if db.execute("SELECT value FROM metadata WHERE key='library'").fetchone()[0]!=self.scope:raise ValueError("workspace belongs to a different library")
            db.execute("CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0)")
            db.execute("CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,project TEXT NOT NULL REFERENCES projects(id),title TEXT NOT NULL,body TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,archived INTEGER NOT NULL DEFAULT 0)")
            db.execute("CREATE INDEX IF NOT EXISTS document_project ON documents(project,archived,updated)")
            db.execute("CREATE TABLE IF NOT EXISTS document_history(document TEXT NOT NULL REFERENCES documents(id),version INTEGER NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,updated TEXT NOT NULL,archived INTEGER NOT NULL,PRIMARY KEY(document,version))")
            if state!="current":
                db.execute("INSERT OR IGNORE INTO document_history SELECT id,version,title,body,updated,archived FROM documents")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self._initializing=False
    @contextmanager
    def connection(self):
        private_file(self.path)
        for suffix in ("-wal","-shm","-journal"):
            private_file(Path(str(self.path)+suffix),optional=True)
        db=sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=5)
        db.row_factory=sqlite3.Row
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            if not self._initializing:
                schema_state(db)
                if db.execute("PRAGMA application_id").fetchone()[0]!=APPLICATION_ID or db.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA_VERSION:
                    raise ValueError("workspace format changed after opening")
                scope=[tuple(row) for row in db.execute("SELECT value FROM metadata WHERE key='library'")]
                if scope!=[(self.scope,)]:raise ValueError("workspace library changed after opening")
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()
    def snapshot(self,db,key):
        db.execute("INSERT INTO document_history SELECT id,version,title,body,updated,archived FROM documents WHERE id=?",(key,))
        db.execute("DELETE FROM document_history WHERE document=? AND version NOT IN (SELECT version FROM document_history WHERE document=? ORDER BY version DESC LIMIT ?)",(key,key,MAX_HISTORY))
    def history(self,key):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT version,title,updated,archived FROM document_history WHERE document=? ORDER BY version DESC",(ident(key),))]
    def revision(self,key,version):
        if type(version) is not int or version<1:raise ValueError("invalid version")
        with self.connection() as db:
            row=db.execute("SELECT * FROM document_history WHERE document=? AND version=?",(ident(key),version)).fetchone()
            if row is None:raise ValueError("revision unavailable")
            return dict(row)
    def restore_revision(self,key,current,previous):
        if type(current) is not int or type(previous) is not int or current<1 or previous<1:raise ValueError("invalid version")
        with self.connection() as db:
            row=db.execute("SELECT title,body FROM document_history WHERE document=? AND version=?",(ident(key),previous)).fetchone()
            if row is None:raise ValueError("revision unavailable")
            if db.execute("UPDATE documents SET title=?,body=?,version=version+1,updated=CURRENT_TIMESTAMP WHERE id=? AND version=? AND archived=0",(row["title"],row["body"],key,current)).rowcount!=1:raise Conflict("Document changed or archived; reopen before restoring")
            self.snapshot(db,key)
    def projects(self):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT p.id,p.name,p.archived,count(d.id) AS documents FROM projects p LEFT JOIN documents d ON p.id=d.project AND d.archived=0 GROUP BY p.id ORDER BY p.archived,p.name COLLATE NOCASE,p.id")]
    def create_project(self,name):
        name=clean(name,200)
        with self.connection() as db:
            if db.execute("SELECT count(*) FROM projects").fetchone()[0]>=MAX_PROJECTS:raise ValueError("project limit")
            key=secrets.token_hex(16)
            db.execute("INSERT INTO projects(id,name) VALUES(?,?)",(key,name))
            return key
    def documents(self,project,query="",archived=False):
        ident(project)
        if len(query)>200:raise ValueError("query limit")
        pattern="%"+query.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT id,title,version,updated,archived FROM documents WHERE project=? AND archived=? AND (title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\') ORDER BY updated DESC,id",(project,int(archived),pattern,pattern))]
    def read(self,key):
        with self.connection() as db:
            row=db.execute("SELECT d.*,p.name AS project_name,p.archived AS project_archived FROM documents d JOIN projects p ON d.project=p.id WHERE d.id=?",(ident(key),)).fetchone()
            if row is None:raise ValueError("document missing")
            return dict(row)
    def save(self,project,title,body,key=None,version=None):
        ident(project);title=clean(title,200)
        if not isinstance(body,str) or "\0" in body or len(body.encode("utf-8"))>MAX_TEXT:raise ValueError("document exceeds limit")
        with self.connection() as db:
            if not db.execute("SELECT 1 FROM projects WHERE id=? AND archived=0",(project,)).fetchone():raise ValueError("project unavailable")
            if key is None:
                if db.execute("SELECT count(*) FROM documents").fetchone()[0]>=MAX_DOCUMENTS:raise ValueError("document limit")
                key=secrets.token_hex(16)
                db.execute("INSERT INTO documents(id,project,title,body) VALUES(?,?,?,?)",(key,project,title,body))
            else:
                if type(version) is not int or version<1:raise ValueError("invalid version")
                changed=db.execute("UPDATE documents SET title=?,body=?,version=version+1,updated=CURRENT_TIMESTAMP WHERE id=? AND project=? AND version=? AND archived=0",(title,body,ident(key),project,version)).rowcount
                if changed!=1:raise Conflict("Document changed in another tab; reopen before saving")
            self.snapshot(db,key)
            return key
    def archive(self,key,version,archived):
        if type(version) is not int or version<1 or type(archived) is not bool:raise ValueError("invalid version")
        with self.connection() as db:
            if db.execute("UPDATE documents SET archived=?,version=version+1,updated=CURRENT_TIMESTAMP WHERE id=? AND version=? AND archived<>?",(int(archived),ident(key),version,int(archived))).rowcount!=1:raise Conflict("Document changed; reopen before editing")
            self.snapshot(db,key)
