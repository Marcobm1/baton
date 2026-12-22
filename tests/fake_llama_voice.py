"""A stand-in for llama.cpp's server with a speech model: `fake_llama_voice.py PORT WAY`. It answers /health and
/v1/audio/transcriptions, and says in its answer what it was given. WAY "no-card" ends when it is asked for the graphics card."""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

port, way, args = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
if way == "never" or way == "no-card" and args[args.index("-ngl") + 1] != "0":
    sys.exit(3)
heard = []


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.answer(200, {"status": "ok"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            return self.answer(401, {"error": "key"})
        given = {name.decode(): value.decode() for name, value in re.findall(rb'name="(\w+)"\r\n\r\n(.*?)\r\n', body)}
        sound = body[body.index(b"RIFF"):]
        heard.append(1)
        if given.get("prompt") == "fail" and len(heard) == 1:
            return self.answer(500, {"error": "no"})
        self.answer(200, {"text": f"  Hola,  he oído {'algo' if len(sound) > 6400 else 'poco'}. {given.get('language', '')} {given.get('prompt', '')}"})

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
