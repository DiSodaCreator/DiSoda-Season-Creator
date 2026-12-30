"""Unir y separar con GitHub Actions. Un borrador de Release sirve de almacen temporal."""
import json, os, re, shutil, tempfile, time, urllib.error, urllib.request, uuid, zipfile
try: import keyring
except ImportError: keyring = None

API = os.environ.get("DISODA_GH_API", "https://api.github.com")

def get_token():
    try: return keyring.get_password("DiSoda", "github") or ""
    except Exception: return ""

def set_token(token):
    try: keyring.set_password("DiSoda", "github", token); return True
    except Exception: return False

def gh(token, method, url, data=None, ctype="application/json", accept="application/vnd.github+json", dest=None, length=None):
    if not url.startswith("http"): url = API + url
    if isinstance(data, dict): data = json.dumps(data).encode()
    req = urllib.request.Request(url, data=data, method=method)
    if token: req.add_unredirected_header("Authorization", "Bearer " + token)  # no viaja a las redirecciones
    req.add_header("Accept", accept); req.add_header("Content-Type", ctype)
    if length: req.add_header("Content-Length", str(length))
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            if dest:
                with open(dest, "wb") as f: shutil.copyfileobj(r, f)
                return
            body = r.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        hint = {401: "el token no es válido", 403: "al token le faltan permisos",
                404: "no encuentro el repositorio o el workflow"}.get(e.code, f"error {e.code}")
        raise OSError("GitHub: " + hint)

def upload(token, release, path, name):
    size = os.path.getsize(path)
    if size >= 2 * 1024 ** 3: raise OSError("GitHub no admite archivos de 2 GB o más")
    with open(path, "rb") as f:
        gh(token, "POST", release["upload_url"].split("{")[0] + "?name=" + name, f, "application/zip", length=size)

def run(job):
    token, base = job.opt["token"], "/repos/" + job.opt["repo"]
    release, run_id, state = None, None, {}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            job.msg = "Preparando..."
            src = job.src
            if job.kind == "merge":  # solo los videos elegidos
                src = os.path.join(tmp, "input.zip")
                with zipfile.ZipFile(job.src) as a, zipfile.ZipFile(src, "w") as b:
                    for n in job.names:
                        with a.open(n) as x, b.open(n, "w", force_zip64=True) as y: shutil.copyfileobj(x, y)
            branch = gh(token, "GET", base)["default_branch"]
            tag = "disoda-" + uuid.uuid4().hex[:10]
            release = gh(token, "POST", base + "/releases", {"tag_name": tag, "name": tag, "draft": True, "body": "0|En cola"})
            job.msg, job.pct = "Subiendo a GitHub...", 5
            upload(token, release, src, "input.zip")
            job.check()
            options = {"names": job.names, "base": os.path.splitext(os.path.basename(job.out))[0],
                       **{k: job.opt.get(k) for k in ("size", "volume", "small", "light")}}
            gh(token, "POST", base + "/actions/workflows/disoda.yml/dispatches", {"ref": branch, "inputs": {
                "release": str(release["id"]), "tag": tag, "kind": job.kind, "options": json.dumps(options)}})
            job.msg, job.pct, start, msg = "Esperando a GitHub Actions...", 20, time.time(), ""
            while state.get("status") != "completed":
                for _ in range(20):
                    job.check(); time.sleep(.2)
                if not run_id:
                    runs = gh(token, "GET", base + "/actions/workflows/disoda.yml/runs?event=workflow_dispatch&per_page=30")
                    run_id = next((r["id"] for r in runs["workflow_runs"] if r["display_title"] == "DiSoda " + tag), None)
                    if not run_id and time.time() - start > 180: raise OSError("GitHub Actions no arrancó")
                    continue
                state = gh(token, "GET", f"{base}/actions/runs/{run_id}")
                info = gh(token, "GET", f"{base}/releases/{release['id']}")
                pct, _, msg = (info.get("body") or "0|").partition("|")
                job.msg, job.pct = "GitHub: " + msg, 20 + .65 * float(pct or 0)
            if state.get("conclusion") != "success": raise OSError("GitHub Actions falló. " + msg)
            asset = next(a for a in info["assets"] if a["name"] == "output.zip")
            job.msg = "Descargando resultado..."
            result = os.path.join(tmp, "output.zip")
            gh(token, "GET", asset["url"], accept="application/octet-stream", dest=result)
            job.check()
            if job.kind == "split": unpack(result, job.out)
            else:
                shutil.move(result, job.out)
                if job.opt.get("mux"):
                    with zipfile.ZipFile(job.out) as z:
                        video = z.extract(next(n for n in z.namelist() if n.endswith(".mp4")), tmp)
                    job.send(video, 90)
        finally:
            try:
                if run_id and job.cancel.is_set(): gh(token, "POST", f"{base}/actions/runs/{run_id}/cancel")
                if release: gh(token, "DELETE", f"{base}/releases/{release['id']}")  # no deja copias
            except OSError: pass

def unpack(path, folder):
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            stem, ext = os.path.splitext(os.path.basename(name))
            stem = re.sub(r'[<>:"/\\|?*]', "_", stem)
            dst, k = os.path.join(folder, stem + ext), 2
            while os.path.exists(dst): dst, k = os.path.join(folder, f"{stem} ({k}){ext}"), k + 1
            with z.open(name) as a, open(dst, "wb") as b: shutil.copyfileobj(a, b)
