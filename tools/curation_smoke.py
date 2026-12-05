"""End-to-end curated learning dataset using the actual signed Rust library."""
import json,pathlib,subprocess,sys,tempfile
import curated_dataset as curated
import learning

def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name);lib=root/"library";key=root/"key"
        def run(*args):return subprocess.run([str(binary),*map(str,args)],check=True,capture_output=True,encoding="utf-8",timeout=30).stdout.strip()
        run("keygen",key)
        entries=[]
        for i,(text,label) in enumerate([("river water","nature"),("rain lake","nature"),("python code","tech"),("computer software","tech"),("water rain","nature"),("python software","tech")]):
            path=root/f"{i}.txt";path.write_bytes(text.encode("utf-8"))
            ident=run("publish",lib,key,"Lesson "+str(i),path)
            entries.append({"revision_id":ident,"label":label,"rights":"Synthetic test material created for this test"})
        selection=root/"selection.json";selection.write_text(json.dumps(entries[:4]),encoding="utf-8")
        train=root/"train.jsonl";test=root/"test.jsonl"
        assert curated.build(binary,lib,selection,train)["samples"]==4
        assert curated.verify(binary,lib,train)["source_integrity_verified"]
        selection.write_text(json.dumps(entries[4:]),encoding="utf-8")
        curated.build(binary,lib,selection,test)
        assert learning.train_and_evaluate(train,test)["evaluation"]["accuracy"]==1.0
        original=train.read_bytes()
        train.write_bytes(original.replace(b"river water",b"river altered"))
        try:curated.verify(binary,lib,train)
        except ValueError:pass
        else:raise AssertionError("altered dataset accepted")
        train.write_bytes(original)
        author=curated.read_source(binary,lib,entries[0]["revision_id"])["author"]
        trust=root/"trust.json";trust.write_text(json.dumps({"authors":{author:"blocked"}}),encoding="utf-8")
        try:curated.verify(binary,lib,train,trust)
        except ValueError:pass
        else:raise AssertionError("blocked source accepted")
        trust.write_text(json.dumps({"authors":{author:"trusted"}}),encoding="utf-8")
        assert curated.verify(binary,lib,train,trust)["samples"]==4
        selection.write_text(json.dumps([entries[0],entries[0]]),encoding="utf-8")
        try:curated.build(binary,lib,selection,root/"duplicate.jsonl")
        except ValueError:pass
        else:raise AssertionError("duplicate source accepted")
        assert not (root/"duplicate.jsonl").exists()
    print("Signed knowledge curation and training smoke test passed")
if __name__=="__main__":main(sys.argv[1])
