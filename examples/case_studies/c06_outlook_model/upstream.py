"""The same model as a tiny HTTP service, the way a model often already runs (container, GPU box, lab server).

POST /predict {"oni_jas": 1.2} with header X-API-Key: $OUTLOOK_UPSTREAM_KEY
    python c06_outlook_model/upstream.py --port 9900
"""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from outlook import predict


class Handler(BaseHTTPRequestHandler):
    key = None  # set by server()

    def do_POST(self):
        if self.path != "/predict" or self.headers.get("X-API-Key") != self.key:
            self.send_response(404 if self.path != "/predict" else 401)
            self.end_headers()
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        data = json.dumps(predict(float(body["oni_jas"]))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def server(port, key):
    """The service checks its own key, fixed when it starts."""
    return ThreadingHTTPServer(("127.0.0.1", port), type("KeyedHandler", (Handler,), {"key": key}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9900)
    server(ap.parse_args().port, os.environ["OUTLOOK_UPSTREAM_KEY"]).serve_forever()
