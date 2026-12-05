"""Mutual TLS smoke test with ephemeral certificates, local sockets only."""
import json
import pathlib
import socket
import ssl
import subprocess
import tempfile
import time
import sys

def main(binary):
    binary=str(pathlib.Path(binary).resolve(strict=True))
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name)
        def openssl(*args):
            subprocess.run(["openssl",*args],cwd=root,check=True,capture_output=True,timeout=30)
        openssl("req","-x509","-newkey","rsa:2048","-nodes","-keyout","ca.key","-out","ca.pem","-subj","/CN=Nexus Test CA","-days","2","-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,keyCertSign,cRLSign")
        for role,eku in (("server","serverAuth"),("client","clientAuth")):
            openssl("req","-new","-newkey","rsa:2048","-nodes","-keyout",role+".key","-out",role+".csr","-subj","/CN=localhost")
            ext="basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage="+eku+"\n"
            if role=="server": ext+="subjectAltName=DNS:localhost,IP:127.0.0.1\n"
            (root/(role+".ext")).write_text(ext)
            openssl("x509","-req","-in",role+".csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial","-out",role+".pem","-days","2","-extfile",role+".ext")
        def run(*args,check=True):
            return subprocess.run([binary,*args],cwd=root,check=check,capture_output=True,text=True,timeout=30)
        (root/"lesson.txt").write_text("NEXUS TLS test")
        run("add","source","lesson.txt")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        address=f"127.0.0.1:{port}"
        with subprocess.Popen([binary,"serve-tls","source",address,"ca.pem","server.pem","server.key"],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as server:
            try:
                for attempt in range(50):
                    if server.poll() is not None:
                        raise RuntimeError("TLS server exited")
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=0.2): pass
                        break
                    except OSError: time.sleep(0.1)
                else: raise RuntimeError("TLS server not listening")
                ctx=ssl.create_default_context(cafile=str(root/"ca.pem"))
                try:
                    with socket.create_connection(("127.0.0.1",port),timeout=3) as raw:
                        with ctx.wrap_socket(raw,server_hostname="localhost") as peer:
                            peer.sendall(b"NEXUS004")
                            received=peer.recv(4)
                            if received: raise AssertionError("unauthenticated peer received inventory")
                except (ssl.SSLError,ConnectionResetError,BrokenPipeError): pass
                wrong=run("pull-tls","wrong",address,"wrong.invalid","ca.pem","client.pem","client.key",check=False)
                assert wrong.returncode!=0,"wrong host accepted"
                assert "Copied 1 objects" in run("pull-tls","destination",address,"localhost","ca.pem","client.pem","client.key").stdout
                assert "Copied 0 objects" in run("pull-tls","destination",address,"localhost","ca.pem","client.pem","client.key").stdout
                assert run("list","source").stdout==run("list","destination").stdout
            finally:
                server.terminate()
                try: server.wait(timeout=5)
                except subprocess.TimeoutExpired: server.kill()
        run("keygen","author.key")
        parent=run("publish","library","author.key","Root","lesson.txt").stdout.strip()
        (root/"child.txt").write_text("Selected knowledge")
        selected=run("publish","library","author.key","Child","child.txt","--parent",parent).stdout.strip()
        (root/"private.txt").write_text("Private knowledge not selected")
        private=run("publish","library","author.key","Private","private.txt").stdout.strip()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        address=f"127.0.0.1:{port}"
        with subprocess.Popen([binary,"serve-selection-tls","library",address,"ca.pem","server.pem","server.key",selected],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as server:
            try:
                for attempt in range(100):
                    if server.poll() is not None:raise RuntimeError("Selection server exited")
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=0.2):pass
                        break
                    except OSError:time.sleep(0.1)
                else:raise RuntimeError("Selection server not listening")
                assert run("pull-selection-tls","received",address,"wrong.invalid","ca.pem","client.pem","client.key",check=False).returncode!=0
                first=run("pull-selection-tls","received",address,"localhost","ca.pem","client.pem","client.key").stdout
                assert "Imported 2 revisions" in first
                report=json.loads(first.split("\n",1)[1])
                assert report["objects"]["downloaded"]==2 and report["revisions"]["downloaded"]==2
                second=run("pull-selection-tls","received",address,"localhost","ca.pem","client.pem","client.key").stdout
                assert "Imported 0 revisions" in second
                report=json.loads(second.split("\n",1)[1])
                for category in ("objects","revisions"):
                    assert report[category]["downloaded"]==0 and report[category]["downloaded_bytes"]==0
                    assert report[category]["reused"]==2
                assert run("read-document","received",private,check=False).returncode!=0
                assert run("read-document","received",parent).returncode==0
                assert run("read-document","received",selected).returncode==0
                assert len(list((root/"received"/"objects").iterdir()))==2
                run("audit","received")
            finally:
                server.terminate()
                try:server.wait(timeout=5)
                except subprocess.TimeoutExpired:server.kill();server.wait()
    print("TLS smoke test passed")
if __name__=="__main__":
    main(sys.argv[1])
