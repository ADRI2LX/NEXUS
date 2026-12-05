"""Import local text, HTML, EPUB and PDF into signed NEXUS documents.
PDF text extraction is optional (pypdf). No OCR, remote fetching or script execution.
"""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import tempfile
import zipfile
import stat
MAX_INPUT=64*1024*1024
MAX_TEXT=2*1024*1024
class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden=0
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.hidden+=1
        elif tag in ("p","div","br","h1","h2","h3","li","section") and not self.hidden:self.parts.append("\n")
    def handle_endtag(self,tag):
        if tag in ("script","style") and self.hidden:self.hidden-=1
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)
    def text(self):
        return "\n".join(" ".join(line.split()) for line in "".join(self.parts).splitlines() if line.strip())
def html_text(data):
    parser=TextParser()
    parser.feed(data.decode("utf-8",errors="replace"))
    parser.close()
    return parser.text()
def extract(path):
    path=Path(path)
    if path.stat().st_size>MAX_INPUT:raise ValueError("input exceeds 64 MiB")
    suffix=path.suffix.lower()
    if suffix in (".txt",".md"):text=path.read_text(encoding="utf-8")
    elif suffix in (".html",".htm"):text=html_text(path.read_bytes())
    elif suffix==".epub":
        parts=[]
        with zipfile.ZipFile(path) as z:
            entries=z.infolist()
            if len(entries)>2048:raise ValueError("too many EPUB entries")
            names=set()
            total=0
            for e in entries:
                if e.filename in names:raise ValueError("duplicate EPUB entry")
                names.add(e.filename)
                if not e.filename.lower().endswith((".html",".xhtml",".htm")):continue
                if e.file_size>MAX_TEXT or e.flag_bits&1 or stat.S_IFMT(e.external_attr>>16) not in (0,stat.S_IFREG):raise ValueError("invalid EPUB member")
                total+=e.file_size
                if total>8*MAX_TEXT:raise ValueError("EPUB text exceeds input limit")
                with z.open(e) as f:
                    data=f.read(MAX_TEXT+1)
                if len(data)>MAX_TEXT:raise ValueError("EPUB member too large")
                parts.append((e.filename,html_text(data)))
        text="\n\n".join(body for _,body in sorted(parts))
    elif suffix==".pdf":
        try:from pypdf import PdfReader
        except ImportError as e:raise ValueError("PDF requires optional pypdf package") from e
        reader=PdfReader(str(path))
        if reader.is_encrypted or len(reader.pages)>300:raise ValueError("encrypted PDF or page limit")
        parts=[]
        size=0
        for page in reader.pages:
            body=page.extract_text() or ""
            size+=len(body.encode())
            if size>MAX_TEXT:raise ValueError("extracted text exceeds limit")
            parts.append(body)
        text="\n\n".join(parts)
    else:raise ValueError("unsupported format")
    if not text.strip() or len(text.encode())>MAX_TEXT:raise ValueError("empty text or extracted text exceeds 2 MiB")
    return text
def publish(binary,library,key,path,title,sources):
    text=extract(path)
    with tempfile.TemporaryDirectory() as root:
        out=Path(root)/"document.txt"
        out.write_text(text,encoding="utf-8")
        args=[str(binary),"publish",str(library),str(key),title,str(out)]
        for source in sources:args.extend(["--source",source])
        return subprocess.run(args,check=True,capture_output=True,text=True,encoding="utf-8",timeout=60).stdout.strip()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("binary","library","key","file"):p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--title")
    p.add_argument("--source",action="append",default=[])
    args=p.parse_args()
    print(publish(args.binary.resolve(strict=True),args.library,args.key,args.file,args.title or args.file.stem,args.source))
if __name__=="__main__":main()
