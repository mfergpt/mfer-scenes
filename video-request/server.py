#!/usr/bin/env python3
"""mfer Scene Video Request Server
Web UI: submit a prompt → queued → generates a 3D mfer scene video → shows it on the page.
Single-worker queue ensures only one video renders at a time.
"""
import http.server, json, os, subprocess, threading, time, urllib.parse, uuid, socketserver, queue
from pathlib import Path

PORT = 8092
SCENES_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = SCENES_DIR / "output"
REQUESTS_FILE = Path(__file__).parent / "requests.json"

# Thread-safe job queue — single worker processes one at a time
job_queue = queue.Queue()
queue_lock = threading.Lock()

def load_requests():
    if REQUESTS_FILE.exists():
        return json.loads(REQUESTS_FILE.read_text())
    return []

def save_requests(reqs):
    REQUESTS_FILE.write_text(json.dumps(reqs, indent=2))

def update_request(req_id, updates):
    """Thread-safe update of a single request."""
    with queue_lock:
        reqs = load_requests()
        for r in reqs:
            if r["id"] == req_id:
                r.update(updates)
                break
        save_requests(reqs)

def get_queue_position(req_id):
    """Return 0-based position in the queue, or -1 if not found."""
    with queue_lock:
        reqs = load_requests()
        queued = [r for r in reqs if r["status"] == "queued"]
        for i, r in enumerate(queued):
            if r["id"] == req_id:
                return i
    return -1

def run_generation(req_id, prompt, world, style, characters="", model="gemma3:12b"):
    """Run make-scene.sh, update request status."""
    update_request(req_id, {
        "status": "generating",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")
    })

    slug = req_id[:12]
    video_path = OUTPUT_DIR / f"req-{slug}.mp4"

    try:
        cmd = ["bash", str(SCENES_DIR / "scripts" / "make-scene.sh"), prompt,
             f"--world={world}", f"--style={style}", f"--model={model}"]
        if characters:
            cmd.append(f"--characters={characters}")
        result = subprocess.run(cmd,
            capture_output=True, text=True, timeout=600, cwd=str(SCENES_DIR)
        )

        # Find the generated video (make-scene.sh names it based on prompt slug)
        prompt_slug = prompt.lower()
        for c in " !@#$%^&*()[]{}|;:',.<>?/~`":
            prompt_slug = prompt_slug.replace(c, "-")
        prompt_slug = "-".join(filter(None, prompt_slug.split("-")))[:40].rstrip("-")
        generated = OUTPUT_DIR / f"{prompt_slug}.mp4"

        if generated.exists():
            generated.rename(video_path)
        else:
            # Try to find most recent mp4
            mp4s = sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
            if mp4s and (time.time() - mp4s[-1].stat().st_mtime) < 120:
                mp4s[-1].rename(video_path)

        if video_path.exists():
            update_request(req_id, {
                "status": "done",
                "video": f"/output/req-{slug}.mp4",
                "size": f"{video_path.stat().st_size / 1024 / 1024:.1f}MB",
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")
            })
        else:
            update_request(req_id, {
                "status": "failed",
                "error": result.stderr[-500:] if result.stderr else "video not found",
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")
            })

    except subprocess.TimeoutExpired:
        update_request(req_id, {
            "status": "failed",
            "error": "timed out (10min limit)",
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")
        })
    except Exception as e:
        update_request(req_id, {
            "status": "failed",
            "error": str(e)[:200],
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")
        })


