"""Motor: unir, separar y previsualizar con FFmpeg."""
import cloud, ligero, mux, okru, os, re, shutil, subprocess, tempfile, threading, time, zipfile
from disoda_base import FFMPEG, NOWIN, natural, list_videos, probe

GPUS = {"h264_nvenc": ["-rc", "vbr", "-b:v", "0", "-cq"], "h264_qsv": ["-global_quality"],
        "h264_amf": ["-rc", "cqp", "-qp_i"]}

def find_gpu():
    for enc in GPUS:
        r = subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "color=s=640x360:d=0.2",
                            "-c:v", enc, "-f", "null", "-"], capture_output=True, creationflags=NOWIN)
        if r.returncode == 0: return enc

def encoder(gpu, q):
    if not gpu: return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(q), "-pix_fmt", "yuv420p"]
    extra = ["-qp_p", str(q)] if gpu == "h264_amf" else []
    return ["-c:v", gpu, *GPUS[gpu], str(q), *extra, "-pix_fmt", "yuv420p"]

def stamp(s):
    return f"{int(s // 3600):02}:{int(s % 3600 // 60):02}:{s % 60:05.2f}"

def is_season(path):
    with zipfile.ZipFile(path) as z:
        return any(n.endswith("_capitulos.txt") for n in z.namelist())

def extract(z, name, folder, base="src"):
    dst = os.path.join(folder, base + os.path.splitext(name)[1].lower())
    with z.open(name) as a, open(dst, "wb") as b: shutil.copyfileobj(a, b)
    return dst

