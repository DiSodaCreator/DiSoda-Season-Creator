"""Utilidades comunes."""
import os, re, subprocess, zipfile
APP = "DiSoda Season Creator"
EXTS = (".avi", ".mp4", ".mov")
BG, PANEL, INK, SODA, FIZZ = "#2b0a12", "#4a1420", "#fff8ec", "#d7263d", "#ffc857"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
try:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except ImportError:
    FFMPEG = "ffmpeg"

def natural(name):  # ep2 va antes que ep10
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]

def list_videos(path):
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(EXTS)
                 and "__MACOSX" not in n and not os.path.basename(n).startswith("._")]
    return sorted(names, key=natural)

def probe(path):
    info = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True,
                          text=True, errors="replace", creationflags=NOWIN).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    secs = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0
    return secs, "Audio:" in info

