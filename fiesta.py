"""Decoracion animada: soda navidena (nieve, burbujas, luces y barra de refresco)."""
import math, random, tkinter as tk
BG, PANEL, INK, RED, GOLD, PINE = "#2b0a12", "#4a1420", "#fff8ec", "#d7263d", "#ffc857", "#14684d"
W = 680
THEMES = {"oscuro": dict(bg="#2b0a12", panel="#4a1420", ink="#fff8ec", gold="#ffc857", snow="#fff8ec"),
          "claro": dict(bg="#fdf3ec", panel="#f3d5d0", ink="#3a0c17", gold="#a35f00", snow="#6fb1df")}
T = dict(THEMES["oscuro"])
LIGHTS = ["#ff4d5e", "#ffc857", "#3ddc97", "#5ec8ff"]

class Header(tk.Canvas):
    def __init__(self, root):
        super().__init__(root, width=W, height=160, bg=BG, highlightthickness=0)
        self.t, self.fast, self.party = 0, False, 0
        self.snow = [[random.random() * W, random.random() * 160, random.uniform(.5, 1.6),
                      self.create_oval(0, 0, 0, 0, fill=INK, width=0)] for _ in range(55)]
        # cable y luces
        pts = [(x, 8 + 9 * abs(math.sin(x / 85 * math.pi / 1))) for x in range(0, W + 1, 5)]
        self.create_line(pts, fill=PINE, width=2)
        self.lights = [self.create_oval(x - 5, y, x + 5, y + 13, width=0)
                       for x in range(22, W, 43) for y in [8 + 9 * abs(math.sin(x / 85 * math.pi))]]
        self.create_text(4, 72, text="DiSoda", anchor="w", fill=RED, font=("Segoe UI", 38, "bold"))
        self.create_text(2, 70, text="DiSoda", anchor="w", tags="ink", fill=INK, font=("Segoe UI", 38, "bold"))
        self.create_text(4, 114, text="Season Creator", anchor="w", tags="gold", fill=GOLD, font=("Segoe UI", 20, "bold"))
        self.create_text(4, 144, text="Tus episodios, una sola temporada.", anchor="w", fill=INK, tags="ink",
                         font=("Segoe UI", 10))
        self.bottle()
        self.fizz = [[random.uniform(585, 625), random.uniform(80, 148), random.uniform(.5, 1.5),
                      self.create_oval(0, 0, 0, 0, outline="#ffb3a7")] for _ in range(14)]
        self.tick()

    def retheme(self):
        self.config(bg=T["bg"])
        self.itemconfig("ink", fill=T["ink"]); self.itemconfig("gold", fill=T["gold"])

    def bottle(self):
        glass = [592, 42, 618, 42, 618, 62, 634, 86, 634, 148, 626, 156, 584, 156, 576, 148, 576, 86, 592, 62]
        self.create_polygon(glass, fill="#7a1022", outline="#bfeee0", width=3)
        self.create_rectangle(577, 100, 633, 128, fill=INK, width=0)
        self.create_text(605, 114, text="DiSoda", fill=RED, font=("Segoe UI", 10, "bold"))
        # gorro navideno
        self.create_polygon(586, 42, 603, 18, 640, 34, 622, 34, 624, 42, fill=RED, smooth=False)
        self.create_rectangle(584, 40, 626, 49, fill=INK, width=0)
        self.pom = self.create_oval(634, 28, 648, 42, fill=INK, width=0)

    def tick(self):
        self.t += 1
        speed = 2.5 if self.fast else 1
        for f in self.snow:
            f[1] = (f[1] + f[2] * speed) % 164
            x, r = f[0] + 6 * math.sin(self.t / 18 + f[2] * 9), f[2] * 1.7
            self.coords(f[3], x - r, f[1] - r, x + r, f[1] + r)
            color = random.choice(LIGHTS) if self.party else T["snow"]
            self.itemconfig(f[3], fill=color)
        for f in self.fizz:
            f[1] -= f[2] * speed
            if f[1] < 76: f[1] = 150
            self.coords(f[3], f[0] - 3, f[1] - 3, f[0] + 3, f[1] + 3)
        for i, light in enumerate(self.lights):
            on = (i + self.t // (4 if self.fast else 12)) % 3
            self.itemconfig(light, fill=LIGHTS[i % 4] if on else T["panel"])
        sway = 3 * math.sin(self.t / 8)
        self.coords(self.pom, 634, 28 + sway, 648, 42 + sway)
        self.party = max(self.party - 1, 0)
        self.after(33, self.tick)

class Bar(tk.Canvas):
    """Barra que se llena como un vaso de refresco."""
    def __init__(self, root, width=W):
        self.w = width
        super().__init__(root, width=width, height=40, bg=T["panel"], highlightthickness=0)
        self.target, self.value, self.t = 0, 0, 0
        self.off, self.timer = False, None
        self.tick()

    def destroy(self):
        if self.timer: self.after_cancel(self.timer)
        super().destroy()

    def tick(self):
        if self.off:  # cancelada o fallida: gris y quieta
            self.delete("all"); self.config(bg=T["panel"])
            self.create_rectangle(0, 0, self.w, 40, fill="#7d7d7d", width=0)
            self.create_text(self.w / 2, 20, text=f"{self.value:.0f}%", fill="white", font=("Segoe UI", 12, "bold"))
            self.timer = self.after(300, self.tick)
            return
        self.t += 1
        self.value += (self.target - self.value) * .12
        self.delete("all")
        self.config(bg=T['panel'])
        edge = self.w * self.value / 100
        if edge > 2:
            wave = [(edge + 6 * math.sin(y / 7 + self.t / 4), y) for y in range(0, 41, 4)]
            self.create_polygon([(0, 0), *wave, (0, 40)], fill=RED)
            self.create_line(wave, fill=INK, width=6, smooth=True)  # espuma
            for i in range(int(edge // 26)):
                x, y = i * 26 + 12, 38 - (self.t * (1 + i % 3) + i * 13) % 36
                self.create_oval(x, y, x + 5, y + 5, outline="#ffb3a7")
        self.create_text(self.w / 2, 20, text=f"{self.value:.0f}%", fill=T["ink"], font=("Segoe UI", 12, "bold"))
        self.timer = self.after(40, self.tick)