class Job:
    def __init__(self, kind, src, out, names=(), opt=None):
        self.kind, self.src, self.out, self.names, self.opt = kind, src, out, list(names), opt or {}
        self.pct, self.msg, self.state, self.t0 = 0, "En cola", "wait", None
        self.cancel = threading.Event()
        self.scale, self.playback, self.name, self.ready = 1, None, "", False

    def eta(self):
        if self.state != "run" or self.pct < 3: return ""
        left = (time.time() - self.t0) * (100 - self.pct) / self.pct
        return f"quedan {int(left // 60)} min {int(left % 60)} s"

    def ff(self, args, cwd=None, secs=0, start=0, span=0):
        if self.cancel.is_set(): raise InterruptedError
        with tempfile.TemporaryFile() as err:
            p = subprocess.Popen([FFMPEG, "-y", "-nostdin", "-loglevel", "error", "-progress", "pipe:1", *args],
                                 cwd=cwd, stdout=subprocess.PIPE, stderr=err, text=True, creationflags=NOWIN |
                                 (getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if self.opt.get("light") else 0))
            for line in p.stdout:
                v = line[12:].strip()
                if self.cancel.is_set(): p.kill()
                elif secs and line.startswith("out_time_us=") and v.isdigit():
                    self.pct = (start + span * min(int(v) / 1e6 / secs, 1)) * self.scale
            p.wait()
            if self.cancel.is_set(): raise InterruptedError
            if p.returncode:
                err.seek(0)
                raise RuntimeError(err.read().decode(errors="replace")[-300:])

    def part(self, src, dst, gpu, cwd, cut=(), secs=0, start=0, span=0):
        """Convierte un video (o un trozo) al formato comun."""
        dur, audio = probe(src)
        w, h = self.opt.get("size", "1920x1080").split("x")
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
              f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30")
        loud = "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000," if audio and self.opt.get("volume") else ""
        silent = [] if audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        enc = encoder(gpu, 28 if self.opt.get("small") else 20)
        if self.opt.get("codec") == "hevc": enc = [a.replace("libx264", "libx265").replace("h264_", "hevc_") for a in enc]
        if self.opt.get("light") and "libx265" in enc: enc += ["-x265-params", "pools=2"]
        slow = ["-readrate", "4", "-threads", "2"] if self.opt.get("light") else []
        self.ff([*cut, *slow, "-i", src, *silent, "-map", "0:v:0", "-map", "0:a:0" if audio else "1:a:0",
                 "-vf", vf, "-af", f"aresample=async=1,{loud}apad", "-shortest",
                 *enc,
                 *(["-threads", "2"] if self.opt.get("light") else []),
                 "-c:a", "aac", "-ar", "48000", "-ac", "2", dst], cwd, secs or dur, start, span)

    def concat(self, parts, out, cwd, extra=()):
        with open(os.path.join(cwd, "list.txt"), "w") as f:
            f.writelines(f"file '{p}'\n" for p in parts)
        self.ff(["-f", "concat", "-i", "list.txt", "-c", "copy", *extra, "-movflags", "+faststart", out], cwd)

    def copy_part(self, src, dst, cwd, start, span):
        secs, audio = probe(src)
        loud = "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000," if audio and self.opt.get("volume") else ""
        silent = [] if audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        self.ff(["-i", src, *silent, "-map", "0:v:0", "-map", "0:a:0" if audio else "1:a:0", "-c:v", "copy",
                 "-af", f"aresample=async=1,{loud}apad=whole_dur={secs:.3f}", "-c:a", "aac", "-ar", "48000",
                 "-ac", "2", "-t", f"{secs:.3f}", dst], cwd, secs, start, span)

    def merge(self, gpu):
        n, parts, rows, t = len(self.names), [], ["inicio | duracion | capitulo"], 0
        folder = os.path.dirname(os.path.abspath(self.out))
        with tempfile.TemporaryDirectory(dir=folder) as tmp, zipfile.ZipFile(self.src) as z:
            light = self.opt.get("light")
            if light:
                self.msg = "Mirando los videos..."
                common = ligero.mayoritario(z, self.names, tmp, extract, self.check)
                if common: self.opt["codec"], self.opt["size"] = common
            redone = 0
            for i, name in enumerate(self.names):
                self.msg = f"Capítulo {i + 1} de {n}: {name}"
                src, dst = extract(z, name, tmp), f"part{i:04}.{'ts' if light else 'mp4'}"
                if light and common and ligero.formato(src) == common:
                    self.msg += " (copiando)"
                    self.copy_part(src, dst, tmp, 95 * i / n, 95 / n)
                else:
                    redone += 1
                    self.msg += " (recodificando)"
                    self.part(src, dst, gpu, tmp, start=95 * i / n, span=95 / n)
                os.remove(src)
                d = probe(os.path.join(tmp, dst))[0]
                rows.append(f"{stamp(t)} | {stamp(d)} | {os.path.basename(name)}")
                t += d
                parts.append(dst)
            self.msg = "Uniendo y empaquetando..."
            if light: self.big = f" ({redone} de {n} recodificados)"
            self.concat(parts, "season.mp4", tmp, ["-tag:v", "hvc1"] if light and self.opt.get("codec") == "hevc" else [])
            for p in parts: os.remove(os.path.join(tmp, p))
            base = os.path.splitext(os.path.basename(self.out))[0]
            with zipfile.ZipFile(os.path.join(tmp, "out.zip"), "w") as o:
                o.write(os.path.join(tmp, "season.mp4"), base + ".mp4")
                o.writestr(base + "_capitulos.txt", "\r\n".join(rows) + "\r\n")
            os.replace(os.path.join(tmp, "out.zip"), self.out)
            if self.opt.get("mux"): self.send(os.path.join(tmp, "season.mp4"), 70)

    def by_link(self):
        """Intenta que Mux descargue de OK.ru directamente, sin usar este PC."""
        self.msg = "Buscando el video en OK.ru..."
        try: media, title = okru.direct(self.src)
        except Exception: return False  # se intentara descargando
        self.check()
        if not media: return False
        self.name = title
        self.out = "".join(c if c not in '<>:"/\\|?*' else "_" for c in title)
        self.pct, self.msg = 2, "Mux está descargando el video (sin usar tu PC)"
        try: result = mux.ingest(self.opt["keys"], media, title, self.check, self.opt.get("policy", "public"))
        except InterruptedError: raise
        except (OSError, KeyError, IndexError, ValueError) as e: raise ConnectionError(f"Falló Mux: {e}")
        if not result: return False
        self.playback, self.ready = result
        return True

    def from_okru(self):
        if self.by_link(): return
        self.check()
        with tempfile.TemporaryDirectory() as tmp:
            self.msg = "Mux no pudo por enlace: descargando en tu PC..."
            try:
                video, title = okru.download(self.src, tmp, self.check, lambda f: setattr(self, "pct", 50 * f))
            except Exception as e:
                self.check()  # si se cancelo, no es un error
                raise RuntimeError(f"no pude descargar de OK.ru. {str(e)[:100]}")
            self.check()
            self.name = title
            self.out = "".join(c if c not in '<>:"/\\|?*' else "_" for c in title)
            self.send(video, 50)

    def check(self):
        if self.cancel.is_set(): raise InterruptedError

    def send(self, video, base):
        try:
            self.playback, self.ready = mux.upload(self.opt["keys"], video, self.name, self.check,
                lambda f: setattr(self, "pct", base + (98 - base) * f), lambda m: setattr(self, "msg", m), self.opt.get("policy", "public"))
        except InterruptedError:
            raise
        except (OSError, KeyError, IndexError, ValueError, mux.http.client.HTTPException) as e:
            raise ConnectionError(f"Falló la subida: {str(e)[:100]}")

    def split(self):
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(self.src) as z:
            txt = next(n for n in z.namelist() if n.endswith("_capitulos.txt"))
            video = extract(z, txt[:-len("_capitulos.txt")] + ".mp4", tmp)
            rows = re.findall(r"^([\d:.]+) \| ([\d:.]+) \| (.+?)\s*$", z.read(txt).decode("utf-8"), re.M)
            secs = lambda s: sum(float(x) * 60 ** i for i, x in enumerate(reversed(s.split(":"))))
            os.makedirs(self.out, exist_ok=True)
            keys = ligero.keyframes(video) if self.opt.get("light") else []
            marks = [secs(r[0]) for r in rows]
            snap = [min(keys, key=lambda k: abs(k - m), default=None) for m in marks]
            for i, (start, dur, name) in enumerate(rows):
                self.msg = f"Separando {i + 1} de {len(rows)}: {name}"
                stem = re.sub(r'[<>:"/\\|?*]', "_", os.path.splitext(os.path.basename(name))[0])
                dst, k = os.path.join(self.out, stem + ".mp4"), 2
                while os.path.exists(dst):
                    dst, k = os.path.join(self.out, f"{stem} ({k}).mp4"), k + 1
                if snap[i] is not None and abs(snap[i] - marks[i]) < 2:
                    end = snap[i + 1] if i + 1 < len(rows) else marks[i] + secs(dur) + 1
                    self.ff(["-ss", f"{snap[i] + .02:.3f}", "-i", video, "-t", f"{end - snap[i] - .11:.3f}",
                             "-c", "copy", "-avoid_negative_ts", "make_zero", dst], None)
                    self.pct = 100 * (i + 1) / len(rows)
                    continue
                self.ff(["-ss", str(secs(start)), "-i", video, "-t", str(secs(dur)),
                         *encoder(None, 20), "-c:a", "aac", dst], None, secs(dur),
                        100 * i / len(rows), 100 / len(rows))

    def run(self, slots):
        while not slots.acquire(timeout=.2):
            if self.cancel.is_set():
                self.state, self.msg = "fail", "Cancelado"; return
        self.state, self.t0 = "run", time.time()
        try:
            self.scale = .7 if self.opt.get("mux") else 1
            if self.opt.get("cloud") and self.kind in ("merge", "split") and ligero.too_big(self.kind, self.src, self.names):
                self.opt.update(cloud=False, light=True)
                self.big = " (grande para GitHub: hecha en tu PC)"
            if self.opt.get("cloud") and self.kind in ("merge", "split"): self.scale = 1; cloud.run(self)
            elif self.kind == "split": self.scale = 1; self.split()
            elif self.kind == "okru": self.scale = 1; self.from_okru()
            elif self.kind == "movie": self.scale = 1; self.send(self.src, 0)
            elif self.kind == "upload":
                with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(self.src) as z:
                    video = next(n for n in z.namelist() if n.lower().endswith(".mp4"))
                    self.send(extract(z, video, tmp), 0)
            else:
                gpu = find_gpu() if self.opt.get("gpu") else None
                try: self.merge(gpu)
                except RuntimeError:
                    if not gpu: raise
                    self.merge(None)  # la grafica fallo: repetir con el procesador
            self.pct, self.state, self.msg = 100, "done", "Lista: " + os.path.basename(self.out) + getattr(self, "big", "")
        except InterruptedError:
            self.state, self.msg = "fail", "Cancelado"
        except Exception as e:
            self.state, self.msg = "fail", f"Falló: {str(e)[-150:]}"
        finally:
            slots.release()

    def preview(self, names, folder):
        """Un video suelto, o la union entre dos (4 s de cada uno)."""
        work = tempfile.mkdtemp(dir=folder)
        with zipfile.ZipFile(self.src) as z:
            files = [extract(z, n, work, f"v{i}") for i, n in enumerate(names)]
        if len(files) == 1: return files[0]
        cuts = [("-ss", str(max(probe(files[0])[0] - 4, 0))), ("-t", "4")]
        for i, (f, cut) in enumerate(zip(files, cuts)):
            self.part(f, f"p{i}.mp4", None, work, cut=cut)
        self.concat(["p0.mp4", "p1.mp4"], "union.mp4", work)
        return os.path.join(work, "union.mp4")