def queue_worker():
    """Single worker thread — processes jobs one at a time."""
    while True:
        job = job_queue.get()
        try:
            run_generation(job["id"], job["prompt"], job["world"], job["style"], job.get("characters", ""), job.get("model", "gemma3:12b"))
        except Exception as e:
            print(f"Worker error: {e}")
        finally:
            job_queue.task_done()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SCENES_DIR), **kwargs)

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_GET(self):
        # Handle Range requests for video streaming
        if self.path.startswith('/output/') and self.path.endswith('.mp4'):
            return self._serve_video_with_range()
        return self._do_GET_inner()

    def _serve_video_with_range(self):
        """Serve video files with proper Range request support for browser playback."""
        parsed = urllib.parse.urlparse(self.path)
        rel_path = parsed.path.lstrip('/')
        file_path = SCENES_DIR / rel_path
        if not file_path.exists():
            self.send_error(404, "File not found")
            return

        file_size = file_path.stat().st_size
        range_header = self.headers.get('Range')

        try:
            if range_header:
                import re
                m = re.match(r'bytes=(\d+)-(\d*)', range_header)
                if m:
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else file_size - 1
                    end = min(end, file_size - 1)
                    length = end - start + 1

                    self.send_response(206)
                    self.send_header('Content-Type', 'video/mp4')
                    self.send_header('Content-Range', f'bytes {start}-{end}/{file_size}')
                    self.send_header('Content-Length', str(length))
                    self.send_header('Accept-Ranges', 'bytes')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.send_header('Cache-Control', 'no-cache')
                    self.end_headers()

                    with open(file_path, 'rb') as f:
                        f.seek(start)
                        remaining = length
                        while remaining > 0:
                            chunk = f.read(min(65536, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                    return

            # No range — serve full file with Accept-Ranges header
            self.send_response(200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(file_size))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()

            with open(file_path, 'rb') as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # browser cancelled request, ignore

    def _do_GET_inner(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/app":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            html_path = Path(__file__).parent / "index.html"
            self.wfile.write(html_path.read_bytes())
            return
        elif parsed.path == "/api/requests":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            reqs = load_requests()
            # Add queue position for queued items
            queued_ids = [r["id"] for r in reqs if r["status"] == "queued"]
            for r in reqs:
                if r["status"] == "queued":
                    r["queue_position"] = queued_ids.index(r["id"]) + 1
                    r["queue_total"] = len(queued_ids)
            self.wfile.write(json.dumps(reqs).encode())
            return
        elif parsed.path == "/api/worlds":
            worlds = sorted([p.stem for p in (SCENES_DIR / "worlds").glob("*.json")])
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(worlds).encode())
            return
        elif parsed.path == "/api/models":
            models_dir = SCENES_DIR / "models"
            mfer_ids = []
            has_mfergpt = False
            for f in sorted(models_dir.glob("*.glb")):
                name = f.stem
                if name == "mfergpt":
                    has_mfergpt = True
                elif name.startswith("worker-"):
                    mfer_ids.append(int(name.replace("worker-", "")))
            mfer_ids.sort()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "mfer_ids": mfer_ids,
                "has_mfergpt": has_mfergpt,
                "total": len(mfer_ids) + (1 if has_mfergpt else 0)
            }).encode())
            return
        elif parsed.path == "/api/queue":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            reqs = load_requests()
            generating = [r for r in reqs if r["status"] == "generating"]
            queued = [r for r in reqs if r["status"] == "queued"]
            self.wfile.write(json.dumps({
                "generating": generating[0] if generating else None,
                "queued": len(queued),
                "queue": queued
            }).encode())
            return
        super().do_GET()

    def do_POST(self):
        if self.path == "/api/request":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
            prompt = body.get("prompt", "").strip()
            world = body.get("world", "void")
            style = body.get("style", "short")
            characters = body.get("characters", "").strip()
            model = body.get("model", "gemma3:12b").strip()

            if not prompt:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "prompt required"}).encode())
                return

            req_id = str(uuid.uuid4())[:8]
            req = {
                "id": req_id,
                "prompt": prompt,
                "world": world,
                "style": style,
                "model": model,
                "characters": characters,
                "status": "queued",
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "video": None,
            }

            with queue_lock:
                reqs = load_requests()
                reqs.insert(0, req)
                save_requests(reqs)

            # Add to queue — worker will pick it up when ready
            job_queue.put({"id": req_id, "prompt": prompt, "world": world, "style": style, "model": model, "characters": characters})

            # Return queue position
            queue_size = job_queue.qsize()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            req["queue_position"] = queue_size
            self.wfile.write(json.dumps(req).encode())
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        pass  # quiet


class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    # Start single queue worker
    worker = threading.Thread(target=queue_worker, daemon=True)
    worker.start()
    print(f"🎬 mfer Scene Request Server at http://localhost:{PORT}")
    print(f"   LAN: http://192.168.50.206:{PORT}")
    print(f"   Queue worker started (1 job at a time)")
    with ThreadedServer(("", PORT), Handler) as httpd:
        httpd.serve_forever()
