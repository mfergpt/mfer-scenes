#!/usr/bin/env python3
"""Simple HTTP server for mfer-scenes with CORS support."""
import http.server, socketserver, os

PORT = 8091
os.chdir(os.path.dirname(os.path.abspath(__file__)))

class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"mfer-scenes serving at http://localhost:{PORT}")
    print(f"  ?world=worlds/void.json")
    print(f"  ?world=worlds/stage.json")
    print(f"  ?world=worlds/office.json")
    print(f"  ?world=worlds/moon.json")
    print(f"  ?world=worlds/sunset-beach.json")
    print(f"  ?world=worlds/night-street.json")
    print(f"  ?world=worlds/trading-floor.json")
    httpd.serve_forever()
