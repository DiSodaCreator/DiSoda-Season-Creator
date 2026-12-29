"""Subida a Mux (direct upload) y datos guardados de la app."""
import base64, http.client, json, os, time, urllib.parse, urllib.request
try: import keyring
except ImportError: keyring = None

API = "https://api.mux.com/video/v1"
CONFIG = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DiSoda", "config.json")

def load():
    try:
        with open(CONFIG, encoding="utf-8") as f: return json.load(f)
    except (OSError, ValueError): return {}

def save(data):
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG + ".tmp", "w", encoding="utf-8") as f: json.dump(data, f, indent=1)
    os.replace(CONFIG + ".tmp", CONFIG)  # nunca queda a medias

def get_keys():
    """Las claves van en el Administrador de credenciales de Windows, no en un archivo."""
    try: return (keyring.get_password("DiSoda", "mux_id") or "", keyring.get_password("DiSoda", "mux_secret") or "")
    except Exception: return "", ""

def set_keys(token_id, secret):
    try:
        keyring.set_password("DiSoda", "mux_id", token_id); keyring.set_password("DiSoda", "mux_secret", secret)
        return True
    except Exception: return False

def call(keys, path, body=None, method=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None, method=method)
    req.add_header("Authorization", "Basic " + base64.b64encode(":".join(keys).encode()).decode())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw)["data"] if raw else {}
    except urllib.error.HTTPError as e:
        raise OSError("Mux rechazó las claves" if e.code == 401 else f"Mux {e.code}: {e.read().decode(errors='replace')[:120]}")

def put(url, path, check, progress):
    u, size, sent = urllib.parse.urlsplit(url), os.path.getsize(path), 0
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = cls(u.netloc, timeout=120)
    try:
        conn.putrequest("PUT", u.path + ("?" + u.query if u.query else ""))
        conn.putheader("Content-Length", str(size)); conn.putheader("Content-Type", "video/mp4")
        conn.endheaders()
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                check()
                conn.send(chunk); sent += len(chunk); progress(sent / size)
        r = conn.getresponse()
        if r.status not in (200, 201): raise OSError(f"La subida falló (HTTP {r.status})")
    finally: conn.close()

def upload(keys, path, title, check, progress, status, policy="public"):
    """Sube el video y devuelve (playback ID, si Mux ya lo tiene listo)."""
    status("Subiendo a Mux...")
    up = call(keys, "/uploads", {"cors_origin": "*", "new_asset_settings": {
        "playback_policies": [policy], "video_quality": "basic", "passthrough": title[:250]}})
    put(up["url"], path, check, progress)
    status("Mux está procesando el video...")
    asset = None
    for _ in range(1440):  # hasta 2 horas
        check()
        if not asset:
            info = call(keys, "/uploads/" + up["id"])
            if info["status"] in ("errored", "cancelled", "timed_out"): raise OSError("Mux no aceptó la subida")
            asset = info.get("asset_id")
        if asset:
            data = call(keys, "/assets/" + asset)
            if data["status"] == "errored": raise OSError("Mux no pudo procesar el video")
            if data["status"] == "ready": break
        time.sleep(5)
    if not asset: raise OSError("Mux tardó demasiado; revisa tu panel de Mux")
    return data["playback_ids"][0]["id"], data["status"] == "ready"

def ingest(keys, url, title, check, policy):
    """Mux descarga el video él mismo. Devuelve (playback ID, listo), o None si no pudo."""
    try:
        asset = call(keys, "/assets", {"inputs": [{"url": url}], "playback_policies": [policy],
                                       "video_quality": "basic", "passthrough": title[:250]})
    except OSError as e:
        if str(e).startswith(("Mux 400", "Mux 422")): return None
        raise
    try:
        for _ in range(1440):  # hasta 2 horas
            data = call(keys, "/assets/" + asset["id"])
            if data["status"] == "errored":
                call(keys, "/assets/" + asset["id"], method="DELETE")
                return None
            if data["status"] == "ready": break
            for _ in range(25):
                check(); time.sleep(.2)
    except InterruptedError:
        call(keys, "/assets/" + asset["id"], method="DELETE")
        raise
    return data["playback_ids"][0]["id"], data["status"] == "ready"
