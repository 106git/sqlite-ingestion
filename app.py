"""Loopback HTTP server for inspecting synthetic SQLite ingestion."""
import argparse
import hmac
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from relay.engine import Engine, BusyError
from relay.search import query, document

ROOT=Path(__file__).resolve().parent

def create_server(port=8768, workspace=None):
    workspace=Path(workspace or ROOT/".runtime").resolve()
    if not workspace.is_relative_to(ROOT/".runtime"):
        raise ValueError("Workspace must remain inside the portfolio .runtime directory")
    engine=Engine(workspace)
    token=secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def trusted(self):
            allowed={"127.0.0.1:%d"%self.server.server_port,"localhost:%d"%self.server.server_port}
            hosts=self.headers.get_all("Host",[])
            return len(hosts)==1 and hosts[0] in allowed

        def send(self,code,body,kind="application/json",download=False):
            if kind=="application/json":
                body=json.dumps(body,ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type",kind+"; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            if download:
                self.send_header("Content-Disposition",'attachment; filename="relay-evidence.json"')
            try:
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                pass  # A closed browser must not affect the worker or trigger a second response.

        def evidence(self):
            result={}
            for name in ["historical","source-provenance","acceptance","browser-validation"]:
                path=ROOT/"evidence"/(name+".json")
                result[name]=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status":"NOT_YET_RUN"}
            result["live_verification"]=engine.status()["verification"]
            return result

        def do_GET(self):
            if not self.trusted():
                return self.send(403,{"error":"Untrusted Host header"})
            origin=self.headers.get("Origin")
            if origin and origin not in {"http://127.0.0.1:%d"%self.server.server_port,"http://localhost:%d"%self.server.server_port}:
                return self.send(403,{"error":"Cross-origin access denied"})
            parsed=urlparse(self.path)
            params=parse_qs(parsed.query,keep_blank_values=True)
            try:
                if parsed.path=="/api/session":
                    return self.send(200,{"token":token,"synthetic":True})
                if parsed.path=="/api/status":
                    return self.send(200,engine.status())
                if parsed.path=="/api/evidence":
                    return self.send(200,self.evidence())
                if parsed.path=="/api/download":
                    return self.send(200,self.evidence(),download=True)
                if parsed.path=="/api/query":
                    if set(params)-{"name","q","topic"} or any(len(v)!=1 for v in params.values()):
                        raise ValueError("Only named, parameterized query inputs are supported")
                    return self.send(200,query(engine.active or workspace/"absent",params.get("name",["search"])[0],params.get("q",["checkpoint"])[0],params.get("topic",[""])[0]))
                if parsed.path=="/api/document":
                    return self.send(200,document(engine.active or workspace/"absent",params.get("id",[""])[0]))
                if parsed.path=="/api/code":
                    selected={
                      "ledger":("src/storage.py","    def ingest_page(",53),
                      "search":("relay/search.py","def readonly(",11),
                      "recovery":("relay/worker.py",'        if action == "fault_before"',20),
                      "normalizer":("src/normalizer.py","def content_hash(",7),
                    }
                    ident=params.get("id",["ledger"])[0]
                    if ident not in selected:raise ValueError("Unknown code example")
                    file,needle,length=selected[ident]
                    lines=(ROOT/file).read_text(encoding="utf-8").splitlines()
                    start=next(i for i,l in enumerate(lines) if l.startswith(needle))
                    return self.send(200,{"file":file,"line":start+1,"code":"\n".join(lines[start:start+length]),"reuse":"See source provenance for exact reused modules and demo orchestration."})
                static={"/":"index.html","/app.js":"app.js","/styles.css":"styles.css","/favicon.svg":"favicon.svg"}
                if parsed.path not in static:
                    return self.send(404,{"error":"Not found"})
                filename=static[parsed.path]
                mime={"html":"text/html","js":"application/javascript","css":"text/css","svg":"image/svg+xml"}[filename.rsplit(".",1)[1]]
                return self.send(200,(ROOT/"static"/filename).read_bytes(),mime)
            except ValueError as exc:
                self.send(400,{"error":str(exc)})
            except Exception:
                self.send(500,{"error":"Local evidence is temporarily unavailable; retry after the worker completes."})

        def do_POST(self):
            if not self.trusted():
                return self.send(403,{"error":"Untrusted Host header"})
            allowed={"http://127.0.0.1:%d"%self.server.server_port,"http://localhost:%d"%self.server.server_port}
            if self.headers.get("Origin") not in allowed or not hmac.compare_digest(self.headers.get("X-Demo-Token",""),token):
                return self.send(403,{"error":"Same-origin demo token required"})
            if self.path!="/api/actions":
                return self.send(404,{"error":"Not found"})
            lengths=self.headers.get_all("Content-Length",[])
            if self.headers.get_all("Transfer-Encoding") or len(lengths)!=1 or not lengths[0].isdigit():
                return self.send(400,{"error":"Bounded Content-Length required"})
            length=int(lengths[0])
            if not 0<length<=2048:
                # Drain only a small bounded body so a TCP reset does not hide 413.
                self.connection.settimeout(1)
                try:self.rfile.read(min(length,8192))
                except (TimeoutError,ConnectionError):pass
                return self.send(413,{"error":"Demo control body exceeds its limit"})
            if self.headers.get("Content-Type","").split(";",1)[0]!="application/json":
                return self.send(415,{"error":"JSON body required"})
            try:
                body=json.loads(self.rfile.read(length))
                if not isinstance(body,dict) or set(body)!={"action"} or not isinstance(body["action"],str):
                    raise ValueError("Only an allowlisted action is accepted")
                result=engine.start(body["action"])
                self.send(202,result)
            except BusyError as exc:
                self.send(409,{"error":str(exc)})
            except (ValueError,TypeError) as exc:
                self.send(400,{"error":str(exc)})

    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    server.daemon_threads=True
    server.engine=engine
    server.demo_token=token
    return server

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Inspect recoverable ingestion with a local synthetic SQLite feed")
    parser.add_argument("--port",type=int,default=8768)
    args=parser.parse_args()
    server=create_server(args.port)
    print("SQLite ingestion is running at http://127.0.0.1:%d — synthetic data only. Ctrl+C to stop."%server.server_port,flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
