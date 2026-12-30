"""DiSoda Season Creator v3"""
import json, os, shutil, subprocess, sys, tempfile, threading, zipfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import cloud, core, fiesta, mux, okru, time, updater
from disoda_base import APP, list_videos
try: from tkinterdnd2 import TkinterDnD, DND_FILES
except ImportError: TkinterDnD = None
try: from send2trash import send2trash
except ImportError: send2trash = None
T = fiesta.T
RED, FONT = fiesta.RED, ("Segoe UI", 10)

class App:
    def __init__(self, root):
        self.root, self.zip, self.jobs, self.rows = root, None, [], {}
        self.slots = threading.Semaphore(2)  # dos temporadas a la vez
        self.tmp = tempfile.mkdtemp(prefix="disoda_")
        self.batch, self.drag, self.note = [], None, ""
        self.cfg = mux.load()
        self.token = cloud.get_token()
        self.update = None
        T.update(fiesta.THEMES.get(self.cfg.get("theme"), fiesta.THEMES["oscuro"]))
        root.title(APP); root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        side = tk.Frame(root, padx=14, pady=24); side.side = True
        side.pack(side="left", fill="y")
        main = tk.Frame(root, padx=36, pady=16); main.pack(side="left", fill="both")
        self.head = fiesta.Header(main); self.head.pack()
        holder = tk.Frame(main); holder.pack(fill="both", pady=(8, 0))
        holder.columnconfigure(0, weight=1)
        self.pages, self.nav = {}, {}
        for name in ("Crear temporada", "Separar temporada", "Películas", "Tareas", "Mi contenido", "Ajustes"):
            self.pages[name] = tk.Frame(holder); self.pages[name].grid(row=0, column=0, sticky="nsew")
            b = self.button(side, name, lambda n=name: self.show(n)); b.nav = True
            b.config(anchor="w", width=18, pady=12, font=("Segoe UI", 11, "bold")); b.pack(pady=4)
            self.nav[name] = b
        new, sep, films, tasks, series, conf = self.pages.values()
        view = tk.Canvas(tasks, height=360, width=680, highlightthickness=0); view.scroll = True
        self.tasks = tk.Frame(view)
        view.create_window(0, 0, window=self.tasks, anchor="nw")
        self.tasks.bind("<Configure>", lambda e: view.config(scrollregion=view.bbox("all")))
        def wheel(e):
            if self.current == "Tareas" and self.tasks.winfo_height() > view.winfo_height():
                view.yview_scroll(-1 if e.delta > 0 else 1, "units")
        root.bind_all("<MouseWheel>", wheel)

        self.title(new, "Crear temporada", "Abre un ZIP y arrastra los episodios para ordenarlos.")
        self.row(new, [("Abrir ZIP", self.pick), ("Abrir proyecto", self.load_project),
                       ("Guardar proyecto", self.save_project)])
        tk.Label(new, text="Nombre de la serie", font=FONT).pack(anchor="w", pady=(12, 2))
        self.serie = tk.Entry(new, font=("Segoe UI", 12), relief="flat"); self.serie.pack(fill="x", ipady=4)
        self.list = self.listbox(new, 6)
        self.list.bind("<Button-1>", lambda e: setattr(self, "drag", self.list.nearest(e.y)))
        self.list.bind("<B1-Motion>", self.reorder)
        self.row(new, [("Ver video", lambda: self.preview(1)), ("Ver unión con el siguiente", lambda: self.preview(2)),
                       ("Quitar", self.remove)])
        self.big(new, "Crear temporada", self.create)

        self.title(sep, "Separar temporada", "Elige un ZIP creado con DiSoda para recuperar sus capítulos.")
        self.row(sep, [("Elegir ZIP de temporada", self.pick_split)])
        self.chapters, self.season = self.listbox(sep), None
        self.big(sep, "Separar capítulos", self.do_split)

        self.title(films, "Películas", "Pasa a Mux tus videos de OK.ru o sube archivos de tu PC.")
        tk.Label(films, text="Política de reproducción", font=FONT).pack(anchor="w")
        self.policy = ttk.Combobox(films, values=["public", "signed"], state="readonly", width=14)
        self.policy.current(0); self.policy.pack(anchor="w", pady=(4, 12))
        tk.Label(films, text="Enlaces de OK.ru, uno por línea", font=FONT).pack(anchor="w")
        self.links = tk.Text(films, height=2, width=10, relief="flat", font=FONT)
        self.links.pack(fill="x", pady=(4, 8))
        self.row(films, [("Pasar de OK.ru a Mux", self.from_okru)])
        tk.Label(films, text="Desde tu PC", font=FONT).pack(anchor="w", pady=(16, 4))
        self.row(films, [("Elegir películas", self.pick_movies), ("Quitar", self.remove_movie)])
        self.movies, self.files = self.listbox(films, 2), []
        self.big(films, "Subir archivos a Mux", self.upload_movies)

        self.title(tasks, "Tareas", "El progreso de cada temporada o película aparece aquí.")
        view.pack(fill="both")

        self.title(conf, "Ajustes", "Se aplican a las próximas temporadas que crees.")
        self.title(series, "Mi contenido", "Series y películas subidas a Mux, con su playback ID.")
        self.library = self.listbox(series)
        self.row(series, [("Copiar playback ID", lambda: self.copy("{}")),
                          ("Copiar enlace", lambda: self.copy("https://stream.mux.com/{}.m3u8", link=True)),
                          ("Quitar de la lista", self.forget)])
        self.big(series, "Subir un ZIP de temporada ya creado", self.upload_existing)
        self.refresh()

        right = tk.Frame(conf); right.pack(side="right", anchor="n", fill="y")
        left = tk.Frame(conf); left.pack(side="left", anchor="n"); conf = left
        tk.Label(right, text="Carpeta de destino", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.dest = tk.Label(right, text=self.cfg.get("dest") or "Preguntar cada vez", font=FONT,
                             width=34, anchor="w", wraplength=270, justify="left")
        self.dest.pack(anchor="w", pady=4)
        self.row(right, [("Elegir carpeta", self.pick_dest), ("Quitar", lambda: self.set_dest(""))])
        tk.Label(right, text="Mux", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(20, 0))
        self.keys = []
        for text, value, hide in zip(("Token ID", "Token Secret"), mux.get_keys(), ("", "•")):
            tk.Label(right, text=text, font=FONT).pack(anchor="w", pady=(6, 2))
            e = tk.Entry(right, width=34, show=hide, relief="flat"); e.insert(0, value)
            e.pack(anchor="w", ipady=3); self.keys.append(e)
        self.auto = tk.BooleanVar(value=self.cfg.get("auto", False))
        self.auto_box = tk.Checkbutton(right, text="Subir a Mux al terminar", variable=self.auto,
                                       command=self.remember, font=("Segoe UI", 11))
        self.auto_box.pack(anchor="w", pady=(8, 2))
        self.wipe = tk.BooleanVar(value=self.cfg.get("wipe", False))
        self.wipe_box = tk.Checkbutton(right, text="Si se sube bien, borrar el ZIP de la temporada",
                                       variable=self.wipe, command=self.confirm_wipe, font=FONT)
        if self.auto.get(): self.wipe_box.pack(anchor="w", padx=(22, 0), after=self.auto_box)
        self.row(right, [("Guardar claves", self.save_keys)])
        self.vars = {}
        for key, text, val in [("volume", "Igualar volumen entre episodios", True), ("gpu", "Usar tarjeta gráfica", True),
                ("small", "Pesar menos (algo menos de calidad)", False),
                ("light", "Modo ligero (no calienta el PC)", True),
                ("delete", "Enviar el ZIP de capítulos a la papelera", False),
                ("off", "Apagar el PC al terminar todo", False)]:
            self.vars[key] = tk.BooleanVar(value=val)
            tk.Checkbutton(conf, text=text, variable=self.vars[key], font=("Segoe UI", 11)).pack(anchor="w", pady=2)
        self.vars["cloud"] = tk.BooleanVar(value=self.cfg.get("cloud", False))
        tk.Checkbutton(conf, text="Unir y separar con GitHub Actions", variable=self.vars["cloud"],
                       command=self.remember_cloud, font=("Segoe UI", 11)).pack(anchor="w", pady=2)
        tk.Label(conf, text="Resolución", font=FONT).pack(anchor="w", pady=(14, 4))
        self.size = ttk.Combobox(conf, values=["1920x1080", "1280x720", "1080x1920"], state="readonly", width=14)
        self.size.current(0); self.size.pack(anchor="w", pady=(0, 18))
        self.row(conf, [("Claro / oscuro", self.toggle), ("Configurar GitHub", self.github_window)])
        saved = self.cfg.get("options", {})
        for key, var in self.vars.items():
            if key in saved and key != "off": var.set(saved[key])
            var.trace_add("write", self.keep)
        self.size.set(saved.get("size", "1920x1080"))
        self.size.bind("<<ComboboxSelected>>", self.keep)
        tk.Label(side, text=f"Versión {updater.BUILD}", font=FONT).pack(side="bottom", anchor="w")
        self.auto_update = tk.BooleanVar(value=self.cfg.get("update", True))
        tk.Checkbutton(side, text="Actualizar sola", variable=self.auto_update, font=FONT,
                       command=self.keep).pack(side="bottom", anchor="w")
        if getattr(sys, "frozen", False):
            updater.cleanup(sys.executable)
            if self.auto_update.get(): threading.Thread(target=self.check_update, daemon=True).start()
        if TkinterDnD:
            root.drop_target_register(DND_FILES)
            root.dnd_bind("<<Drop>>", lambda e: self.open_files(root.tk.splitlist(e.data)))
        self.show("Crear temporada"); self.poll()

    def title(self, page, text, hint):
        tk.Label(page, text=text, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(page, text=hint, font=FONT).pack(anchor="w", pady=(2, 16))

    def listbox(self, page, rows=8):
        box = tk.Listbox(page, height=rows, bd=10, relief="flat", highlightthickness=0, font=("Segoe UI", 11),
                         selectbackground=RED, selectforeground="white", activestyle="none")
        box.pack(fill="x", pady=14)
        return box

    def big(self, page, text, cmd):
        b = self.button(page, text, cmd); b.primary = True
        b.pack(fill="x", ipady=8, pady=(22, 0))

    def show(self, name):
        self.current = name
        self.pages[name].tkraise(); self.paint()

    def button(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, padx=10, pady=3,
                         cursor="hand2", font=("Segoe UI", 10, "bold"))

    def row(self, parent, items):
        f = tk.Frame(parent); f.pack(fill="x")
        for text, cmd in items: self.button(f, text, cmd).pack(side="left", padx=(0, 12), ipady=4)

    # ---- tema ----
    def toggle(self):
        self.cfg["theme"] = "claro" if T["bg"] == fiesta.THEMES["oscuro"]["bg"] else "oscuro"
        T.update(fiesta.THEMES[self.cfg["theme"]]); mux.save(self.cfg)
        self.paint()

    def paint(self, w=None, bg=None):
        w = w or self.root
        kind = w.winfo_class()
        bg = T["panel"] if getattr(w, "side", False) else bg or T["bg"]
        if w is self.head: self.head.retheme()
        elif kind in ("Tk", "Frame", "Toplevel"): w.config(bg=bg)
        elif kind == "Label": w.config(bg=bg, fg=T["ink"])
        elif kind in ("Entry", "Text"): w.config(bg=T["panel"], fg=T["ink"], insertbackground=T["ink"])
        elif kind == "Canvas" and getattr(w, "scroll", False): w.config(bg=bg)
        elif kind == "Listbox": w.config(bg=T["panel"], fg=T["ink"])
        elif kind == "Checkbutton":
            w.config(bg=bg, fg=T["ink"], selectcolor=T["panel"], activebackground=bg,
                     activeforeground=T["ink"], highlightthickness=0)
        elif kind == "Button":
            if getattr(w, "nav", False):
                on = w.cget("text") == self.current
                w.config(bg=RED if on else bg, fg="white" if on else T["ink"], activebackground="#3ddc97")
            else:
                main = getattr(w, "primary", False)
                w.config(bg=RED if main else fiesta.GOLD, fg="white" if main else "#2b0a12",
                         activebackground="#3ddc97")
        for child in w.winfo_children(): self.paint(child, bg)

    # ---- entrada ----
    def pick(self):
        self.open_files(filedialog.askopenfilenames(filetypes=[("ZIP", "*.zip")]))

    def open_files(self, paths):
        zips = [p for p in paths if p.lower().endswith(".zip")]
        if len(zips) == 1: return self.load(zips[0])
        if zips:  # varios ZIP: una tarea por cada uno
            folder = self.cfg.get("dest") or filedialog.askdirectory(title="¿Dónde guardo las temporadas?")
            if not folder: return
            for p in zips:
                stem = os.path.splitext(os.path.basename(p))[0]
                try: names = list_videos(p)
                except (OSError, zipfile.BadZipFile): continue
                if names: self.add("merge", p, self.free(folder, stem), names, stem)

    def load(self, path):
        try:
            if core.is_season(path):
                self.split(path)
                return
            names = list_videos(path)
        except (OSError, zipfile.BadZipFile) as e:
            return messagebox.showerror(APP, f"No pude abrir el ZIP:\n{e}")
        if not names: return messagebox.showinfo(APP, "Ese ZIP no tiene videos AVI, MP4 ni MOV.")
        self.zip = path
        self.fill(names)
        self.serie.delete(0, "end"); self.serie.insert(0, os.path.splitext(os.path.basename(path))[0])

    def fill(self, names):
        self.list.delete(0, "end")
        for n in names: self.list.insert("end", n)

    def reorder(self, e):
        i = self.list.nearest(e.y)
        if self.drag is None or i == self.drag or not self.list.size(): return
        text = self.list.get(self.drag)
        self.list.delete(self.drag); self.list.insert(i, text); self.list.selection_set(i)
        self.drag = i

    def remove(self):
        if self.list.curselection(): self.list.delete(self.list.curselection()[0])

    # ---- vista previa y proyecto ----
    def preview(self, count):
        sel = self.list.curselection()
        names = self.list.get(sel[0], sel[0] + count - 1) if sel else ()
        if len(names) != count:
            return messagebox.showinfo(APP, "Selecciona un video" + (" que tenga otro después." if count == 2 else "."))
        job = core.Job("preview", self.zip, "", opt=self.options())
        def work():
            try:
                path = job.preview(names, self.tmp)
                if hasattr(os, "startfile"): os.startfile(path)
                else: subprocess.run(["xdg-open", path])
            except Exception as e:
                self.note = f"No pude crear la vista previa: {e}"
        threading.Thread(target=work, daemon=True).start()

    def options(self):
        return {**{k: v.get() for k, v in self.vars.items()}, "size": self.size.get()}

    def save_project(self, path=None):
        if not self.zip: return
        path = path or filedialog.asksaveasfilename(defaultextension=".disoda", filetypes=[("Proyecto", "*.disoda")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"zip": self.zip, "names": self.list.get(0, "end"), "options": self.options()}, f)

    def load_project(self, path=None):
        path = path or filedialog.askopenfilename(filetypes=[("Proyecto", "*.disoda")])
        if not path: return
        try:
            with open(path, encoding="utf-8") as f: data = json.load(f)
            have = set(list_videos(data["zip"]))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
            return messagebox.showerror(APP, f"No pude abrir el proyecto:\n{e}")
        self.zip = data["zip"]
        self.fill([n for n in data["names"] if n in have])
        for k, v in data["options"].items():
            if k == "size": self.size.set(v)
            elif k in self.vars and k not in ("off", "delete"): self.vars[k].set(v)

    # ---- tareas ----
    def create(self):
        if not self.zip or not self.list.size(): return messagebox.showinfo(APP, "Primero abre un ZIP.")
        serie = self.serie.get().strip() or "Temporada"
        out = self.target(serie) or filedialog.asksaveasfilename(
            defaultextension=".zip", initialfile=self.safe(serie) + ".zip", filetypes=[("ZIP", "*.zip")])
        if out: self.add("merge", self.zip, out, self.list.get(0, "end"), serie)

    def pick_split(self):
        path = filedialog.askopenfilename(filetypes=[("ZIP de temporada", "*.zip")])
        if path: self.split(path)

    def split(self, path):
        """Muestra los capitulos de una temporada antes de separarla."""
        try:
            with zipfile.ZipFile(path) as z:
                txt = next(n for n in z.namelist() if n.endswith("_capitulos.txt"))
                rows = z.read(txt).decode("utf-8").splitlines()[1:]
        except (OSError, zipfile.BadZipFile, StopIteration, ValueError):
            return messagebox.showerror(APP, "Ese ZIP no es una temporada creada con DiSoda.")
        self.season = path
        self.chapters.delete(0, "end")
        for row in rows:
            _, dur, name = row.split(" | ", 2)
            self.chapters.insert("end", f"{name}   ({dur})")
        self.show("Separar temporada")

    def do_split(self):
        if not self.season: return messagebox.showinfo(APP, "Primero elige un ZIP de temporada.")
        folder = filedialog.askdirectory(title="¿Dónde guardo los capítulos?")
        if folder:
            stem = os.path.splitext(os.path.basename(self.season))[0]
            self.add("split", self.season, os.path.join(folder, stem + "_capitulos"))

    # ---- destino y Mux ----
    def safe(self, name):
        return "".join("_" if c in '<>:"/\\|?*' else c for c in name)

    def free(self, folder, serie):
        """Ruta libre en la carpeta: nunca pisa un ZIP que ya existe."""
        path, k = os.path.join(folder, self.safe(serie) + ".zip"), 2
        while os.path.exists(path) or any(j.out == path and j.state in ("wait", "run") for j in self.jobs):
            path, k = os.path.join(folder, f"{self.safe(serie)} ({k}).zip"), k + 1
        return path

    def target(self, serie):
        folder = self.cfg.get("dest")
        return self.free(folder, serie) if folder and os.path.isdir(folder) else ""

    def pick_dest(self):
        folder = filedialog.askdirectory(title="Carpeta para los ZIP")
        if folder: self.set_dest(folder)

    def set_dest(self, folder):
        self.cfg["dest"] = folder; mux.save(self.cfg)
        self.dest.config(text=folder or "Preguntar cada vez")

    def remember(self):
        self.cfg["auto"] = self.auto.get(); mux.save(self.cfg)
        if self.auto.get(): self.wipe_box.pack(anchor="w", padx=(22, 0), after=self.auto_box)
        else: self.wipe_box.pack_forget()

    def confirm_wipe(self):
        if self.wipe.get() and not messagebox.askyesno(APP, "El ZIP de la temporada se borrará del PC para siempre "
                "(no va a la papelera) cuando Mux confirme que el video está listo.\n\n¿Activarlo?"):
            self.wipe.set(False)
        self.cfg["wipe"] = self.wipe.get(); mux.save(self.cfg)

    def clean(self, job):
        """Borra el ZIP ya subido y deja al lado el txt de duraciones."""
        try:
            with zipfile.ZipFile(job.out) as z:
                txt = next(n for n in z.namelist() if n.endswith("_capitulos.txt"))
                with open(os.path.join(os.path.dirname(os.path.abspath(job.out)), txt), "wb") as f:
                    f.write(z.read(txt))
            os.remove(job.out)
            job.msg = "Subida a Mux y ZIP borrado"
        except (OSError, zipfile.BadZipFile, StopIteration):
            job.msg = "Subida a Mux, pero no pude borrar el ZIP"

    def remember_cloud(self):
        self.cfg["cloud"] = self.vars["cloud"].get(); mux.save(self.cfg)

    def github_window(self):
        win = tk.Toplevel(self.root, padx=24, pady=20); win.title("GitHub"); win.resizable(False, False)
        entries = []
        for text, value, hide in (("Repositorio (usuario/nombre)", self.cfg.get("repo") or updater.REPO, ""),
                                  ("Token de acceso", self.token, "•")):
            tk.Label(win, text=text, font=FONT).pack(anchor="w", pady=(6, 2))
            e = tk.Entry(win, width=42, show=hide, relief="flat"); e.insert(0, value); e.pack(ipady=4)
            entries.append(e)
        def save():
            repo = entries[0].get().strip().removeprefix("https://github.com/").removesuffix(".git").strip("/")
            self.cfg["repo"] = repo; mux.save(self.cfg)
            self.token = entries[1].get().strip(); cloud.set_token(self.token)
            win.destroy()
        b = self.button(win, "Guardar", save); b.primary = True; b.pack(fill="x", pady=(14, 0), ipady=4)
        self.paint(win)
        return entries, save

    def keep(self, *_):
        """Guarda los ajustes para la proxima vez y para despues de actualizar."""
        self.cfg["options"] = {k: v.get() for k, v in self.vars.items() if k != "off"} | {"size": self.size.get()}
        self.cfg["update"] = self.auto_update.get()
        mux.save(self.cfg)

    # ---- actualizaciones ----
    def check_update(self):
        try: self.update = updater.download(sys.executable, self.token)
        except Exception: pass  # sin internet o sin versiones: se probara otra vez al abrir

    def install(self, restart):
        new, self.update = self.update, None
        try: updater.apply(sys.executable, new, restart); return True
        except OSError as e:
            messagebox.showwarning(APP, f"No pude actualizar. Pon el programa en una carpeta con permiso de escritura.\n{e}")

    def current_keys(self):
        return tuple(e.get().strip() for e in self.keys)

    def save_keys(self):
        ok = mux.set_keys(*self.current_keys())
        messagebox.showinfo(APP, "Claves guardadas." if ok else "No pude guardarlas; solo valdrán hasta cerrar la app.")

    def upload_existing(self):
        if not all(self.current_keys()): return messagebox.showinfo(APP, "Pon tus claves de Mux en Ajustes.")
        path = filedialog.askopenfilename(filetypes=[("ZIP de temporada", "*.zip")])
        if not path: return
        try: ok = core.is_season(path)
        except (OSError, zipfile.BadZipFile): ok = False
        if not ok: return messagebox.showerror(APP, "Ese ZIP no es una temporada de DiSoda.")
        self.add("upload", path, path + " (subida)", serie=os.path.splitext(os.path.basename(path))[0])

    # ---- peliculas ----
    def pick_movies(self):
        for p in filedialog.askopenfilenames(filetypes=[("Video", "*.mp4 *.mov *.avi *.mkv")]):
            if p not in self.files:
                self.files.append(p); self.movies.insert("end", os.path.basename(p))

    def from_okru(self):
        lines = [l.strip() for l in self.links.get("1.0", "end").splitlines() if l.strip()]
        if not lines: return messagebox.showinfo(APP, "Pega al menos un enlace de OK.ru.")
        if not all(self.current_keys()): return messagebox.showinfo(APP, "Pon tus claves de Mux en Ajustes.")
        bad = []
        for line in lines:
            url = okru.clean(line)
            if url: self.add("okru", url, f"Video de OK.ru {len(self.jobs) + 1}")
            else: bad.append(line)
        self.links.delete("1.0", "end")
        if bad:
            self.links.insert("1.0", "\n".join(bad))
            messagebox.showinfo(APP, "Estos no son enlaces de OK.ru:\n" + "\n".join(bad[:5]))

    def remove_movie(self):
        sel = self.movies.curselection()
        if sel: del self.files[sel[0]]; self.movies.delete(sel[0])

    def upload_movies(self):
        if not self.files: return messagebox.showinfo(APP, "Primero elige una película.")
        if not all(self.current_keys()): return messagebox.showinfo(APP, "Pon tus claves de Mux en Ajustes.")
        for p in self.files:
            self.add("movie", p, p + " (subida)", serie=os.path.splitext(os.path.basename(p))[0])
        self.files = []; self.movies.delete(0, "end")

    def refresh(self):
        self.library.delete(0, "end")
        for s in self.cfg.get("series", []):
            extra = ", signed" if s.get("policy") == "signed" else ""
            self.library.insert("end", f"{s.get('type', 'Serie')}: {s['serie']}   |   {s['id']}   ({s['date']}{extra})")

    def copy(self, pattern, link=False):
        sel = self.library.curselection()
        if not sel: return messagebox.showinfo(APP, "Selecciona un elemento.")
        if link and self.cfg["series"][sel[0]].get("policy") == "signed":
            return messagebox.showinfo(APP, "Es signed: el enlace necesita un token firmado desde tu servidor.")
        self.root.clipboard_clear(); self.root.clipboard_append(pattern.format(self.cfg["series"][sel[0]]["id"]))

    def forget(self):
        sel = self.library.curselection()
        if sel:
            del self.cfg["series"][sel[0]]; mux.save(self.cfg); self.refresh()

    def add(self, kind, src, out, names=(), serie=""):
        same = lambda a, b: os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
        if same(src, out) or any(j.state in ("wait", "run") and same(j.out, out) for j in self.jobs):
            return messagebox.showerror(APP, "Elige otro nombre: ese archivo ya se está usando.")
        opt = self.options()
        opt["mux"] = kind == "merge" and self.auto.get()
        opt["wipe"] = opt["mux"] and self.wipe.get()
        opt["policy"] = self.policy.get() if kind in ("movie", "okru") else "public"
        if opt["mux"] or kind in ("upload", "movie", "okru"):
            opt["keys"] = self.current_keys()
            if not all(opt["keys"]): return messagebox.showerror(APP, "Faltan las claves de Mux (en Ajustes).")
        opt["cloud"] = opt["cloud"] and kind in ("merge", "split")
        if opt["cloud"]:
            opt["repo"], opt["token"] = self.cfg.get("repo") or updater.REPO, self.token
            if not (opt["repo"] and opt["token"]):
                return messagebox.showerror(APP, "Falta configurar GitHub (en Ajustes).")
        job = core.Job(kind, src, out, names, opt)
        job.name = serie
        self.jobs.append(job)
        f = tk.Frame(self.tasks); f.pack(fill="x", pady=4)
        label = tk.Label(f, font=FONT, anchor="w", width=70); label.grid(row=0, column=0, columnspan=2, sticky="w")
        bar = fiesta.Bar(f, 560); bar.grid(row=1, column=0)
        btn = self.button(f, "Cancelar", job.cancel.set); btn.grid(row=1, column=1, padx=8)
        self.rows[job] = (label, bar, f, btn)
        self.show("Tareas")
        self.batch.append(job)
        threading.Thread(target=job.run, args=(self.slots,), daemon=True).start()

    def poll(self):
        for job, (label, bar, _, btn) in self.rows.items():
            stopping = job.cancel.is_set() and job.state != "done"
            bar.off = stopping or job.state == "fail"
            if not bar.off: bar.target = job.pct
            if job.state in ("done", "fail"):
                btn.config(text="Borrar tarea", state="normal", command=lambda j=job: self.drop(j))
            elif stopping:
                btn.config(text="Cancelando...", state="disabled")
            label.config(text=f"{os.path.basename(job.out)}: {job.msg}  {job.eta()}"[:100])
        if self.note: note, self.note = self.note, ""; messagebox.showerror(APP, note)
        self.head.fast = any(j.state == "run" for j in self.jobs)
        for job in self.jobs:
            if job.playback and job.state == "done":
                self.cfg.setdefault("series", []).insert(0, {"serie": job.name, "id": job.playback,
                    "type": "Película" if job.kind in ("movie", "okru") else "Serie", "policy": job.opt.get("policy"),
                                                             "date": time.strftime("%d/%m/%Y")})
                mux.save(self.cfg); self.refresh()  # primero guardar el ID, luego borrar
                if job.opt.get("wipe") and job.ready: self.clean(job)
                job.playback = None
        for job in self.batch:
            if job.state == "done" and job.opt.get("delete") and job.kind == "merge": self.trash(job)
        if self.batch and all(j.state == "fail" or (j.state == "done" and not j.playback) for j in self.batch):
            done, self.batch = self.batch, []
            self.finished(all(j.state == "done" for j in done))
        if self.update and not (self.jobs or self.zip or self.files):  # nada a medias
            if self.install(True):
                shutil.rmtree(self.tmp, ignore_errors=True); return self.root.destroy()
        self.root.after(200, self.poll)

    def drop(self, job):
        """Quita la tarea de la lista; no borra ningun archivo."""
        self.rows.pop(job)[2].destroy()
        self.jobs.remove(job)

    def trash(self, job):
        job.opt["delete"] = False
        if any(j.src == job.src and j.state in ("wait", "run") for j in self.jobs): return
        try:
            send2trash(os.path.abspath(job.src)); job.msg += " (ZIP de capítulos en la papelera)"
        except Exception:
            job.msg += " (no pude mover el ZIP a la papelera)"

    def finished(self, ok):
        self.root.bell(); self.root.deiconify(); self.root.lift()
        if ok: self.head.party = 150
        if ok and self.vars["off"].get() and sys.platform == "win32":
            subprocess.run(["shutdown", "/s", "/t", "60"])
            messagebox.showwarning(APP, "Todo listo. El PC se apagará en 60 segundos.\nPulsa Aceptar para CANCELAR el apagado.")
            subprocess.run(["shutdown", "/a"])
        else:
            messagebox.showinfo(APP, "¡Todo listo!" if ok else "Terminado, pero alguna tarea falló o se canceló.")

    def close(self):
        running = [j for j in self.jobs if j.state in ("wait", "run")]
        if running and not messagebox.askyesno(APP, "Hay tareas en marcha. ¿Cancelarlas y salir?"): return
        for j in running: j.cancel.set()
        def quit_when_idle():
            if any(j.state == "run" for j in running): return self.root.after(100, quit_when_idle)
            if self.update: self.install(False)
            shutil.rmtree(self.tmp, ignore_errors=True); self.root.destroy()
        quit_when_idle()

if __name__ == "__main__":
    root = TkinterDnD.Tk() if TkinterDnD else tk.Tk(); App(root); root.mainloop()
