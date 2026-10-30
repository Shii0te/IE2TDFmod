"""Onglet « Équipement » : modèles de chaussures et palettes de gants (modifier ou ajouter à la base du jeu)."""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

from PIL import Image, ImageTk

import item_assets
import shoe_assets
from separate_custom_map import plain, raw_entries
from zoom_canvas import ScrollFrame

ACTIONS = ("shoe_edit", "shoe_new", "glove_edit")


def describe(item: dict) -> str:
    action = item.get("action")
    if action == "shoe_edit":
        text = f"Chaussure n°{item['model']} : couleurs"
        if item.get("name") is not None or item.get("description") is not None:
            text += " et texte"
        return text + " modifiés"
    if action == "shoe_new":
        return f"Nouvelle chaussure « {item.get('name', '')} » ajoutée à la base"
    return f"Gants n°{item['index'] + 1} : couleurs modifiées"


def title_of(item: dict) -> str:
    return {"shoe_edit": f"Chaussure {item.get('model')}",
            "shoe_new": f"Nouvelle chaussure : {item.get('name', '')}",
            "glove_edit": f"Gants {item.get('index', 0) + 1}"}.get(item.get("action"), "Équipement")


def validate(item: dict) -> list[str]:
    errors = []
    colors = item.get("colors")
    if item.get("action") not in ACTIONS:
        errors.append("action inconnue")
    if not (isinstance(colors, list) and len(colors) == 16 and all(isinstance(c, int) and 0 <= c < 0x8000 for c in colors)):
        errors.append("palette de 16 couleurs attendue")
    if item.get("action") in ("shoe_edit", "shoe_new") and not (
            isinstance(item.get("prefix"), int) and isinstance(item.get("model"), int)):
        errors.append("modèle de chaussure absent")
    if item.get("action") == "glove_edit" and not isinstance(item.get("index"), int):
        errors.append("palette de gants absente")
    if item.get("action") == "shoe_new":
        if not isinstance(item.get("template_item"), int):
            errors.append("objet modèle absent")
        name, description = item.get("name"), item.get("description")
        if not isinstance(name, str) or not isinstance(description, str):
            errors.append("nom et description obligatoires")
        else:
            try:
                item_assets.check_text(name, description)
            except ValueError as exc:
                errors.append(str(exc).rstrip("."))
    if item.get("action") == "shoe_edit" and (item.get("name") is not None or item.get("description") is not None):
        if not isinstance(item.get("item_index"), int):
            errors.append("objet à renommer absent")
        else:
            try:
                item_assets.check_text(item.get("name"), item.get("description"))
            except ValueError as exc:
                errors.append(str(exc).rstrip("."))
    return errors


def apply_items(rom, items: list[dict]) -> list[str]:
    """Applique les éléments « équipement » du projet à une ROM ouverte. Renvoie le journal."""
    log = []
    for item in items:
        problems = validate(item)
        if problems:
            raise ValueError(f"{title_of(item)} : {', '.join(problems)}")
        if item["action"] == "shoe_edit":
            blocks = shoe_assets.set_palette(rom, item["prefix"], item["model"], item["colors"])
            log.append(f"Chaussure {item['model']} : palette appliquée à {blocks} modèles (B et S).")
            if item.get("name") is not None or item.get("description") is not None:
                item_assets.set_text(rom, item["item_index"], item.get("name"), item.get("description"))
                log.append(f"Objet n°{item['item_index']} : nom et description mis à jour.")
        elif item["action"] == "shoe_new":
            prefix, model = shoe_assets.create_model(rom, item["prefix"], item["model"], item["colors"])
            slot = item_assets.create_item(rom, item["template_item"], item["name"], item["description"],
                                           shoe_assets.last_row(rom))
            log.append(f"Nouvelle chaussure : modèle n°{model} et objet « {item['name']} » (n°{slot}) ajoutés à la base.")
        else:
            shoe_assets.set_glove(rom, item["index"], item["colors"])
            log.append(f"Gants {item['index'] + 1} : palette appliquée.")
    return log


