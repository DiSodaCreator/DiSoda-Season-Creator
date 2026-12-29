"""Se ejecuta dentro de GitHub Actions."""
import json, os, shutil, sys, tempfile, threading
import cloud, core

token, opt = os.environ["GH_TOKEN"], json.loads(os.environ["OPTIONS"])
url = f"/repos/{os.environ['GITHUB_REPOSITORY']}/releases/{os.environ['RELEASE_ID']}"
kind = os.environ["KIND"]

def report(pct, text): cloud.gh(token, "PATCH", url, {"body": f"{pct:.0f}|{text}"})

with tempfile.TemporaryDirectory() as tmp:
    release = cloud.gh(token, "GET", url)
    src = os.path.join(tmp, "input.zip")
    asset = next(a for a in release["assets"] if a["name"] == "input.zip")
    cloud.gh(token, "GET", asset["url"], accept="application/octet-stream", dest=src)
    out = os.path.join(tmp, "chapters" if kind == "split" else os.path.basename(opt["base"]) + ".zip")
    job = core.Job(kind, src, out, opt["names"], opt)
    worker = threading.Thread(target=job.run, args=(threading.Semaphore(1),))
    worker.start()
    while worker.is_alive():
        report(job.pct, job.msg); worker.join(3)
    if job.state != "done":
        report(job.pct, job.msg); sys.exit(job.msg)
    if kind == "split": out = shutil.make_archive(os.path.join(tmp, "result"), "zip", out)
    cloud.upload(token, release, out, "output.zip")
    report(100, "Terminado")
