"""Resolve bundled resources without relying on the working directory."""
import sys
from pathlib import Path

def resource(relative):
    root=Path(sys._MEIPASS) if getattr(sys,"frozen",False) else Path(__file__).resolve().parent.parent
    return root / relative
