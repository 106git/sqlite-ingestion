"""Extract the actual ZIP, create a fresh venv and run its complete acceptance suite."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
    archive=ROOT/"dist/relay-engineering-showcase.zip"
    parent=ROOT/".runtime/cleanroom"
    parent.mkdir(parents=True,exist_ok=True)
    environment=dict(os.environ)
    environment.pop("PYTHONPATH",None)
    environment.pop("PYTHONHOME",None)
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        folder=Path(temporary)
        with zipfile.ZipFile(archive) as package:
            for item in package.infolist():
                if not (folder/item.filename).resolve().is_relative_to(folder.resolve()):
                    raise RuntimeError("Archive path escaped clean room")
            package.extractall(folder)
        project=folder/"relay-showcase"
        subprocess.run([sys.executable,"-m","venv",str(project/".venv"),"--without-pip"],check=True,env=environment,timeout=60)
        python=project/(".venv/Scripts/python.exe" if os.name=="nt" else ".venv/bin/python")
        result=subprocess.run([str(python),"-B","verify.py"],cwd=project,env=environment,capture_output=True,text=True,timeout=240)
        acceptance=json.loads((project/"evidence/acceptance.json").read_text())
        receipt={"at":datetime.now(timezone.utc).isoformat(),"status":"PASS" if result.returncode==0 else "FAIL",
                 "archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),
                 "fresh_virtual_environment":True,"third_party_runtime_dependencies":0,
                 "tests":acceptance["tests"],"failures":acceptance["failures"],"errors":acceptance["errors"],
                 "scope":"Actual extracted ZIP; complete synthetic acceptance in a new dependency-free virtual environment."}
        (ROOT/"evidence/cleanroom.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
        print(json.dumps(receipt))
        if result.returncode:
            print(result.stderr[-6000:])
            raise SystemExit(result.returncode)

if __name__=="__main__":main()
