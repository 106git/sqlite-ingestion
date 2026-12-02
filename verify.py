"""Reproducible automated acceptance; only synthetic temporary workspaces are used."""
import hashlib
import json
import platform
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
if __name__=="__main__":
    suite=unittest.defaultTestLoader.discover(str(ROOT/"tests"),top_level_dir=str(ROOT))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    files={str(p.relative_to(ROOT)).replace("\\","/"):hashlib.sha256(p.read_bytes()).hexdigest()
           for directory in ["relay","src","static","tests"] for p in (ROOT/directory).rglob("*")
           if p.is_file() and p.suffix in [".py",".sql",".html",".js",".mjs",".css",".svg"]}
    for name in ["app.py","verify.py","package_demo.py","Start-Demo.ps1","package.json","package-lock.json"]:
        if (ROOT/name).exists():files[name]=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
    receipt={"at":datetime.now(timezone.utc).isoformat(),"status":"PASS" if result.wasSuccessful() else "FAIL",
             "tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
             "skipped":len(result.skipped),"python":platform.python_version(),
             "scope":"Synthetic child-process recovery, SQLite/FTS, source parity and loopback HTTP security.",
             "source_sha256":files,"network_providers_called":0,"production_inputs":0}
    (ROOT/"evidence/acceptance.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    sys.exit(0 if result.wasSuccessful() else 1)
