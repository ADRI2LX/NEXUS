"""NEXUS Desktop: bundled local engine and workspace, opened in your browser."""
import argparse
import pathlib
import sys
import os
import threading
import tempfile
import urllib.request
import json
import webbrowser
import sqlite3
import subprocess
from http.server import HTTPServer

ROOT=pathlib.Path(__file__).resolve().parent.parent
if not getattr(sys,"frozen",False):
    sys.path.insert(0,str(ROOT/"tools"))
import hub
import workspace_backup
import workspace_vault
from ide_store import Store
from resources import resource

def binary_path():
    name="nexus.exe" if os.name=="nt" else "nexus"
    return resource("engine/"+name) if getattr(sys,"frozen",False) else ROOT/"target"/"release"/name

def self_test(binary):
    with tempfile.TemporaryDirectory() as d:
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,pathlib.Path(d)/"library")) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(base+"/api/v1/version",timeout=20) as response:
                    assert json.load(response)["api_version"]==1
                with opener.open(base+"/",timeout=20) as response:
                    page=response.read().decode("utf-8")
                    assert "Knowledge without boundaries" in page and "--bg:#f5f3ed" in page
                with opener.open(base+"/security",timeout=20) as response:
                    page=response.read().decode("utf-8")
                    assert "Security center" in page and "Not enabled" in page and "Not verified" in page
                    assert response.headers["Cache-Control"]=="no-store"
                with opener.open(base+"/api/v1/security",timeout=20) as response:
                    report=json.load(response)
                    assert report["schema"]==2 and report["workspace"]["mode"]=="disabled"
                    assert report["production_certified"] is False
                with opener.open(base+"/translate?source=fr&target=sw&text=Merci",timeout=20) as response:
                    assert "Asante" in response.read().decode("utf-8")
            finally:server.shutdown();thread.join(timeout=5)
        # Exercise the packaged SQLite snapshot path without a password or network.
        root=pathlib.Path(d)
        library=root/"library"
        store=Store(root/"workspace.db",library)
        project=store.create_project("Self-test")
        key=store.save(project,"First","evidence")
        store.save(project,"Second","preuve",key,1)
        result=workspace_backup.snapshot(root/"workspace.db",root/"snapshot.db",library)
        assert result=={"projects":1,"documents":1,"revisions":2}
        assert Store(root/"snapshot.db",library).revision(key,1)["body"]=="evidence"
    print("Desktop package self-test passed")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",type=pathlib.Path,default=binary_path())
    p.add_argument("--library",type=pathlib.Path,default=pathlib.Path.home()/".nexus"/"library")
    p.add_argument("--port",type=int,default=0,help="0 selects an available local port")
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--publish-key",type=pathlib.Path)
    p.add_argument("--workspace-db",type=pathlib.Path)
    p.add_argument("--workspace-vault",type=pathlib.Path,help="experimental encrypted workspace file")
    p.add_argument("--vault-idle-minutes",type=int,default=5,help="lock private workspace after 1–60 minutes without workspace activity")
    p.add_argument("--create-vault",action="store_true",help="create a new encrypted vault, optionally from --workspace-db; does not start server")
    p.add_argument("--rekey-vault-to",type=pathlib.Path,help="create a verified copy with a new passphrase; original remains valid")
    p.add_argument("--workspace-backup",choices=("create","restore","verify"),help="terminal-only encrypted workspace maintenance; does not start the server")
    p.add_argument("--backup-file",type=pathlib.Path,help="encrypted workspace backup file")
    p.add_argument("--peer-registry",type=pathlib.Path)
    p.add_argument("--model")
    p.add_argument("--embedding-index",type=pathlib.Path)
    p.add_argument("--embedding-model")
    p.add_argument("--model-registry",type=pathlib.Path)
    p.add_argument("--trust-policy",type=pathlib.Path)
    p.add_argument("--trusted-only",action="store_true")
    p.add_argument("--signed-library-vault",type=pathlib.Path)
    p.add_argument("--signed-library-author-key",type=pathlib.Path)
    p.add_argument("--signed-library-idle-minutes",type=int,default=5)
    a=p.parse_args()
    if a.signed_library_author_key and not a.signed_library_vault:p.error("author key requires signed library vault")
    if not 1<=a.signed_library_idle_minutes<=60:p.error("invalid signed library idle timeout")
    if a.port!=0 and not 1024<=a.port<=65535:p.error("invalid port")
    if not 1<=a.vault_idle_minutes<=60:p.error("vault idle timeout must be 1–60 minutes")
    binary=a.binary.resolve(strict=True)
    if a.rekey_vault_to and (not a.workspace_vault or a.create_vault):p.error("--rekey-vault-to requires an existing --workspace-vault")
    if a.create_vault and not a.workspace_vault:p.error("--create-vault requires --workspace-vault")
    if a.workspace_vault and (a.workspace_backup or a.self_test or (a.workspace_db and not a.create_vault)):p.error("incompatible workspace vault options")
    if a.self_test and a.workspace_backup:p.error("self-test and workspace maintenance are mutually exclusive")
    if bool(a.workspace_backup)!=bool(a.backup_file):p.error("--workspace-backup and --backup-file must be paired")
    if a.workspace_backup:
        if a.workspace_backup!="verify" and a.workspace_db is None:p.error("create/restore requires --workspace-db")
        if a.workspace_backup=="verify" and a.workspace_db is not None:p.error("verify does not accept --workspace-db")
        try:
            if a.workspace_backup=="create":result=workspace_backup.backup(binary,a.workspace_db,a.backup_file,a.library)
            elif a.workspace_backup=="restore":result=workspace_backup.restore(binary,a.backup_file,a.workspace_db,a.library)
            else:result=workspace_backup.verify_backup(binary,a.backup_file,a.library)
        except (OSError,ValueError,sqlite3.Error,subprocess.SubprocessError) as error:
            p.exit(1,f"Workspace maintenance failed: {error}\n")
        print(json.dumps(result,indent=2));return
    if a.self_test:return self_test(binary)
    vault=None
    if a.workspace_vault:
        try:
            password=workspace_vault.prompt(confirm=a.create_vault)
            if a.rekey_vault_to:
                new_password=workspace_vault.prompt(confirm=True,label="New vault passphrase: ")
                result=workspace_vault.rekey_copy(binary,a.workspace_vault,a.rekey_vault_to,a.library,password,new_password)
                print(json.dumps(result,indent=2));return
            if a.create_vault:
                workspace_vault.Vault.create(binary,a.workspace_vault,a.library,password,source=a.workspace_db)
                print("Encrypted workspace created; original database unchanged.");return
            vault=workspace_vault.Vault(binary,a.workspace_vault,a.library,password,idle_seconds=a.vault_idle_minutes*60)
            del password
        except (OSError,ValueError,sqlite3.Error,subprocess.SubprocessError,Warning) as error:
            p.exit(1,f"Workspace vault rejected: {error}\n")
    private=None
    try:
        if a.signed_library_vault:
            import private_library
            private=private_library.open_configured(binary,a.signed_library_vault,a.library,a.signed_library_idle_minutes,a.signed_library_author_key)
        a.library.mkdir(parents=True,exist_ok=True)
        with HTTPServer(("127.0.0.1",a.port),hub.make_handler(binary,a.library.resolve(),model=a.model,model_registry=a.model_registry,embedding_index=a.embedding_index,embedding_model=a.embedding_model,publish_key=a.publish_key,trust_policy=a.trust_policy,trusted_only=a.trusted_only,workspace_db=a.workspace_db,peer_registry=a.peer_registry,workspace_store=vault,signed_library_session=private)) as server:
            url=f"http://127.0.0.1:{server.server_port}/"
            print("NEXUS Desktop | "+url+" | Ctrl+C to stop",flush=True)
            if not a.no_browser:webbrowser.open(url)
            try:server.serve_forever()
            except KeyboardInterrupt:pass
    finally:
        if private is not None:private.close()
        if vault is not None:vault.close()
if __name__=="__main__":main()
