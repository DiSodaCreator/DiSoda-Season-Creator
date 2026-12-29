"""Descarga videos propios publicados en OK.ru (igual que el workflow de GitHub)."""
import os, urllib.parse
from disoda_base import FFMPEG

HOSTS = ("ok.ru", "odnoklassniki.ru", "okcdn.ru", "mycdn.me", "vkuser.net")

def clean(url):
    """Comprueba que sea de OK.ru y quita los parametros utm_."""
    u = urllib.parse.urlsplit(url.strip())
    host = u.hostname or ""
    if u.scheme not in ("http", "https") or not any(host == h or host.endswith("." + h) for h in HOSTS):
        return None
    query = "&".join(p for p in u.query.split("&") if p and not p.startswith("utm_"))
    return urllib.parse.urlunsplit(u._replace(query=query))

class Quiet:  # el .exe no tiene consola donde escribir
    def debug(self, m): pass
    info = warning = error = debug

def download(url, folder, check, progress):
    """Devuelve (ruta del video, titulo)."""
    import yt_dlp
    def hook(d):
        check()
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total: progress(min(d.get("downloaded_bytes", 0) / total, 1))
    opts = {"outtmpl": os.path.join(folder, "video.%(ext)s"), "merge_output_format": "mp4",
            "http_headers": {"Referer": "https://ok.ru/"}, "progress_hooks": [hook], "noplaylist": True,
            "logger": Quiet(), "quiet": True, "noprogress": True}
    if os.path.isfile(FFMPEG): opts["ffmpeg_location"] = FFMPEG
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
    files = [f for f in os.listdir(folder) if not f.endswith((".part", ".ytdl"))]
    if not files: raise OSError("no se descargó ningún video")
    return os.path.join(folder, max(files, key=lambda f: os.path.getsize(os.path.join(folder, f)))), info.get("title") or "Video de OK.ru"

def direct(url):
    """(direccion del archivo que Mux puede pedir, o None; titulo)."""
    import yt_dlp
    opts = {"logger": Quiet(), "quiet": True, "noplaylist": True, "http_headers": {"Referer": "https://ok.ru/"}}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=False)
    formats = info.get("formats") or [info]
    top = max((f.get("height") or 0 for f in formats), default=0)
    whole = [f for f in formats if f.get("protocol") in ("http", "https") and f.get("url")
             and f.get("vcodec") != "none" and f.get("acodec") != "none" and (f.get("height") or 0) >= top]
    best = max(whole, key=lambda f: f.get("tbr") or 0, default=None)  # nunca bajando la calidad
    return (best["url"] if best else None), info.get("title") or "Video de OK.ru"
