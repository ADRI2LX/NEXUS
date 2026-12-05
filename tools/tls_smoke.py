"""Mutual TLS smoke test with ephemeral certificates, local sockets only."""
import json
import pathlib
import socket
import ssl
import subprocess
import tempfile
import time
import sys
import struct
import threading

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
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
            udp.bind(("127.0.0.1",0));discovery_port=udp.getsockname()[1]
        discovery_address=f"127.0.0.1:{discovery_port}"
        with subprocess.Popen([binary,"announce-peer",discovery_address,"7878","author.key","server.pem"],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True) as announcer:
            try:
                peers=[]
                for attempt in range(5):
                    if announcer.poll() is not None:raise RuntimeError(announcer.stderr.read())
                    peers=json.loads(run("discover-peers",discovery_address,"1").stdout)
                    if peers:break
                assert len(peers)==1 and peers[0]["challenge_verified"] and not peers[0]["trusted"]
                assert peers[0]["endpoint"]=="127.0.0.1:7878"
                pin=peers[0]["certificate_fingerprint"]
                assert len(pin)==64
            finally:
                announcer.terminate()
                try:announcer.wait(timeout=5)
                except subprocess.TimeoutExpired:announcer.kill();announcer.wait()
        # Real mTLS session deliberately interrupted during the second object.
        ids=sorted([json.loads(run("inspect","library",rid).stdout)["revision"]["object"] for rid in (parent,selected)])
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(root/"server.pem"),str(root/"server.key"))
        context.load_verify_locations(cafile=str(root/"ca.pem"))
        context.verify_mode=ssl.CERT_REQUIRED
        errors=[]
        def exact(peer,n):
            result=b""
            while len(result)<n:
                chunk=peer.recv(n-len(result))
                if not chunk:raise EOFError("truncated test request")
                result+=chunk
            return result
        def send_frame(peer,data):
            peer.sendall(struct.pack(">I",len(data))+data)
        def receive_frame(peer):
            n=struct.unpack(">I",exact(peer,4))[0]
            assert n<=64
            return exact(peer,n)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(10)
            broken_address=f"127.0.0.1:{listener.getsockname()[1]}"
            def interrupt():
                try:
                    raw,_=listener.accept()
                    with raw:
                        raw.settimeout(10)
                        with context.wrap_socket(raw,server_side=True) as peer:
                            assert exact(peer,8)==b"NEXLIB01";peer.sendall(b"NEXLIB01")
                            assert exact(peer,8)==b"NEXUS004";send_frame(peer,json.dumps(ids).encode())
                            assert receive_frame(peer)==ids[0].encode()
                            send_frame(peer,(root/"library"/"objects"/ids[0]).read_bytes())
                            assert receive_frame(peer)==ids[1].encode()
                            peer.sendall(struct.pack(">I",100)+b"partial")
                except Exception as e:errors.append(e)
            worker=threading.Thread(target=interrupt,daemon=True);worker.start()
            interrupted=run("resume-selection-tls","cache","resumed",broken_address,"localhost","ca.pem","client.pem","client.key",check=False)
            worker.join(timeout=12)
            assert not worker.is_alive() and not errors,errors
            assert interrupted.returncode!=0
        assert sorted(p.name for p in (root/"cache"/"objects").iterdir())==[ids[0]]
        assert not list((root/"resumed"/"revisions").iterdir())
        # One invocation must recover automatically after the same TLS interruption.
        errors.clear()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0));listener.listen(2);listener.settimeout(12)
            auto_address=f"127.0.0.1:{listener.getsockname()[1]}"
            def auto_peer():
                interrupt()
                if errors:return
                try:
                    raw,_=listener.accept()
                    with raw:
                        raw.settimeout(10)
                        with context.wrap_socket(raw,server_side=True) as peer:
                            assert exact(peer,8)==b"NEXLIB01";peer.sendall(b"NEXLIB01")
                            assert exact(peer,8)==b"NEXUS004";send_frame(peer,json.dumps(ids).encode())
                            assert receive_frame(peer)==ids[1].encode()
                            send_frame(peer,(root/"library"/"objects"/ids[1]).read_bytes())
                            assert receive_frame(peer)==b""
                            revisions=sorted([parent,selected])
                            assert exact(peer,8)==b"NEXUS004";send_frame(peer,json.dumps(revisions).encode())
                            for rid in revisions:
                                assert receive_frame(peer)==rid.encode()
                                send_frame(peer,(root/"library"/"revisions"/rid).read_bytes())
                            assert receive_frame(peer)==b""
                except Exception as e:errors.append(e)
            worker=threading.Thread(target=auto_peer,daemon=True);worker.start()
            auto=run("retry-selection-tls","auto-cache","auto-received",auto_address,"localhost","ca.pem","client.pem","client.key","3",check=False)
            worker.join(timeout=14)
            assert not worker.is_alive() and not errors,errors
            assert auto.returncode==0,auto.stderr
            report=json.loads(auto.stdout.split("\n",1)[1])
            assert report["attempts"]==2 and report["imported"]==2
            assert report["objects"]["resumed"]==1 and report["objects"]["downloaded"]==1
            assert report["revisions"]["downloaded"]==2
            assert "retry 2/3" in auto.stderr
            assert run("read-document","auto-received",private,check=False).returncode!=0
            assert run("read-document","auto-received",selected).returncode==0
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
                wrong=run("retry-selection-tls","bad-cache","bad-dest",address,"wrong.invalid","ca.pem","client.pem","client.key","3",check=False)
                assert wrong.returncode!=0 and "retry " not in wrong.stderr,wrong.stderr
                assert not list((root/"bad-dest"/"revisions").iterdir())
                bad_pin="0"*64 if pin!="0"*64 else "1"*64
                rejected=run("pull-paired-tls","pin-cache","pin-dest",address,"localhost","ca.pem","client.pem","client.key","3",bad_pin,check=False)
                assert rejected.returncode!=0 and "fingerprint mismatch" in rejected.stderr and "retry " not in rejected.stderr,rejected.stderr
                assert not list((root/"pin-cache"/"objects").iterdir())
                assert not list((root/"pin-dest"/"revisions").iterdir())
                paired=run("pull-paired-tls","pin-cache","pin-dest",address,"localhost","ca.pem","client.pem","client.key","3",pin)
                assert json.loads(paired.stdout.split("\n",1)[1])["imported"]==2
                assert run("read-document","pin-dest",private,check=False).returncode!=0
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
                resumed=run("resume-selection-tls","cache","resumed",address,"localhost","ca.pem","client.pem","client.key").stdout
                report=json.loads(resumed.split("\n",1)[1])
                assert report["imported"]==2
                assert report["objects"]["resumed"]==1 and report["objects"]["downloaded"]==1
                assert report["revisions"]["downloaded"]==2
                assert run("read-document","resumed",selected).returncode==0
                assert run("read-document","resumed",private,check=False).returncode!=0
                assert run("resume-selection-tls","resumed","resumed",address,"localhost","ca.pem","client.pem","client.key",check=False).returncode!=0
                repeated=run("resume-selection-tls","cache","resumed",address,"localhost","ca.pem","client.pem","client.key").stdout
                report=json.loads(repeated.split("\n",1)[1])
                assert report["imported"]==0 and report["objects"]["resumed"]==2 and report["revisions"]["resumed"]==2
                assert report["objects"]["downloaded_bytes"]==0 and report["revisions"]["downloaded_bytes"]==0
                assert run("read-document","received",private,check=False).returncode!=0
                assert run("read-document","received",parent).returncode==0
                assert run("read-document","received",selected).returncode==0
                assert len(list((root/"received"/"objects").iterdir()))==2
                run("audit","received")
            finally:
                server.terminate()
                try:server.wait(timeout=5)
                except subprocess.TimeoutExpired:server.kill();server.wait()
        # Persistent outgoing approval and live incoming allow-list on a real TLS server.
        client_pin=run("certificate-fingerprint","client.pem").stdout.strip()
        identity=peers[0]["identity_fingerprint"]
        client_identity="d"*64 if identity!="d"*64 else "e"*64
        run("peer-approve","outgoing.db",identity,pin,"Research server","localhost")
        # Unrelated approved certificate keeps the incoming registry valid but denies this client.
        run("peer-approve","incoming.db",identity,pin,"Other peer","localhost")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        address=f"127.0.0.1:{port}"
        with subprocess.Popen([binary,"serve-known-peers","incoming.db","library",address,"ca.pem","server.pem","server.key",selected],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as server:
            try:
                for attempt in range(100):
                    if server.poll() is not None:raise RuntimeError("Managed server exited")
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=0.2):pass
                        break
                    except OSError:time.sleep(0.1)
                else:raise RuntimeError("Managed server not listening")
                args=("pull-known-peer","outgoing.db",identity,"managed-cache","managed-dest",address,"ca.pem","client.pem","client.key","1")
                assert run(*args,check=False).returncode!=0
                assert not list((root/"managed-cache"/"objects").iterdir())
                run("peer-approve","incoming.db",client_identity,client_pin,"Approved client","localhost")
                report=json.loads(run(*args).stdout.split("\n",1)[1])
                assert report["imported"]==2
                assert run("read-document","managed-dest",private,check=False).returncode!=0
                run("peer-revoke","incoming.db",client_identity)
                assert run(*args,check=False).returncode!=0
                rows=json.loads(run("peer-list","incoming.db").stdout)
                assert any(p["identity"]==client_identity and p["revoked"] for p in rows)
                run("peer-revoke","outgoing.db",identity)
                rejected=run(*args,check=False)
                assert rejected.returncode!=0 and "peer revoked" in rejected.stderr,rejected.stderr
            finally:
                server.terminate()
                try:server.wait(timeout=5)
                except subprocess.TimeoutExpired:server.kill();server.wait()
        # One-shot mobile-compatible transfer, real mutual TLS, independently pinned leaves.
        run("export-text-bundle","library","selected-batch.json",selected)
        def fresh_address():
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                return f"127.0.0.1:{sock.getsockname()[1]}"
        def write_profile(address,hostname="localhost"):
            (root/"transfer-profile.json").write_text(json.dumps({
                "endpoint":address,"hostname":hostname,
                "ca_pem":(root/"ca.pem").read_text(),
                "client_cert_pem":(root/"client.pem").read_text(),
                "client_key_pem":(root/"client.key").read_text()
            }),encoding="utf-8")
        def transfer(name,server_pin,allowed_pin,hostname="localhost",expected=True):
            address=fresh_address()
            write_profile(address,hostname)
            out=name+".json"
            with subprocess.Popen([binary,"serve-text-bundle","selected-batch.json",address,"ca.pem","server.pem","server.key",allowed_pin],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True) as server:
                try:
                    assert server.stderr.readline().strip()=="Ready for one approved connection"
                    received=run("receive-text-bundle","transfer-profile.json",server_pin,out,check=False)
                    code=server.wait(timeout=15)
                    if expected:
                        assert received.returncode==0,received.stderr
                        assert code==0 and (root/out).read_bytes()==(root/"selected-batch.json").read_bytes()
                        assert json.loads(received.stdout)["ancestry_complete"]
                    else:
                        assert received.returncode!=0 and not (root/out).exists()
                finally:
                    if server.poll() is None:server.kill();server.wait()
        transfer("direct-ok",pin,client_pin)
        # Same profile-backed sender used by the native bridge.
        address=fresh_address();write_profile(address)
        (root/"sender-profile.json").write_text(json.dumps({
            "bind":address,"ca_pem":(root/"ca.pem").read_text(),
            "server_cert_pem":(root/"server.pem").read_text(),
            "server_key_pem":(root/"server.key").read_text()
        }),encoding="utf-8")
        with subprocess.Popen([binary,"serve-profile-bundle","selected-batch.json","sender-profile.json",client_pin],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True) as server:
            try:
                assert server.stderr.readline().strip()=="Ready for one approved connection"
                run("receive-text-bundle","transfer-profile.json",pin,"profile-received.json")
                assert server.wait(timeout=15)==0
                assert (root/"profile-received.json").read_bytes()==(root/"selected-batch.json").read_bytes()
            finally:
                if server.poll() is None:server.kill();server.wait()
        assert run("serve-profile-bundle","selected-batch.json","sender-profile.json","invalid",check=False).returncode!=0
        for out,expected in [("confirmed.json",True),("confirmed.json",False)]:
            address=fresh_address();write_profile(address)
            profile=json.loads((root/"sender-profile.json").read_text());profile["bind"]=address
            (root/"sender-profile.json").write_text(json.dumps(profile),encoding="utf-8")
            with subprocess.Popen([binary,"serve-confirmed-bundle","selected-batch.json","sender-profile.json",client_pin],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as server:
                try:
                    assert server.stderr.readline().strip()=="Ready for one approved connection"
                    r=run("receive-confirmed-bundle","transfer-profile.json",pin,out,check=False)
                    stdout,_=server.communicate(timeout=15)
                    assert server.returncode==0
                    assert json.loads(stdout)["receiver_save_reported"]==expected
                    assert (r.returncode==0)==expected
                    if expected:assert json.loads(r.stdout)["receipt_sent"]
                finally:
                    if server.poll() is None:server.kill();server.wait()
        import pair_devices
        address=fresh_address()
        pair=pair_devices.make_pair(binary,address,root/"generated-pair",2)
        with subprocess.Popen([binary,"serve-confirmed-bundle","selected-batch.json","generated-pair/sender.json",pair["client_pin"]],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as server:
            try:
                assert server.stderr.readline().strip()=="Ready for one approved connection"
                run("receive-confirmed-bundle","generated-pair/receiver.json",pair["server_pin"],"generated-received.json")
                stdout,_=server.communicate(timeout=15)
                assert server.returncode==0 and json.loads(stdout)["receiver_save_reported"]
            finally:
                if server.poll() is None:server.kill();server.wait()
        assert set(p.name for p in (root/"generated-pair").iterdir())=={"sender.json","receiver.json","fingerprints.json"}
        try:pair_devices.make_pair(binary,address,root/"generated-pair",2)
        except FileExistsError:pass
        else:raise AssertionError("pair overwrite")
        transfer("direct-wrong-server","0"*64,client_pin,expected=False)
        transfer("direct-wrong-client",pin,"0"*64,expected=False)
        transfer("direct-wrong-name",pin,client_pin,"wrong.invalid",False)
        assert "Imported 2 revisions" in run("import-text-bundle","direct-library","direct-ok.json").stdout
        assert run("read-document","direct-library",private,check=False).returncode!=0
        # A TLS-authenticated but truncated response must not be saved.
        errors.clear()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0));listener.listen(1);listener.settimeout(10)
            write_profile(f"127.0.0.1:{listener.getsockname()[1]}")
            def broken_bundle():
                try:
                    raw,_=listener.accept()
                    with raw:
                        raw.settimeout(10)
                        with context.wrap_socket(raw,server_side=True) as peer:
                            assert exact(peer,8)==b"NEXBND01"
                            peer.sendall(struct.pack(">I",100)+b"partial")
                except Exception as e:errors.append(e)
            worker=threading.Thread(target=broken_bundle,daemon=True);worker.start()
            assert run("receive-text-bundle","transfer-profile.json",pin,"direct-truncated.json",check=False).returncode!=0
            worker.join(timeout=12)
            assert not worker.is_alive() and not errors,errors
            assert not (root/"direct-truncated.json").exists()
    print("TLS smoke test passed")
if __name__=="__main__":
    main(sys.argv[1])
