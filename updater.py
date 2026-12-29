"""Actualizacion automatica desde las Releases de GitHub."""
import hashlib, os, subprocess
import cloud
from version import BUILD

REPO = "DiSodaCreator/DiSoda-Season-Creator"
ASSET = "DiSoda-Season-Creator.exe"

def download(exe, token=""):
    """Si hay una version mas nueva la descarga junto al programa y devuelve su ruta."""
    for t in ([token, ""] if token else [""]):
        try:
            release = cloud.gh(t, "GET", f"/repos/{REPO}/releases/latest"); break
        except OSError:
            if not t: raise
    if int(release["tag_name"].lstrip("v")) <= BUILD: return None
    asset = next(a for a in release["assets"] if a["name"] == ASSET)
    new = exe + ".new"
    cloud.gh(t, "GET", asset["url"], accept="application/octet-stream", dest=new)
    with open(new, "rb") as f: digest = "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()
    if os.path.getsize(new) != asset["size"] or (asset.get("digest") or digest) != digest:
        os.remove(new); raise OSError("la descarga llegó incompleta o dañada")
    return new

def apply(exe, new, restart):
    """Windows deja renombrar un .exe abierto, pero no sobrescribirlo."""
    cleanup(exe)
    os.rename(exe, exe + ".old")
    try: os.rename(new, exe)
    except OSError:
        os.rename(exe + ".old", exe); raise
    if restart: subprocess.Popen([exe], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})

def cleanup(exe):
    try: os.remove(exe + ".old")
    except OSError: pass
