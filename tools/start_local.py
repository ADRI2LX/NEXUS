"""Start a local NEXUS workspace, without installing packages or exposing a network server."""
import argparse
import pathlib
import subprocess
import sys
import os

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=pathlib.Path,default=pathlib.Path.home()/".nexus"/"library")
    p.add_argument("--binary",type=pathlib.Path)
    p.add_argument("--port",type=int,default=8080)
    p.add_argument("--model")
    p.add_argument("--model-registry",type=pathlib.Path)
    p.add_argument("--publish-key",type=pathlib.Path)
    p.add_argument("--workspace-db",type=pathlib.Path)
    p.add_argument("--peer-registry",type=pathlib.Path)
    p.add_argument("--trust-policy",type=pathlib.Path)
    p.add_argument("--trusted-only",action="store_true")
    p.add_argument("--embedding-index",type=pathlib.Path)
    p.add_argument("--embedding-model")
    p.add_argument("--signed-library-vault",type=pathlib.Path)
    p.add_argument("--signed-library-author-key",type=pathlib.Path)
    p.add_argument("--signed-library-idle-minutes",type=int,default=5)
    a=p.parse_args()
    if a.signed_library_author_key and not a.signed_library_vault:p.error("author key requires signed library vault")
    if not 1024<=a.port<=65535:p.error("port must be 1024–65535")
    root=pathlib.Path(__file__).resolve().parent.parent
    if a.binary is None:
        subprocess.run(["cargo","build","--release"],cwd=root,check=True)
        binary=root/"target"/"release"/("nexus.exe" if os.name=="nt" else "nexus")
    else:binary=a.binary.resolve(strict=True)
    a.library.mkdir(parents=True,exist_ok=True)
    command=[sys.executable,str(root/"tools"/"hub.py"),"--binary",str(binary),"--library",str(a.library.resolve()),"--port",str(a.port)]
    if a.signed_library_vault:command.extend(["--signed-library-vault",str(a.signed_library_vault.absolute()),"--signed-library-idle-minutes",str(a.signed_library_idle_minutes)])
    if a.signed_library_author_key:command.extend(["--signed-library-author-key",str(a.signed_library_author_key.absolute())])
    if a.peer_registry:command.extend(["--peer-registry",str(a.peer_registry.absolute())])
    if a.workspace_db:command.extend(["--workspace-db",str(a.workspace_db.resolve())])
    if a.model:command.extend(["--model",a.model])
    if a.publish_key:command.extend(["--publish-key",str(a.publish_key.resolve())])
    if a.trusted_only and not a.trust_policy:p.error("trusted-only requires policy")
    if a.trust_policy:command.extend(["--trust-policy",str(a.trust_policy.resolve())])
    if a.trusted_only:command.append("--trusted-only")
    if a.model_registry:command.extend(["--model-registry",str(a.model_registry.resolve())])
    if bool(a.embedding_index)!=bool(a.embedding_model):p.error("embedding options must be paired")
    if a.embedding_index:command.extend(["--embedding-index",str(a.embedding_index.resolve()),"--embedding-model",a.embedding_model])
    print("Open http://127.0.0.1:"+str(a.port)+" on this device. Ctrl+C stops the server.",flush=True)
    try:subprocess.run(command,check=True)
    except KeyboardInterrupt:pass
if __name__=="__main__":main()
