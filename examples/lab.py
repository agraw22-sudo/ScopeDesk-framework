"""Collect a normal response from an ephemeral loopback fixture for a first run."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from pathlib import Path
from threading import Thread


class Status(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(b'{"service":"ready"}')


def main():
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("directory",type=Path,help="new directory for the exercise")
    folder = cli.parse_args().directory
    folder.mkdir(parents=True,exist_ok=False)
    with HTTPServer(("127.0.0.1",0),Status) as server:
        server.timeout = 5
        thread = Thread(target=server.handle_request)
        thread.start()
        port = server.server_port
        url = f"http://127.0.0.1:{port}/status"
        conn = HTTPConnection("127.0.0.1",port,timeout=5)
        try:
            conn.request("GET","/status")
            reply = conn.getresponse()
            entry = {"request":{"method":"GET","url":url},"response":{"status":reply.status,
                     "content":{"text":reply.read().decode()}}}
        finally:
            conn.close()
            thread.join()
    policy = {"program":"Loopback exercise","authorization":"Self-hosted local fixture",
              "restrictions":"One normal status read","allow":[url],"exclude":[],"methods":["GET"]}
    for name,obj in [("scope.json",policy),("record.har",{"log":{"entries":[entry]}}),
                     ("rules.json",[{"method":"GET","url":url,"role":"observer","expected_status":[200]}])]:
        (folder/name).write_text(json.dumps(obj,indent=2),encoding="utf-8")
    print("Capture, scope and role rule written to",folder)


if __name__ == "__main__":
    main()

