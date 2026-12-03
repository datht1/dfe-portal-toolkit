"""Local preview of a built showcase folder (loopback only). pythonw-safe: logs go to preview.log.
Usage: pythonw serve_preview.py <port> <site folder>"""
import sys, functools, http.server, os
log = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview.log"), "a", encoding="utf-8", buffering=1)
sys.stdout = sys.stderr = log
port, site = int(sys.argv[1]), sys.argv[2]
H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=site)
H.func.extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".wasm": "application/wasm", ".avz": "application/octet-stream"}
http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