class EquipmentEditor(ttk.Frame):
    def __init__(self, parent, app, rom_path):
        super().__init__(parent)
        self.app = app
        self.rom_path = rom_path
        self.rom = None
        self.entries = {}
        self.models = {}
        self.linked = []
        self.kind = tk.StringVar(value="shoes")
        self.colors = [0] * 16
        self.original = [0] * 16
        self.current = None
        self.swatches = []
        self.viewer = None
        self._photo = None
        self._preview_job = None
        self.var_item = tk.StringVar()
        self.var_name = tk.StringVar()
        self.var_new_name = tk.StringVar()
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        bar = ttk.Frame(self)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        for value, label in (("shoes", "Chaussures"), ("gloves", "Gants")):
            ttk.Radiobutton(bar, text=label, variable=self.kind, value=value,
                            command=self._fill_list).pack(side="left", padx=(0, 12))
        left = ttk.Frame(self)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        self.listbox = tk.Listbox(left, width=24, height=26, exportselection=False)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="y")
        scroll.pack(side="left", fill="y")
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._select())
        area = ScrollFrame(self, autohide=True)
        area.grid(row=1, column=1, sticky="nsew")
        right = area.body
        self.lbl_title = ttk.Label(right, text="Choisis un élément dans la liste.", font=("Segoe UI", 11, "bold"))
        self.lbl_title.pack(anchor="w")
        self.lbl_info = ttk.Label(right, text="", wraplength=620, justify="left")
        self.lbl_info.pack(anchor="w", pady=(2, 6))
        views = ttk.Frame(right)
        views.pack(anchor="w")
        flat = ttk.Frame(views)
        flat.pack(side="left", padx=(0, 10), anchor="n")
        ttk.Label(flat, text="Texture").pack(anchor="w")
        self.preview = tk.Label(flat, bg="#202939", width=144, height=144)
        self.preview.pack()
        self.holder3d = ttk.Frame(views)
        self.holder3d.pack(side="left", anchor="n")
        ttk.Label(self.holder3d, text="Modèle 3D avec les couleurs choisies").pack(anchor="w")
        grid = ttk.LabelFrame(right, text="Couleurs (clic pour modifier)", padding=6)
        grid.pack(anchor="w", pady=6)
        for i in range(16):
            swatch = tk.Button(grid, width=4, height=1, relief="solid", bd=1,
                               command=lambda index=i: self._pick(index))
            swatch.grid(row=i // 8, column=i % 8, padx=2, pady=2)
            self.swatches.append(swatch)
        ttk.Button(grid, text="Couleurs d'origine", command=self._reset).grid(row=0, column=8, rowspan=2, padx=(10, 0))

        self.edit_box = ttk.LabelFrame(right, text="Modifier cette chaussure du jeu", padding=6)
        self.edit_box.pack(fill="x", pady=4)
        self.text_box = ttk.Frame(self.edit_box)
        self.text_box.pack(fill="x")
        self.item_row = ttk.Frame(self.text_box)
        self.item_row.pack(fill="x")
        ttk.Label(self.item_row, text="Objet du jeu qui l'utilise :").pack(side="left")
        self.cb_item = ttk.Combobox(self.item_row, textvariable=self.var_item, state="readonly", width=34)
        self.cb_item.pack(side="left", padx=6)
        self.cb_item.bind("<<ComboboxSelected>>", lambda _e: self._load_item_text())
        text_row = ttk.Frame(self.text_box)
        text_row.pack(fill="x", pady=(4, 0))
        ttk.Label(text_row, text="Nom en jeu :").grid(row=0, column=0, sticky="w")
        self.ent_name = ttk.Entry(text_row, textvariable=self.var_name, width=34)
        self.ent_name.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(text_row, text="Description :").grid(row=1, column=0, sticky="nw", pady=(4, 0))
        self.txt_desc = tk.Text(text_row, width=46, height=3, font=("Segoe UI", 9))
        self.txt_desc.grid(row=1, column=1, sticky="w", padx=6, pady=(4, 0))
        self.btn_edit = ttk.Button(self.edit_box, text="Enregistrer ces modifications dans le projet",
                                   command=self._add_edit)
        self.btn_edit.pack(anchor="w", pady=(6, 0))

        self.new_box = ttk.LabelFrame(right, text="Ajouter une nouvelle chaussure à la base du jeu", padding=6)
        self.new_box.pack(fill="x", pady=4)
        ttk.Label(self.new_box, wraplength=620, justify="left",
                  text="Crée une chaussure de plus, sans toucher à celle-ci : un nouveau modèle 3D (copie de celui-ci avec "
                       "les couleurs ci-dessus), une ligne dans la table des chaussures et un nouvel objet avec son nom "
                       "et sa description. Elle est ajoutée à la base du jeu mais n'est obtenable que lorsqu'une boutique "
                       "ou un coffre la donne.").pack(anchor="w")
        new_row = ttk.Frame(self.new_box)
        new_row.pack(fill="x", pady=(4, 0))
        ttk.Label(new_row, text="Nom en jeu :").grid(row=0, column=0, sticky="w")
        ttk.Entry(new_row, textvariable=self.var_new_name, width=34).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(new_row, text="Description :").grid(row=1, column=0, sticky="nw", pady=(4, 0))
        self.txt_new_desc = tk.Text(new_row, width=46, height=3, font=("Segoe UI", 9))
        self.txt_new_desc.grid(row=1, column=1, sticky="w", padx=6, pady=(4, 0))
        self.btn_new = ttk.Button(self.new_box, text="➕ Ajouter cette nouvelle chaussure à la base du jeu",
                                  command=self._add_new)
        self.btn_new.pack(anchor="w", pady=(6, 0))
        self.bind("<Map>", lambda _e: self._ensure_loaded())

    # --- données -----------------------------------------------------------------
    def _ensure_loaded(self):
        if self.rom is not None:
            return
        try:
            import ndspy.rom
            self.rom = ndspy.rom.NintendoDSRom.fromFile(str(self.rom_path))
            self.entries = raw_entries(self.rom, shoe_assets.BASE + "pbs")
            self.models = shoe_assets.models(self.rom)
        except (OSError, ValueError) as exc:
            self.lbl_info.configure(text=f"ROM d'origine illisible : {exc}")
            return
        self._fill_list()

    def _fill_list(self):
        self.listbox.delete(0, "end")
        self.current = None
        if self.rom is None:
            return
        shoes = self.kind.get() == "shoes"
        if shoes:
            self.keys = sorted(self.models)
            for prefix, model in self.keys:
                self.listbox.insert("end", f"Chaussure n°{model}" + (f" · série {prefix}" if prefix else ""))
            self.new_box.pack(fill="x", pady=4)
            self.text_box.pack(fill="x", before=self.btn_edit)
            self.edit_box.configure(text="Modifier cette chaussure du jeu")
        else:
            self.keys = list(range(shoe_assets.glove_count(self.rom)))
            for index in self.keys:
                self.listbox.insert("end", f"Gants n°{index + 1}")
            self.new_box.pack_forget()
            self.text_box.pack_forget()
            self.edit_box.configure(text="Modifier cette palette de gants")
        self.lbl_title.configure(text="Choisis un élément dans la liste.")

    def _select(self):
        selection = self.listbox.curselection()
        if not selection or self.rom is None:
            return
        key = self.keys[selection[0]]
        self.current = key
        if self.kind.get() == "shoes":
            prefix, model = key
            self.original = shoe_assets.get_palette(self.rom, prefix, model)
            self.lbl_title.configure(text=f"Chaussure n°{model}")
            rows = shoe_assets.rows_for_model(self.rom, prefix, model)
            self.linked = item_assets.items_for_row(self.rom, rows)
            labels = [f"{x['name']} (objet n°{x['index']})" for x in self.linked]
            self.cb_item.configure(values=labels)
            self.var_item.set(labels[0] if labels else "")
            self.lbl_info.configure(
                text="Les couleurs modifiées s'appliquent à tous les gabarits (B et S) de ce modèle." +
                     ("" if self.linked else " Aucun objet du jeu n'utilise directement ce modèle : seules les couleurs "
                                             "sont modifiables."))
            self._load_item_text()
        else:
            self.original = shoe_assets.get_glove(self.rom, key)
            self.lbl_title.configure(text=f"Gants n°{key + 1}")
            self.lbl_info.configure(text="Palette de 16 couleurs appliquée aux gants du gardien.")
        self.colors = list(self.original)
        self._redraw()

    def _load_item_text(self):
        item = self._selected_item()
        state = "normal" if item else "disabled"
        self.ent_name.configure(state=state)
        self.txt_desc.configure(state="normal")
        self.txt_desc.delete("1.0", "end")
        if item:
            self.var_name.set(item["name"])
            self.txt_desc.insert("1.0", item["description"])
        else:
            self.var_name.set("")
        self.txt_desc.configure(state=state)

    def _selected_item(self):
        if self.kind.get() != "shoes" or not self.linked:
            return None
        labels = list(self.cb_item.cget("values"))
        position = labels.index(self.var_item.get()) if self.var_item.get() in labels else 0
        return self.linked[position]

    # --- affichage ---------------------------------------------------------------
    def _block(self):
        prefix, model = self.current
        for build in range(3):
            key = shoe_assets.key_of(prefix, build, model)
            if key in self.entries:
                return plain(self.entries[key])
        return None

    def _redraw(self):
        for i, swatch in enumerate(self.swatches):
            swatch.configure(bg=shoe_assets.bgr555_to_rgb(self.colors[i]),
                             activebackground=shoe_assets.bgr555_to_rgb(self.colors[i]))
        image = None
        if self.kind.get() == "shoes" and self.current is not None:
            block = self._block()
            if block is not None:
                image = shoe_assets.texture_image(shoe_assets.write_palette(block, self.colors))
        if image is None:
            image = Image.new("RGBA", (16, 1))
            for x, color in enumerate(self.colors):
                image.putpixel((x, 0), tuple(int(shoe_assets.bgr555_to_rgb(color)[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
            image = image.resize((144, 9), Image.Resampling.NEAREST)
        else:
            image = image.resize((144, 144), Image.Resampling.NEAREST)
        self._photo = ImageTk.PhotoImage(image, master=self.preview)
        self.preview.configure(image=self._photo, width=image.width, height=image.height)
        self._schedule_3d()

    def _schedule_3d(self):
        if self._preview_job is not None:
            try:
                self.after_cancel(self._preview_job)
            except tk.TclError:
                pass
        self._preview_job = self.after(200, self._refresh_3d)

    def _refresh_3d(self):
        self._preview_job = None
        if self.kind.get() != "shoes" or self.current is None:
            if self.viewer is not None:
                self.viewer.clear()
            return
        try:
            catalog = self.app._asset_catalog()
            if self.viewer is None:
                from asset_preview_widget import AssetPreview3D
                self.viewer = AssetPreview3D(self.holder3d, compact=True)
                self.viewer.pack()
            prefix, model = self.current
            for build in range(3):
                key = shoe_assets.key_of(prefix, build, model)
                if key in self.entries:
                    self.viewer.load(shoe_assets.preview_catalog(catalog, prefix, model, self.colors), "pbs", key)
                    break
        except Exception as exc:  # aperçu seulement : ne bloque jamais l'édition
            self.lbl_info.configure(text=f"Aperçu 3D indisponible : {exc}")

    def _pick(self, index):
        if self.current is None:
            return
        chosen = colorchooser.askcolor(color=shoe_assets.bgr555_to_rgb(self.colors[index]), parent=self,
                                       title=f"Couleur {index}")
        if chosen and chosen[1]:
            self.colors[index] = shoe_assets.rgb_to_bgr555(chosen[1])
            self._redraw()

    def _reset(self):
        self.colors = list(self.original)
        self._redraw()

    # --- projet ------------------------------------------------------------------
    def _text_changes(self):
        item = self._selected_item()
        if item is None:
            return {}
        name = self.var_name.get().strip()
        description = self.txt_desc.get("1.0", "end-1c").strip()
        changes = {"item_index": item["index"]}
        if name != item["name"]:
            changes["name"] = name
        if description != item["description"].strip():
            changes["description"] = description
        return changes if len(changes) > 1 else {}

    def _submit(self, item):
        problems = validate(item)
        if problems:
            messagebox.showerror("Équipement", "\n".join(f"• {p}" for p in problems), parent=self)
            return
        item["title"] = title_of(item)
        item["target_desc"] = describe(item)
        self.app._add_equipment_item(item)

    def _add_edit(self):
        if self.current is None:
            messagebox.showinfo("Équipement", "Choisis d'abord un élément dans la liste.", parent=self)
            return
        if self.kind.get() == "shoes":
            prefix, model = self.current
            item = {"kind": "equipment", "action": "shoe_edit", "prefix": prefix, "model": model,
                    "colors": list(self.colors), **self._text_changes()}
        else:
            item = {"kind": "equipment", "action": "glove_edit", "index": self.current, "colors": list(self.colors)}
        self._submit(item)

    def _add_new(self):
        if self.kind.get() != "shoes" or self.current is None:
            messagebox.showinfo("Équipement", "Choisis d'abord la chaussure à copier dans la liste.", parent=self)
            return
        prefix, model = self.current
        template = self._selected_item() or next(
            (x for x in item_assets.read_items(self.rom) if x["category"] == item_assets.SHOE), None)
        if template is None:
            messagebox.showerror("Équipement", "Aucun objet de chaussure modèle trouvé dans le jeu.", parent=self)
            return
        item = {"kind": "equipment", "action": "shoe_new", "prefix": prefix, "model": model,
                "colors": list(self.colors), "template_item": template["index"],
                "name": self.var_new_name.get().strip(), "description": self.txt_new_desc.get("1.0", "end-1c").strip()}
        self._submit(item)

    def load_item(self, item):
        self._ensure_loaded()
        if self.rom is None:
            return
        self.kind.set("gloves" if item["action"] == "glove_edit" else "shoes")
        self._fill_list()
        key = item["index"] if item["action"] == "glove_edit" else (item["prefix"], item["model"])
        if key in self.keys:
            position = self.keys.index(key)
            self.listbox.selection_set(position)
            self.listbox.see(position)
            self._select()
            self.colors = list(item["colors"])
            if item["action"] == "shoe_new":
                self.var_new_name.set(item.get("name", ""))
                self.txt_new_desc.delete("1.0", "end")
                self.txt_new_desc.insert("1.0", item.get("description", ""))
            elif item["action"] == "shoe_edit" and item.get("name") is not None:
                self.var_name.set(item["name"])
            self._redraw()

    def destroy(self):
        if self._preview_job is not None:
            try:
                self.after_cancel(self._preview_job)
            except tk.TclError:
                pass
        super().destroy()
