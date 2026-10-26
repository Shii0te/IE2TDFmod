"""Canvas de minimap avec zoom (molette) et deplacement (clic droit/milieu glisse).

Les elements sont dessines en coordonnees "pixels image" (256x256, comme la minimap du jeu) : le canvas les convertit.
Les ovales gardent un rayon constant a l'ecran (marqueurs), le reste suit le zoom.
"""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

IMG_W, IMG_H = 256, 256


class ZoomCanvas(tk.Canvas):
    def __init__(self, parent, redraw, view_w=384, view_h=384, max_zoom=8.0, image_size=(256,256), **kw):
        super().__init__(parent, width=view_w, height=view_h, bg="#252526",
                         highlightthickness=1, cursor="crosshair", **kw)
        self.redraw = redraw
        self.vw, self.vh = view_w, view_h
        self.image_w, self.image_h = image_size
        self.base = view_w / self.image_w
        self.max_zoom = max_zoom
        self.zoom = 1.0
        self.vx = self.vy = 0.0
        self._src = None
        self._tk_img = None
        self._pan = None
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.25))
        self.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 0.8))
        for b in (2, 3):
            self.bind(f"<ButtonPress-{b}>", self._pan_start)
            self.bind(f"<B{b}-Motion>", self._pan_move)
        self.lbl_zoom = None

    # --- transformation -------------------------------------------------
    @property
    def scale(self):
        return self.base * self.zoom

    def to_canvas(self, x, y):
        s = self.scale
        return (x - self.vx) * s, (y - self.vy) * s

    def img_xy(self, event):
        s = self.scale
        return event.x / s + self.vx, event.y / s + self.vy

    def _clamp(self):
        s = self.scale
        self.vx = min(max(self.vx, 0.0), max(0.0, self.image_w - self.vw / s))
        self.vy = min(max(self.vy, 0.0), max(0.0, self.image_h - self.vh / s))

    # --- zoom / pan -------------------------------------------------------
    def _on_wheel(self, e):
        self._zoom_at(e.x, e.y, 1.25 if e.delta > 0 else 0.8)

    def _zoom_at(self, cx, cy, factor):
        ix, iy = self.img_xy(type("E", (), {"x": cx, "y": cy}))
        self.zoom = min(max(self.zoom * factor, 1.0), self.max_zoom)
        s = self.scale
        self.vx, self.vy = ix - cx / s, iy - cy / s
        self._clamp()
        self._changed()

    def set_zoom(self, zoom):
        self._zoom_at(self.vw / 2, self.vh / 2, zoom / self.zoom)

    def reset_view(self):
        self.zoom, self.vx, self.vy = 1.0, 0.0, 0.0
        self._changed()

    def _pan_start(self, e):
        self._pan = (e.x, e.y, self.vx, self.vy)

    def _pan_move(self, e):
        if not self._pan:
            return
        x0, y0, vx0, vy0 = self._pan
        s = self.scale
        self.vx, self.vy = vx0 - (e.x - x0) / s, vy0 - (e.y - y0) / s
        self._clamp()
        self._changed()

    def _changed(self):
        if self.lbl_zoom is not None:
            self.lbl_zoom.configure(text=f"Zoom ×{self.zoom:.1f}")
        self.redraw()

    def toolbar(self, parent):
        bar = ttk.Frame(parent)
        ttk.Button(bar, text="➖", width=3, command=lambda: self.set_zoom(self.zoom / 1.5)).pack(side="left")
        ttk.Button(bar, text="➕", width=3, command=lambda: self.set_zoom(self.zoom * 1.5)).pack(side="left", padx=2)
        ttk.Button(bar, text="Réinit.", command=self.reset_view).pack(side="left")
        self.lbl_zoom = ttk.Label(bar, text="Zoom ×1.0", font=("Segoe UI", 8))
        self.lbl_zoom.pack(side="left", padx=8)
        ttk.Label(bar, text="Molette : zoom", font=("Segoe UI", 8)).pack(side="left")
        return bar

    # --- dessin -----------------------------------------------------------
    def clear(self, image: Image.Image | None):
        """Efface et redessine le fond (image 256x256 ou None)."""
        self.delete("all")
        self._src = image
        if image is None:
            return
        s = self.scale
        box = (self.vx, self.vy, self.vx + self.vw / s, self.vy + self.vh / s)
        view = image.resize((self.vw, self.vh), Image.Resampling.NEAREST, box=box)
        self._tk_img = ImageTk.PhotoImage(view)
        super().create_image(0, 0, anchor="nw", image=self._tk_img)

    def create_line(self, x0, y0, x1, y1, **kw):
        a, b = self.to_canvas(x0, y0), self.to_canvas(x1, y1)
        return super().create_line(*a, *b, **kw)

    def create_rectangle(self, x0, y0, x1, y1, **kw):
        a, b = self.to_canvas(x0, y0), self.to_canvas(x1, y1)
        return super().create_rectangle(*a, *b, **kw)

    def create_oval(self, x0, y0, x1, y1, **kw):
        cx, cy = self.to_canvas((x0 + x1) / 2, (y0 + y1) / 2)
        rx, ry = abs(x1 - x0) / 2, abs(y1 - y0) / 2
        return super().create_oval(cx - rx, cy - ry, cx + rx, cy + ry, **kw)


class ScrollFrame(ttk.Frame):
    """Cadre defilant (molette quand la souris est dessus) ; ajouter les widgets dans `.body`."""

    def __init__(self, parent, autohide=False):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg="#ffffff")
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        def update_region(event=None):
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
            if autohide:
                if self.body.winfo_reqheight()>self.canvas.winfo_height()+1:
                    if not self.vbar.winfo_manager():
                        self.vbar.pack(side="right",fill="y",before=self.canvas)
                else:
                    self.vbar.pack_forget()
        def resize(event):
            self.canvas.itemconfigure(self._win,width=event.width)
            update_region()
        self.body.bind("<Configure>",update_region)
        self.canvas.bind("<Configure>",resize)
        self.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        # Ne pas voler la molette aux listes deroulantes ouvertes / zones de zoom
        if isinstance(e.widget, ZoomCanvas) or str(e.widget).endswith("popdown.f.l"):
            return
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
