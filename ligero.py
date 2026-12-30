"""Modo ligero: copia el video tal cual y solo prepara el audio. Casi no usa el procesador."""
import os, re, subprocess, zipfile
from collections import Counter
from disoda_base import FFMPEG, NOWIN

LIMIT = int(1.5 * 1024 ** 3)  # a partir de aqui no se manda a GitHub

def formato(path):
    """(codec, ancho x alto) si se puede copiar tal cual; None si no."""
    info = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True,
                          errors="replace", creationflags=NOWIN).stderr
    m = re.search(r"Video: (h264|hevc)[^\n]*?, yuvj?420p(?:\([^)]*\))?, (\d+)x(\d+)", info)
    if m and "displaymatrix" not in info and "rotate " not in info: return m[1], f"{m[2]}x{m[3]}"

def mayoritario(z, names, folder, extract, check):
    """El formato que mas se repite en la temporada."""
    found = Counter()
    for n in names:
        check()
        path = extract(z, n, folder, "scan")
        found[formato(path)] += 1
        os.remove(path)
    del found[None]
    return found.most_common(1)[0][0] if found else None

def too_big(kind, src, names):
    if kind == "split": return os.path.getsize(src) >= LIMIT
    with zipfile.ZipFile(src) as z: return sum(z.getinfo(n).file_size for n in names) >= LIMIT

def keyframes(path):
    info = subprocess.run([FFMPEG, "-hide_banner", "-skip_frame", "nokey", "-i", path, "-an", "-vf", "showinfo",
                           "-vsync", "0", "-f", "null", "-"], capture_output=True, text=True,
                          errors="replace", creationflags=NOWIN).stderr
    return [float(t) for t in re.findall(r"pts_time:([\d.]+)", info)]
