"""Explicit local conversation memory, scoped by session and library.
No automatic recording, no training or cloud synchronization.
"""
import argparse
import json
import pathlib
import re
import sqlite3
import time
import secrets
import os

MAX_TURNS=5000
SESSION=re.compile(r"[0-9a-f]{32}")

def connect(path):
    path=pathlib.Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink():raise ValueError("memory path must not be a symlink")
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
    except FileExistsError:pass
    db=sqlite3.connect(path,timeout=5)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, library TEXT NOT NULL, label TEXT NOT NULL, created INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, question TEXT NOT NULL, response TEXT NOT NULL, created INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS turns_session ON turns(session,id);
    """)
    return db

def scope(library):
    return str(pathlib.Path(library).resolve())

def require(db,session,library):
    if not isinstance(session,str) or not SESSION.fullmatch(session):raise ValueError("invalid session ID")
    if db.execute("SELECT 1 FROM sessions WHERE id=? AND library=?",(session,scope(library))).fetchone() is None:
        raise ValueError("session not found in this library")

def new(path,library,label):
    if not label.strip() or len(label)>120:raise ValueError("invalid session label")
    session=secrets.token_hex(16)
    db=connect(path)
    try:
        with db:db.execute("INSERT INTO sessions VALUES(?,?,?,?)",(session,scope(library),label,int(time.time())))
    finally:db.close()
    return session

def sessions(path,library):
    db=connect(path)
    try:
        return [{"id":x[0],"label":x[1],"created":x[2],"turns":x[3]} for x in db.execute("SELECT s.id,s.label,s.created,count(t.id) FROM sessions s LEFT JOIN turns t ON t.session=s.id WHERE s.library=? GROUP BY s.id ORDER BY s.created DESC,s.id",(scope(library),))]
    finally:db.close()

def remember(path,library,session,question,response):
    if not isinstance(question,str) or not question.strip() or len(question)>2000:raise ValueError("invalid question")
    if not isinstance(response,dict) or not isinstance(response.get("answer"),str) or response.get("verified") is not False:raise ValueError("invalid unverified response")
    data=json.dumps(response,ensure_ascii=False,allow_nan=False)
    if len(data.encode())>128*1024:raise ValueError("response too large")
    db=connect(path)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            require(db,session,library)
            if db.execute("SELECT count(*) FROM turns WHERE session=?",(session,)).fetchone()[0]>=MAX_TURNS:raise ValueError("session turn limit")
            db.execute("INSERT INTO turns(session,question,response,created) VALUES(?,?,?,?)",(session,question,data,int(time.time())))
    finally:db.close()

def history(path,library,session,limit=10):
    if not 1<=limit<=100:raise ValueError("limit must be 1–100")
    db=connect(path)
    try:
        require(db,session,library)
        rows=db.execute("SELECT id,question,response,created FROM turns WHERE session=? ORDER BY id DESC LIMIT ?",(session,limit)).fetchall()
        return [{"id":i,"question":q,"response":json.loads(r),"created":t} for i,q,r,t in reversed(rows)]
    finally:db.close()

def forget(path,library,session):
    db=connect(path)
    try:
        with db:
            require(db,session,library)
            db.execute("DELETE FROM sessions WHERE id=?",(session,))
    finally:db.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True,type=pathlib.Path)
    p.add_argument("--library",required=True,type=pathlib.Path)
    sub=p.add_subparsers(dest="mode",required=True)
    create=sub.add_parser("new")
    create.add_argument("label")
    sub.add_parser("list")
    for name in ("history","forget"):
        command=sub.add_parser(name)
        command.add_argument("session")
    a=p.parse_args()
    if a.mode=="new":result={"session":new(a.db,a.library,a.label)}
    elif a.mode=="list":result=sessions(a.db,a.library)
    elif a.mode=="history":result=history(a.db,a.library,a.session)
    else:
        forget(a.db,a.library,a.session)
        result={"removed_from_database":True}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
