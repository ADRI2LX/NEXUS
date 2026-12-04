"""Local image metadata and optional OCR. Never uploads images."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings
MAX_FILE=32*1024*1024
MAX_PIXELS=16_000_000
def inspect(path,ocr=False,language="eng"):
    try:from PIL import Image
    except ImportError as e:raise ValueError("Install optional Pillow package for image inspection") from e
    path=Path(path)
    if path.stat().st_size>MAX_FILE:raise ValueError("image exceeds 32 MiB")
    with warnings.catch_warnings():
        warnings.simplefilter("error",Image.DecompressionBombWarning)
        with Image.open(path) as img:
            if img.format not in ("PNG","JPEG","WEBP","BMP","TIFF"):raise ValueError("unsupported image format")
            width,height=img.size
            if width*height>MAX_PIXELS or getattr(img,"n_frames",1)!=1:raise ValueError("image pixel limit or multiple frames")
            img.load()
            report={"format":img.format,"width":width,"height":height,"mode":img.mode,"ocr_text":None}
            if ocr:
                if language not in ("eng","fra","swa","eng+fra"):raise ValueError("unsupported OCR language selection")
                exe=shutil.which("tesseract")
                if not exe:raise ValueError("optional Tesseract executable is not installed")
                with tempfile.TemporaryDirectory() as t:
                    safe=Path(t)/"image.png"
                    img.convert("RGB").save(safe)
                    p=subprocess.run([exe,str(safe),"stdout","-l",language],capture_output=True,timeout=60,check=True)
                    report["ocr_text"]=p.stdout[:1000000].decode("utf-8",errors="replace")
    return report
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("image",type=Path)
    p.add_argument("--ocr",action="store_true")
    p.add_argument("--language",default="eng")
    a=p.parse_args()
    print(json.dumps(inspect(a.image,a.ocr,a.language),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
