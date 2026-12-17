"""
Free Video / Audio Downloader - Backend API
============================================
Blogspot front-end is API ko call karta hai:
  POST /download  {"url": "...", "platform": "tiktok",
                   "format": "video"|"audio", "quality": "best"|"720"|"480"|"360",
                   "rights_confirmed": true}
  Jawab: {"title": "...", "downloads": [{"label": "Download MP4", "url": "..."}]}

Chalana:
  pip install -r requirements.txt
  SECRET_KEY=koi-lambi-secret-key ALLOWED_ORIGINS=https://aapki-site.blogspot.com python app.py

Note: Sirf wahi content process karein jo user ka apna ho ya jis ke
download ki ijazat ho. Private / login wali / DRM protected videos
is tool se download nahi hongi, aur aisa karne ki koshish bhi na karein.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import tempfile
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    import yt_dlp
except ImportError:  # server phir bhi start hoga, /health par wajah nazar ayegi
    yt_dlp = None

PORT = int(os.environ.get("PORT", "8000"))
SECRET_KEY = os.environ.get("SECRET_KEY", "")
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",")]
MAX_DURATION_SECONDS = int(os.environ.get("MAX_DURATION_SECONDS", "1800"))  # 30 minute
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "200"))
TOKEN_TTL_SECONDS = 600  # download link 10 minute valid
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "10"))

ALLOWED_DOMAINS = {
    "tiktok": {"tiktok.com", "vm.tiktok.com", "vt.tiktok.com"},
    "facebook": {"facebook.com", "m.facebook.com", "fb.watch"},
    "instagram": {"instagram.com"},
    "youtube": {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"},
    "snapchat": {"snapchat.com"},
    "likee": {"likee.video", "l.likee.video", "likee.com"},
    "x": {"x.com", "twitter.com", "mobile.twitter.com"},
}

_hits = defaultdict(deque)


def host_allowed(platform, url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    domains = ALLOWED_DOMAINS.get(platform, set())
    return any(host == d or host.endswith("." + d) for d in domains)


def rate_limited(ip):
    now = time.time()
    q = _hits[ip]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= RATE_LIMIT_PER_MINUTE:
        return True
    q.append(now)
    return False


def make_token(payload):
    payload = dict(payload, exp=int(time.time()) + TOKEN_TTL_SECONDS)
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + sig


def read_token(token):
    try:
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None


def ydl_opts(fmt, quality, outtmpl=None):
    if fmt == "audio":
        opts = {
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        }
    else:
        height = "" if quality == "best" else "[height<=%s]" % quality
        opts = {
            "format": "bestvideo%s+bestaudio/best%s/best" % (height, height),
            "merge_output_format": "mp4",
        }
    opts.update({
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 2,
    })
    if outtmpl:
        opts["outtmpl"] = outtmpl
    return opts


def safe_filename(title, ext):
    name = re.sub(r"[^\w\- ]+", "", title or "download").strip()[:80] or "download"
    return name + "." + ext


class Handler(BaseHTTPRequestHandler):
    server_version = "DownloaderAPI/1.0"

    def log_message(self, fmt, *args):  # console saaf rakhein
        pass

    # ---------- helpers ----------
    def cors_origin(self):
        origin = self.headers.get("Origin", "")
        if "*" in ALLOWED_ORIGINS:
            return "*"
        return origin if origin in ALLOWED_ORIGINS else ""

    def send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        origin = self.cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def public_base(self):
        host = self.headers.get("Host", "localhost:%d" % PORT)
        proto = self.headers.get("X-Forwarded-Proto", "http")
        return "%s://%s" % (proto, host)

    # ---------- routes ----------
    def do_OPTIONS(self):
        self.send_response(204)
        origin = self.cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/health"):
            self.send_json(200, {
                "ok": yt_dlp is not None and bool(SECRET_KEY),
                "yt_dlp_installed": yt_dlp is not None,
                "secret_key_set": bool(SECRET_KEY),
                "message": "Downloader API chal rahi hai",
            })
            return
        if parsed.path.startswith("/file/"):
            self.serve_file(parsed.path[len("/file/"):])
            return
        self.send_json(404, {"error": "Page nahi mila"})

    def do_POST(self):
        if urlparse(self.path).path != "/download":
            self.send_json(404, {"error": "Page nahi mila"})
            return
        if yt_dlp is None:
            self.send_json(500, {"error": "Server par yt-dlp install nahi hai"})
            return
        if not SECRET_KEY:
            self.send_json(500, {"error": "Server par SECRET_KEY set nahi hai"})
            return
        if rate_limited(self.client_address[0]):
            self.send_json(429, {"error": "Bohat zyada requests. Ek minute baad try karein."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self.send_json(400, {"error": "Ghalat request bheji gayi"})
            return

        url = str(data.get("url", "")).strip()
        platform = str(data.get("platform", "")).strip().lower()
        fmt = str(data.get("format", "video")).strip().lower()
        quality = str(data.get("quality", "best")).strip()

        if platform not in ALLOWED_DOMAINS or not host_allowed(platform, url):
            self.send_json(400, {"error": "Ye link is platform ka sahi public link nahi lagta"})
            return
        if fmt not in ("video", "audio") or quality not in ("best", "720", "480", "360"):
            self.send_json(400, {"error": "Format ya quality ghalat hai"})
            return
        if data.get("rights_confirmed") is not True:
            self.send_json(400, {"error": "Pehle confirm karein ke is content ko download karne ki aap ke paas ijazat hai"})
            return

        try:
            with yt_dlp.YoutubeDL(ydl_opts(fmt, quality)) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception:
            self.send_json(422, {"error": "Is link se video nahi mil saki. Link public hai ya nahi, check karein."})
            return

        duration = info.get("duration") or 0
        if duration and duration > MAX_DURATION_SECONDS:
            self.send_json(422, {"error": "Video bohat lambi hai (max %d minute)" % (MAX_DURATION_SECONDS // 60)})
            return

        token = make_token({"url": url, "platform": platform, "format": fmt,
                            "quality": quality, "title": info.get("title") or "download"})
        label = "Download MP3" if fmt == "audio" else "Download MP4"
        self.send_json(200, {
            "title": info.get("title") or "Aap ki file ready hai",
            "downloads": [{"label": label, "url": self.public_base() + "/file/" + token}],
        })

    def serve_file(self, token):
        payload = read_token(token)
        if not payload or yt_dlp is None:
            self.send_json(410, {"error": "Download link expire ho gaya hai. Dobara try karein."})
            return
        fmt, quality = payload["format"], payload["quality"]
        ext = "mp3" if fmt == "audio" else "mp4"
        with tempfile.TemporaryDirectory() as tmp:
            outtmpl = str(Path(tmp) / "file.%(ext)s")
            try:
                with yt_dlp.YoutubeDL(ydl_opts(fmt, quality, outtmpl)) as ydl:
                    ydl.download([payload["url"]])
            except Exception:
                self.send_json(422, {"error": "File download nahi ho saki. Dobara try karein."})
                return
            files = [p for p in Path(tmp).iterdir() if p.is_file()]
            if not files:
                self.send_json(422, {"error": "File nahi bani. Dobara try karein."})
                return
            path = max(files, key=lambda p: p.stat().st_size)
            size = path.stat().st_size
            if size > MAX_FILE_MB * 1024 * 1024:
                self.send_json(413, {"error": "File bohat bari hai (max %d MB). Kam quality select karein." % MAX_FILE_MB})
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg" if ext == "mp3" else "video/mp4")
            self.send_header("Content-Disposition",
                             'attachment; filename="%s"' % safe_filename(payload.get("title"), ext))
            origin = self.cors_origin()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(1024 * 256)
                    if not chunk:
                        break
                    self.wfile.write(chunk)


if __name__ == "__main__":
    print("Downloader API http://0.0.0.0:%d par chal rahi hai" % PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
