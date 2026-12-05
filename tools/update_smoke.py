"""Real CLI and HTTP signed release/capsule verification; no production keys."""
import json,pathlib,re,subprocess,sys,tempfile,threading,urllib.request,urllib.error
from urllib.parse import urlencode
from http.server import HTTPServer
import hub,download_update,io
def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);key=root/"key";lib=root/"library";lib.mkdir()
        def run(*args,check=True):return subprocess.run([str(binary),*map(str,args)],check=check,capture_output=True,encoding="utf-8",timeout=30)
        pin=run("keygen",key).stdout.strip()
        artifact=root/"nexus.apk";artifact.write_bytes(b"synthetic package")
        current=run("version").stdout.strip()
        major,minor,patch=map(int,current.split("."))
        newer=f"{major}.{minor+1}.0"
        later=f"{major}.{minor+2}.0"
        manifest=root/"release.json";run("sign-update",key,newer,"android",artifact,manifest)
        assert json.loads(run("check-update",manifest,pin,current,"android").stdout)["status"]=="update_available"
        assert json.loads(run("check-update",manifest,pin,later,"android").stdout)["status"]=="older_version_rejected"
        assert run("check-update",manifest,"0"*64,current,"android",check=False).returncode!=0
        assert run("check-update",manifest,pin,current,"ios",check=False).returncode!=0
        assert json.loads(run("verify-update-package",manifest,pin,current,"android",artifact).stdout)["package_verified"]
        # Inject a fake HTTP source; real signed manifest and engine verification.
        class Response(io.BytesIO):
            status=200
            def __init__(self,payload,url):
                super().__init__(payload);self.url=url;self.headers={"Content-Length":str(len(payload))}
            def geturl(self):return self.url
        class Opener:
            def __init__(self,payload):self.payload=payload
            def open(self,request,timeout):
                assert request.full_url==download_update.REPO+"v"+newer+"/nexus.apk"
                return Response(self.payload,request.full_url)
        output=root/"downloads";output.mkdir()
        result=download_update.download(binary,manifest,pin,"android",output,opener=Opener(b"synthetic package"))
        assert result["package_verified"] and not result["installed"]
        assert (output/"nexus.apk").read_bytes()==b"synthetic package"
        try:download_update.download(binary,manifest,pin,"android",output,opener=Opener(b"synthetic package"))
        except FileExistsError:pass
        else:raise AssertionError("download overwrite")
        bad=root/"bad-download";bad.mkdir()
        try:download_update.download(binary,manifest,pin,"android",bad,opener=Opener(b"Xynthetic package"))
        except subprocess.CalledProcessError:pass
        else:raise AssertionError("corrupt download accepted")
        assert not list(bad.iterdir())
        assert not download_update.allowed_url("https://github.com.evil.invalid/ADRI2LX/NEXUS/releases/download/v1/x")
        assert not download_update.allowed_url("http://release-assets.githubusercontent.com/file")
        artifact.write_bytes(b"altered package")
        assert run("verify-update-package",manifest,pin,current,"android",artifact,check=False).returncode!=0
        doc=root/"lesson.txt";doc.write_bytes("Éducation et maji".encode())
        rid=run("publish",lib,key,"Lesson",doc).stdout.strip()
        capsule=root/"capsule.json";run("export-signed-text",lib,rid,capsule)
        view=json.loads(run("inspect-signed-text",capsule).stdout)
        assert view["signature_verified"] and not view["ancestry_verified"] and view["text"]=="Éducation et maji"
        assert run("export-signed-text",lib,rid,capsule,check=False).returncode!=0
        row=json.loads(capsule.read_text(encoding="utf-8"));row["text"]="Tampered";capsule.write_text(json.dumps(row),encoding="utf-8")
        assert run("inspect-signed-text",capsule,check=False).returncode!=0
        # Actual desktop -> mobile-compatible batch -> independent desktop history.
        child=root/"child.txt";child.write_bytes(b"Follow-up knowledge")
        child_id=run("publish",lib,key,"Child",child,"--parent",rid).stdout.strip()
        private=root/"private.txt";private.write_bytes(b"Private unrelated knowledge")
        private_id=run("publish",lib,key,"Private",private).stdout.strip()
        batch=root/"batch.json";run("export-text-bundle",lib,batch,child_id)
        report=json.loads(run("inspect-text-bundle",batch).stdout)
        assert report["documents"]==2 and report["ancestry_complete"]
        rows=json.loads(batch.read_text(encoding="utf-8"))
        assert {c["id"] for c in rows["capsules"]}=={rid,child_id}
        other=root/"other"
        assert "Imported 2 revisions" in run("import-text-bundle",other,batch).stdout
        assert "Imported 0 revisions" in run("import-text-bundle",other,batch).stdout
        assert run("read-document",other,private_id,check=False).returncode!=0
        assert json.loads(run("read-document",other,child_id).stdout)["parents"]==[rid]
        partial=root/"partial.json"
        rows["capsules"]=[c for c in rows["capsules"] if c["id"]==child_id]
        partial.write_text(json.dumps(rows),encoding="utf-8")
        report=json.loads(run("inspect-text-bundle",partial).stdout)
        assert not report["ancestry_complete"] and report["missing_parents"]==[rid]
        assert run("import-text-bundle",root/"rejected",partial,check=False).returncode!=0
        rows["capsules"][0]["text"]="Tampered"
        partial.write_text(json.dumps(rows),encoding="utf-8")
        assert run("inspect-text-bundle",partial,check=False).returncode!=0
        assert not (root/"rejected").exists()
        with HTTPServer(("127.0.0.1",0),hub.make_handler(binary,lib)) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                base=f"http://127.0.0.1:{server.server_port}";opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(base+"/updates",timeout=20) as r:page=r.read().decode()
                token=re.search(r'name="csrf" value="([0-9a-f]{64})"',page).group(1)
                form={"csrf":token,"signer":pin,"platform":"android","manifest":manifest.read_text(encoding="utf-8")}
                def post(fields,origin=base):
                    req=urllib.request.Request(base+"/updates",data=urlencode(fields).encode(),headers={"Origin":origin})
                    try:
                        with opener.open(req,timeout=20) as r:return r.status,r.read().decode()
                    except urllib.error.HTTPError as e:return e.code,e.read().decode()
                status,body=post(form)
                assert status==200 and "update available" in body and "Package not verified" in body
                assert post(form,"https://evil.invalid")[0]==403
                assert post(dict(form,csrf="0"*64))[0]==403
                assert post(dict(form,signer="0"*64))[0]==400
            finally:server.shutdown();t.join(timeout=5)
    print("Signed update and portable capsule CLI/HTTP smoke test passed")
if __name__=="__main__":main(sys.argv[1])
