import pathlib
import subprocess
import tempfile
import sys
import zipfile
import bundle

def main(binary):
    binary=pathlib.Path(binary).resolve(strict=True)
    with tempfile.TemporaryDirectory() as name:
        root=pathlib.Path(name)
        source=root/"source"
        dest=root/"dest"
        key=root/"key"
        lesson=root/"lesson.txt"
        lesson.write_text("Offline educational knowledge",encoding="utf-8")
        bundle.command(binary,"keygen",key)
        revision=bundle.command(binary,"publish",source,key,"Lesson",lesson).strip()
        archive=root/"library.nexus.zip"
        assert bundle.export_bundle(binary,source,archive)==2
        original_bytes=archive.read_bytes()
        try:bundle.export_bundle(binary,source,archive)
        except FileExistsError:pass
        else:raise AssertionError("existing archive overwritten")
        assert archive.read_bytes()==original_bytes
        assert "Imported 1 revisions" in bundle.import_bundle(binary,archive,dest)
        assert "Imported 0 revisions" in bundle.import_bundle(binary,archive,dest)
        assert "Offline educational knowledge" in bundle.command(binary,"read-document",dest,revision)
        other=root/"private.txt"
        other.write_text("Private unrelated material",encoding="utf-8")
        private_id=bundle.command(binary,"publish",source,key,"Private",other).strip()
        child=bundle.command(binary,"publish",source,key,"Lesson two",lesson,"--parent",revision).strip()
        selected=root/"selected.zip"
        assert bundle.export_selected(binary,source,selected,[child])==3
        with zipfile.ZipFile(selected) as z:
            assert "revisions/"+private_id not in z.namelist()
            assert "revisions/"+revision in z.namelist()
            assert "revisions/"+child in z.namelist()
        selected_dest=root/"selected-dest"
        assert "Imported 2 revisions" in bundle.import_bundle(binary,selected,selected_dest)
        assert "Imported 0 revisions" in bundle.import_bundle(binary,selected,selected_dest)
        bad=root/"bad.zip"
        with zipfile.ZipFile(bad,"w") as z:z.writestr("../escape","bad")
        try:bundle.import_bundle(binary,bad,dest)
        except ValueError:pass
        else:raise AssertionError("unsafe ZIP accepted")
        corrupt=root/"corrupt.zip"
        with zipfile.ZipFile(archive) as original,zipfile.ZipFile(corrupt,"w") as z:
            for n in original.namelist():z.writestr(n,b"tampered" if n.startswith("objects/") else original.read(n))
        try:bundle.import_bundle(binary,corrupt,dest)
        except subprocess.CalledProcessError:pass
        else:raise AssertionError("corruption accepted")
    print("Offline bundle smoke test passed")
if __name__=="__main__":main(sys.argv[1])
