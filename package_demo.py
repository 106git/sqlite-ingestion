"""Build an allowlisted private evaluation package; never include local state."""
import hashlib
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ROOT_FILES = ["README.md", "RIGHTS.md", ".gitignore", "Start-Demo.ps1", "app.py",
              "verify.py", "package_demo.py", "requirements.txt", "package.json", "package-lock.json"]
DIRECTORIES = ["relay", "src", "static", "tests", "docs", "evidence"]
EXTENSIONS = {".py", ".sql", ".js", ".mjs", ".html", ".css", ".svg", ".md", ".json", ".png"}

def main():
    files = [ROOT / name for name in ROOT_FILES]
    for directory in DIRECTORIES:
        files.extend(p for p in (ROOT / directory).rglob("*")
                     if p.is_file() and p.suffix in EXTENSIONS
                     and "__pycache__" not in p.parts
                     and p.name not in {"debug-failure.png", "distribution-audit.json", "cleanroom.json"})
    files = sorted(set(files))
    findings = []
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise RuntimeError("Package input escaped project: " + relative)
        if path.suffix == ".png":
            continue
        text = path.read_text(encoding="utf-8")
        patterns = {
            "personal Windows path": r"[A-Za-z]:[\\/]+Users[\\/]+(?:erina|Owner)[\\/]",
            "private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
            "credential value": r"(?i)(?:api_key|client_secret|password|access_token)\s*[=:]\s*['\"][A-Za-z0-9_./+~-]{16,}['\"]",
        }
        for label, pattern in patterns.items():
            if re.search(pattern, text):findings.append({"file":relative,"classification":label})
        for address in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text):
            domain=address.rsplit("@",1)[-1]
            if domain!="example.invalid" and not domain.endswith(".example.invalid"):
                findings.append({"file":relative,"classification":"non-synthetic email"})
    if findings:
        raise RuntimeError("Review package findings: " + json.dumps(findings))
    audit = {
        "at":datetime.now(timezone.utc).isoformat(),"status":"PASS",
        "scope":"Allowlist, symlink/path checks and targeted text scan; not a legal or comprehensive secret certification.",
        "excluded":[".runtime", ".venv", "node_modules", "private inventory reports", "debug-failure.png"],
        "files":{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "findings":findings,"publication_authorised":False,
    }
    audit_path=ROOT/"evidence/distribution-audit.json"
    audit_path.write_text(json.dumps(audit,indent=2),encoding="utf-8")
    files.append(audit_path)
    target=ROOT/"dist/relay-engineering-showcase.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path,"relay-showcase/"+path.relative_to(ROOT).as_posix())
    manifest={"at":audit["at"],"file":target.name,"files":len(files),"bytes":target.stat().st_size,
              "sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"private_evaluation_only":True}
    (target.parent/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(json.dumps(manifest))

if __name__=="__main__":main()
