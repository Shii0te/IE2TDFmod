"""
IE2 Mod Studio v5 — Interface graphique complète avec File d'attente (Queue), Portes, Spawns & Défis

Nouveautés v5 :
  1. Portes, Connexions & Point de Spawn 100% configurables et cliquables dans l'onglet Map 3D :
     - Choisissez à quelle map relier votre nouvelle rue (Hokkaïdo Pic du Nord, Tokyo Place de la gare,
       Rue commerçante, Collège Raimon, ou même relier deux Maps Custom entre elles mr99i04 <-> mr99i05 !).
     - Cliquez directement sur la minimap pour déplacer soit l'Origine (0,0), soit le Point de Spawn d'arrivée
       (rond vert), soit la Zone de Porte de sortie (rectangle orange).
  2. Défis aléatoires de foot (rencontres) activables en 1 clic sur vos Maps 3D personnalisées.
  3. Sélecteur visuel sur Minimap dans l'onglet Joueur pour placer un joueur recrutable sur une Map perso
     sans connaître les coordonnées X / Z par cœur.
  4. File d'attente de projet (Queue) sur le panneau de droite avec vérification des dépendances,
     édition par double-clic et compilation globale en 1 clic à partir de la ROM originale propre.
"""
from __future__ import annotations

import json
import queue
import struct
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any

import ndspy.lz10
import ndspy.rom
import numpy as np
from PIL import Image, ImageTk

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import add_character
import add_map_npc
import fix_test_minimap

BLENDER_DEFAULT = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
ROM_ORIG = ROOT / "rom/original/jeu.nds"
EXTRACTED = ROOT / "rom/extracted/data"

IE2_DECODE_MAP = {
    0xB1: "à",
    0xB3: "â",
    0xB6: "œ",
    0xB8: "ç",
    0xB9: "è",
    0xBA: "é",
    0xBB: "ê",
    0xBC: "ë",
    0xBF: "î",
    0xC0: "ï",
    0xC5: "ô",
    0xC9: "ù",
    0xCB: "û",
    0xD7: "Ç",
}

ELEM_NAMES = {1: "Vent", 2: "Bois", 3: "Feu", 4: "Terre"}
MOVE_CAT_NAMES = {5: "Dribble", 6: "Défense", 7: "Tir", 8: "Gardien", 9: "Talent"}

CUSTOM_MAP_SLOTS = [
    ("mr99i04", 2701, "mr99i04 (A=2701) — Nouvelle Map Custom #1 (Caravane intacte !)"),
    ("mr99i05", 2702, "mr99i05 (A=2702) — Nouvelle Map Custom #2"),
    ("mr99i06", 2703, "mr99i06 (A=2703) — Nouvelle Map Custom #3"),
    ("mr99i07", 2704, "mr99i07 (A=2704) — Nouvelle Map Custom #4"),
    ("mr99i08", 2705, "mr99i08 (A=2705) — Nouvelle Map Custom #5"),
]

# Presets de connexion (map d'entree, id de porte, spawn de retour X/Y/Z quand on ressort de la map custom)
ENTRY_MAP_CONNECTIONS = [
    ("mr10b05", 8, (15.0, 0.0, -29.5), "mr10b05 (Porte 8) — Hokkaïdo : Pic du Nord (Nord de la vallée enneigée)"),
    ("mr02b07", 8, (0.0, 0.0, -32.0), "mr02b07 (Porte 8) — Tokyo : Place de la gare (Sortie Nord)"),
    ("mr02b08", 8, (33.0, 5.0, -15.5), "mr02b08 (Porte 8) — Tokyo : Rue commerçante (Sortie Est)"),
    ("mr07b01", 8, (-23.5, 1.5, -21.7), "mr07b01 (Porte 8) — Collège Raimon : Cour du collège (Portail Ouest)"),
    ("mr08b01", 8, (0.0, 0.0, 23.0), "mr08b01 (Porte 8) — Nara : Parc aux daims (Sortie Sud)"),
    ("mr09b01", 8, (0.0, 1.0, -9.5), "mr09b01 (Porte 8) — Kyôto : Ville (Sortie Nord)"),
    ("mr99i04", 8, (0.0, 0.0, 19.15), "mr99i04 (Porte 8) — Relier à ma Map Custom #1 (mr99i04)"),
    ("mr99i05", 8, (0.0, 0.0, 19.15), "mr99i05 (Porte 8) — Relier à ma Map Custom #2 (mr99i05)"),
    ("mr99i06", 8, (0.0, 0.0, 19.15), "mr99i06 (Porte 8) — Relier à ma Map Custom #3 (mr99i06)"),
]


def decode_ie2_text(raw: bytes) -> str:
    raw = raw.split(b"\0")[0]
    raw = raw.replace(b"\x81i", b"(").replace(b"\x81j", b")")
    out = []
    i = 0
    while i < len(raw):
        b = raw[i]
        if b in IE2_DECODE_MAP:
            out.append(IE2_DECODE_MAP[b])
        elif 0x20 <= b <= 0x7E or b == 0x0A:
            out.append(chr(b))
        elif 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC:
            i += 1
        i += 1
    return "".join(out).strip()


def bgr555_to_rgba_lut(pal_bytes: bytes) -> np.ndarray:
    pal_u16 = struct.unpack_from("<16H", pal_bytes, 0)
    pal = np.zeros((16, 4), dtype=np.uint8)
    for i, c in enumerate(pal_u16):
        r = (c & 31) * 255 // 31
        g = ((c >> 5) & 31) * 255 // 31
        b = ((c >> 10) & 31) * 255 // 31
        pal[i] = (r, g, b, 0 if i == 0 else 255)
    return pal


def decode_face_64(d: bytes) -> Image.Image:
    pal = bgr555_to_rgba_lut(d[0x40:0x60])
    tiles = np.frombuffer(d, dtype=np.uint8, offset=0xE0, count=0x800)
    idx = np.empty(4096, dtype=np.uint8)
    idx[0::2] = tiles & 0x0F
    idx[1::2] = tiles >> 4
    idx = idx.reshape((8, 8, 8, 8)).transpose(0, 2, 1, 3).reshape((64, 64))
    return Image.fromarray(pal[idx], "RGBA")


def decode_spr_frame0(d: bytes, pal_bytes: bytes) -> tuple[Image.Image, int, int]:
    pal = bgr555_to_rgba_lut(pal_bytes)
    tbl_off = 0x20 + struct.unpack_from("<I", d, 0x24)[0]
    f0_off = 0x20 + struct.unpack_from("<I", d, tbl_off + 8)[0]
    w, h = struct.unpack_from("<hh", d, f0_off + 4)
    ox, oy = struct.unpack_from("<hh", d, f0_off + 12)
    tile_base = struct.unpack_from("<I", d, 12)[0]
    tile_rel = struct.unpack_from("<I", d, f0_off + 24)[0]
    t_off = tile_base + tile_rel
    n_bytes = w * h // 2
    raw = np.frombuffer(d, dtype=np.uint8, offset=t_off, count=n_bytes)
    idx = np.empty(w * h, dtype=np.uint8)
    idx[0::2] = raw & 0x0F
    idx[1::2] = raw >> 4
    idx = idx.reshape((h, w))
    return Image.fromarray(pal[idx], "RGBA"), ox, oy


# ---------------------------------------------------------------------------
# Base de donnees du jeu
# ---------------------------------------------------------------------------
class CharacterInfo:
    __slots__ = (
        "index", "pid", "full_name", "short_name", "elem",
        "face_key", "spr_id", "pal_id", "body_id", "body_var", "has_npc_dlg"
    )

    def __init__(
        self, index: int, pid: int, full_name: str, short_name: str, elem: int,
        face_key: int, spr_id: int, pal_id: int, body_id: int, body_var: int, has_npc_dlg: bool
    ):
        self.index = index
        self.pid = pid
        self.full_name = full_name
        self.short_name = short_name
        self.elem = elem
        self.face_key = face_key
        self.spr_id = spr_id
        self.pal_id = pal_id
        self.body_id = body_id
        self.body_var = body_var
        self.has_npc_dlg = has_npc_dlg

    @property
    def elem_label(self) -> str:
        return ELEM_NAMES.get(self.elem, "?")


class GameDatabase:
    def __init__(self):
        self.characters: list[CharacterInfo] = []
        self.locations: list[tuple[int, str]] = []
        self.moves: list[tuple[int, str]] = []
        self.fac_entries: dict[int, tuple[int, int]] = {}
        self.fac_pkb: bytes = b""
        self.pch_entries: dict[int, tuple[int, int]] = {}
        self.pch_pkb: bytes = b""
        self.pcb_entries: dict[int, tuple[int, int]] = {}
        self.pcb_pkb: bytes = b""
        self.pph_map: dict[int, bytes] = {}
        self.ppb_map: dict[int, bytes] = {}
        self._photo_cache: dict[tuple[str, int, int], ImageTk.PhotoImage] = {}
        self._placeholder_cache: dict[int, ImageTk.PhotoImage] = {}
        self.loaded = False

    def load(self):
        if not ROM_ORIG.exists():
            return
        rom = ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
        ub = bytes(rom.getFileByName("data_iz/logic/fr/unitbase.dat"))
        sr = bytes(rom.getFileByName("data_iz/logic/fr/usearch.dat"))
        cmd = bytes(rom.getFileByName("data_iz/logic/fr/command.dat"))
        cstr = bytes(rom.getFileByName("data_iz/logic/fr/command.STR"))
        area_raw = bytes(rom.getFileByName("data_iz/logic/fr/BinderData_AREA.dat"))

        fac_pkh = bytes(rom.getFileByName("data_iz/face2d/fac.pkh"))
        self.fac_pkb = bytes(rom.getFileByName("data_iz/face2d/fac.pkb"))
        fac_n = struct.unpack_from("<H", fac_pkh, 0x16)[0]
        self.fac_entries = {
            struct.unpack_from("<I", fac_pkh, 0x30 + 12 * i)[0]:
            struct.unpack_from("<II", fac_pkh, 0x34 + 12 * i)
            for i in range(fac_n)
        }

        pch_pkh = bytes(rom.getFileByName("data_iz/spr/char/pch.pkh"))
        self.pch_pkb = bytes(rom.getFileByName("data_iz/spr/char/pch.pkb"))
        pch_n = struct.unpack_from("<H", pch_pkh, 0x16)[0]
        self.pch_entries = {
            struct.unpack_from("<I", pch_pkh, 0x30 + 12 * i)[0]:
            struct.unpack_from("<II", pch_pkh, 0x34 + 12 * i)
            for i in range(pch_n)
        }

        pcb_pkh = bytes(rom.getFileByName("data_iz/spr/char/pcb.pkh"))
        self.pcb_pkb = bytes(rom.getFileByName("data_iz/spr/char/pcb.pkb"))
        pcb_n = struct.unpack_from("<H", pcb_pkh, 0x16)[0]
        self.pcb_entries = {
            struct.unpack_from("<I", pcb_pkh, 0x30 + 12 * i)[0]:
            struct.unpack_from("<II", pcb_pkh, 0x34 + 12 * i)
            for i in range(pcb_n)
        }

        pph_pkh = bytes(rom.getFileByName("data_iz/spr/char/pph.pkh"))
        pph_pkb = bytes(rom.getFileByName("data_iz/spr/char/pph.pkb"))
        pph_n = struct.unpack_from("<H", pph_pkh, 0x16)[0]
        self.pph_map = {
            struct.unpack_from("<I", pph_pkh, 0x30 + 4 * i)[0]: pph_pkb[i * 32:(i + 1) * 32]
            for i in range(pph_n)
        }

        ppb_pkh = bytes(rom.getFileByName("data_iz/spr/char/ppb.pkh"))
        ppb_pkb = bytes(rom.getFileByName("data_iz/spr/char/ppb.pkb"))
        ppb_n = struct.unpack_from("<H", ppb_pkh, 0x16)[0]
        self.ppb_map = {
            struct.unpack_from("<I", ppb_pkh, 0x30 + 4 * i)[0]: ppb_pkb[i * 32:(i + 1) * 32]
            for i in range(ppb_n)
        }

        evet_pkh = bytes(rom.getFileByName("data_iz/script/fr/evet.pkh"))
        evet_pkb = bytes(rom.getFileByName("data_iz/script/fr/evet.pkb"))
        evet_n = struct.unpack_from("<H", evet_pkh, 0x16)[0]
        evet_ents = {
            struct.unpack_from("<I", evet_pkh, 0x30 + 12 * i)[0]:
            struct.unpack_from("<II", evet_pkh, 0x34 + 12 * i)
            for i in range(evet_n)
        }

        areas: dict[int, str] = {}
        for i in range(len(area_raw) // 48):
            zid = struct.unpack_from("<H", area_raw, i * 48 + 2)[0]
            zname = decode_ie2_text(area_raw[i * 48 + 4:i * 48 + 24])
            if zid not in areas and zname and zname != "NEW":
                areas[zid] = zname

        self.characters.clear()
        for idx in range(len(ub) // 96):
            r = ub[idx * 96:(idx + 1) * 96]
            pid = struct.unpack_from("<H", r, 0x42)[0]
            if pid == 0:
                continue
            full_n = decode_ie2_text(r[:0x20])
            short_n = decode_ie2_text(r[0x20:0x40])
            if not full_n and not short_n:
                continue
            face_id = struct.unpack_from("<H", r, 0x44)[0]
            face_key = face_id * 100 if (face_id * 100) in self.fac_entries else 0
            spr_id = struct.unpack_from("<H", r, 0x48)[0]
            pal_id = struct.unpack_from("<H", r, 0x4A)[0]
            body_id = r[0x53]
            body_var = r[0x54]
            elem = r[0x5A]
            has_dlg = (26000000 + pid) in evet_ents
            self.characters.append(
                CharacterInfo(
                    idx, pid, full_n or short_n, short_n or full_n, elem,
                    face_key, spr_id, pal_id, body_id, body_var, has_dlg
                )
            )

        self.moves.clear()
        seen_move_ids = set()
        for mid in range(len(cmd) // 28):
            r = cmd[mid * 28:(mid + 1) * 28]
            mtype = r[0]
            if mtype not in MOVE_CAT_NAMES:
                continue
            off32 = struct.unpack_from("<H", r, 20)[0]
            if off32 == 0:
                continue
            name = decode_ie2_text(cstr[off32 * 32:off32 * 32 + 32])
            if not name or mid in seen_move_ids:
                continue
            seen_move_ids.add(mid)
            melem = ELEM_NAMES.get(r[8], "")
            cat = MOVE_CAT_NAMES[mtype]
            tag = f"{cat} {melem}".strip()
            self.moves.append((mid, f"{mid} - {name} [{tag}]"))

        def read_evet_records(key: int):
            off, sz = evet_ents[key]
            d = ndspy.lz10.decompress(evet_pkb[off:off + sz])
            o, out = 4, []
            while o + 8 <= len(d):
                rid, typ, ln, num = struct.unpack_from("<HHHH", d, o)
                txt = decode_ie2_text(d[o + 8:o + ln])
                out.append((typ, num, txt))
                o += ln
            return out

        self.locations.clear()
        if 0x15EF793 in evet_ents:
            ref_sig = [(t, n) for t, n, _ in read_evet_records(0x15EF793) if t == 1]
            seen_places = set()
            for i in range(len(sr) // 56):
                o = i * 56
                pid = struct.unpack_from("<H", sr, o + 0x2A)[0]
                key = struct.unpack_from("<I", sr, o + 0x34)[0]
                if key not in evet_ents:
                    continue
                recs = read_evet_records(key)
                if [(t, n) for t, n, _ in recs if t == 1] != ref_sig:
                    continue
                msg12 = next((s for t, n, s in recs if t == 1 and n == 12), "")
                if "\\n" in msg12:
                    place_desc = msg12.split("\\n", 1)[-1].strip()
                else:
                    hint = next((s for t, n, s in recs if "serait" in s or "trouve" in s), msg12)
                    place_desc = hint.split("\\n", 1)[-1].strip()
                if not place_desc or "attendrai" in place_desc or "difficile" in place_desc:
                    place_desc = "endroit précis indiqué sur la carte"
                zone_id = sr[o + 0x2E]
                zone_name = areas.get(zone_id, f"Région {zone_id}")
                short_n = decode_ie2_text(sr[o:o + 0x10])
                sig_place = (zone_name, place_desc)
                if pid in (898, 979) or sig_place not in seen_places:
                    seen_places.add(sig_place)
                    self.locations.append(
                        (pid, f"📍 {zone_name} — {place_desc} (modèle : {short_n}, ID {pid})")
                    )

        self.loaded = True

    def get_body_sprite_image(self, ch: CharacterInfo) -> Image.Image | None:
        head_key = ch.spr_id * 100 if (ch.spr_id * 100) in self.pch_entries else (
            ch.spr_id * 100 + 50 if (ch.spr_id * 100 + 50) in self.pch_entries else 0
        )
        head_pal = self.pph_map.get(ch.spr_id) or self.pph_map.get(ch.pal_id)
        if not head_key or not head_pal:
            return None
        try:
            off, sz = self.pch_entries[head_key]
            dh = ndspy.lz10.decompress(self.pch_pkb[off:off + sz])
            img_h, hx, hy = decode_spr_frame0(dh, head_pal)

            if img_h.size == (32, 32) and (head_key % 100 == 50 or (ch.body_id * 100) not in self.pcb_entries):
                return img_h

            canvas = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            body_key = ch.body_id * 100 if (ch.body_id * 100) in self.pcb_entries else (
                ch.body_id * 100 + 50 if (ch.body_id * 100 + 50) in self.pcb_entries else 1400
            )
            body_pal = (
                self.ppb_map.get(ch.body_id * 10 + ch.body_var + 1)
                or self.ppb_map.get(ch.body_id)
                or self.ppb_map.get(14)
            )
            if body_key in self.pcb_entries and body_pal:
                boff, bsz = self.pcb_entries[body_key]
                db = ndspy.lz10.decompress(self.pcb_pkb[boff:boff + bsz])
                img_b, bx, by = decode_spr_frame0(db, body_pal)
                canvas.alpha_composite(img_b, (max(0, bx), max(0, by)))

            px = max(0, min(32 - img_h.width, hx if 0 <= hx <= 16 else (32 - img_h.width) // 2))
            py = max(0, min(32 - img_h.height, hy if 0 <= hy <= 16 else 0))
            canvas.alpha_composite(img_h, (px, py))
            return canvas
        except Exception:
            return None

    def get_char_preview(self, ch: CharacterInfo, mode: str = "body", size: int = 56) -> ImageTk.PhotoImage:
        cache_k = (mode, ch.index, size)
        if cache_k in self._photo_cache:
            return self._photo_cache[cache_k]

        img = None
        if mode == "body":
            img = self.get_body_sprite_image(ch)
        if img is None and ch.face_key and ch.face_key in self.fac_entries:
            try:
                off, sz = self.fac_entries[ch.face_key]
                raw = ndspy.lz10.decompress(self.fac_pkb[off:off + sz])
                img = decode_face_64(raw)
            except Exception:
                img = None
        if img is None and mode == "face":
            img = self.get_body_sprite_image(ch)

        if img is not None:
            if img.size != (size, size):
                img = img.resize((size, size), Image.Resampling.NEAREST)
            photo = ImageTk.PhotoImage(img)
            self._photo_cache[cache_k] = photo
            return photo

        if size not in self._placeholder_cache:
            ph = Image.new("RGBA", (size, size), (65, 70, 82, 255))
            self._placeholder_cache[size] = ImageTk.PhotoImage(ph)
        return self._placeholder_cache[size]


# ---------------------------------------------------------------------------
# Fenetre modale : Grille visuelle de selection
# ---------------------------------------------------------------------------
class CharacterGridPicker(tk.Toplevel):
    PAGE_SIZE = 48
    COLS = 6

    def __init__(self, parent: tk.Widget, db: GameDatabase, title: str, default_mode: str, on_select):
        super().__init__(parent)
        self.title(title)
        self.geometry("900x650")
        self.minsize(800, 540)
        self.db = db
        self.on_select = on_select
        self.filtered: list[CharacterInfo] = list(db.characters)
        self.page = 0

        self.transient(parent.winfo_toplevel())
        self.grab_set()

        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="🔍 Rechercher (nom ou ID) :", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.var_search = tk.StringVar()
        self.var_search.trace_add("write", lambda *_: self._apply_filter())
        ent = ttk.Entry(top, textvariable=self.var_search, width=24)
        ent.pack(side="left", padx=6)
        ent.focus_set()

        ttk.Label(top, text="Aperçu visuel :").pack(side="left", padx=(10, 4))
        self.var_mode = tk.StringVar(
            value="🚶 Mini-Corps Map (32×32)" if default_mode == "body" else "🖼️ Portrait Visage (64×64)"
        )
        cb_mode = ttk.Combobox(
            top, textvariable=self.var_mode, state="readonly", width=24,
            values=["🚶 Mini-Corps Map (32×32)", "🖼️ Portrait Visage (64×64)"]
        )
        cb_mode.pack(side="left", padx=4)
        cb_mode.bind("<<ComboboxSelected>>", lambda *_: self._render_page())

        ttk.Label(top, text="Élément :").pack(side="left", padx=(10, 4))
        self.var_elem = tk.StringVar(value="Tous")
        cb_el = ttk.Combobox(
            top, textvariable=self.var_elem, state="readonly", width=9,
            values=["Tous", "Vent", "Bois", "Feu", "Terre"]
        )
        cb_el.pack(side="left")
        cb_el.bind("<<ComboboxSelected>>", lambda *_: self._apply_filter())

        nav = ttk.Frame(self, padding=(10, 0, 10, 6))
        nav.pack(fill="x")
        self.lbl_count = ttk.Label(nav, text="", font=("Segoe UI", 9))
        self.lbl_count.pack(side="left")

        ttk.Button(nav, text="Suivant ▶", command=self._next_page).pack(side="right", padx=2)
        self.lbl_page = ttk.Label(nav, text="Page 1/1", font=("Segoe UI", 9, "bold"))
        self.lbl_page.pack(side="right", padx=8)
        ttk.Button(nav, text="◀ Précédent", command=self._prev_page).pack(side="right", padx=2)

        container = ttk.Frame(self, padding=(10, 0, 10, 10))
        container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(container, bg="#f3f4f6", highlightthickness=0)
        vsb = ttk.Scrollbar(container, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.grid_frame = ttk.Frame(self.canvas)
        self.canvas_win = self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
        self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.bind("<Destroy>", lambda e: self.canvas.unbind_all("<MouseWheel>") if e.widget is self else None)

        self._apply_filter()

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _apply_filter(self):
        q = self.var_search.get().strip().lower()
        el = self.var_elem.get()
        res = []
        for ch in self.db.characters:
            if el != "Tous" and ch.elem_label != el:
                continue
            if q and (
                q not in ch.full_name.lower()
                and q not in ch.short_name.lower()
                and q not in str(ch.pid)
                and q not in str(ch.index)
            ):
                continue
            res.append(ch)
        self.filtered = res
        self.page = 0
        self._render_page()

    def _prev_page(self):
        if self.page > 0:
            self.page -= 1
            self._render_page()

    def _next_page(self):
        max_page = max(0, (len(self.filtered) - 1) // self.PAGE_SIZE)
        if self.page < max_page:
            self.page += 1
            self._render_page()

    def _render_page(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        total = len(self.filtered)
        max_page = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        start = self.page * self.PAGE_SIZE
        subset = self.filtered[start:start + self.PAGE_SIZE]
        mode = "body" if "Mini-Corps" in self.var_mode.get() else "face"

        self.lbl_count.config(text=f"{total} personnages affichés (sur {len(self.db.characters)} dans la ROM)")
        self.lbl_page.config(text=f"Page {self.page + 1} / {max_page}")

        for c in range(self.COLS):
            self.grid_frame.columnconfigure(c, weight=1, uniform="charcol")

        for i, ch in enumerate(subset):
            r, c = divmod(i, self.COLS)
            card = tk.Frame(self.grid_frame, bg="white", bd=1, relief="solid", padx=4, pady=4, cursor="hand2")
            card.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)

            photo = self.db.get_char_preview(ch, mode=mode, size=56)
            lbl_img = tk.Label(card, image=photo, bg="white")
            lbl_img.pack()

            lbl_name = tk.Label(
                card, text=ch.full_name, font=("Segoe UI", 8, "bold"), bg="white", wraplength=115, justify="center"
            )
            lbl_name.pack(pady=(2, 0))

            lbl_meta = tk.Label(
                card, text=f"ID {ch.pid} • {ch.elem_label}", font=("Segoe UI", 7), fg="#555555", bg="white"
            )
            lbl_meta.pack()

            for widget in (card, lbl_img, lbl_name, lbl_meta):
                widget.bind("<Button-1>", lambda e, item=ch: self._pick(item))

        self.canvas.yview_moveto(0)

    def _pick(self, ch: CharacterInfo):
        self.on_select(ch)
        self.destroy()


def find_next_free_character_slot() -> tuple[int, int, int]:
    ub_path = EXTRACTED / "data_iz/logic/fr/unitbase.dat"
    sr_path = EXTRACTED / "data_iz/logic/fr/usearch.dat"
    ub = ub_path.read_bytes()
    sr = sr_path.read_bytes()

    ids = [int.from_bytes(ub[k * 96 + 0x42:k * 96 + 0x44], "little") for k in range(len(ub) // 96)]
    new_index = next((k for k in range(2064, len(ids)) if ids[k] == 0), None)
    if new_index is None:
        new_index = next(k for k, v in enumerate(ids) if v == 0)
    new_id = max(ids) + 1

    usearch_slot = 1086
    for i in range(28, len(sr) // 56):
        name = sr[i * 56:i * 56 + 16].split(b"\0")[0]
        if name.startswith(b"Robot ") or name.startswith(b"Agent ") or name.startswith(b"Garde "):
            usearch_slot = i
            break
    return new_index, new_id, usearch_slot


# ---------------------------------------------------------------------------
# Application Principale Tkinter avec File d'Attente (Queue)
# ---------------------------------------------------------------------------
class ModStudioApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("IE2 Mod Studio v5 — Inazuma Eleven 2 : Tempête de Feu (Maps, Portes, Spawns, Joueurs, PNJ & Queue)")
        self.geometry("1400x900")
        self.minsize(1200, 780)

        self.db = GameDatabase()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.minimap_preview_img = None
        self.npc_map_preview_img = None

        # File d'attente (Queue) des elements a compiler : dicts {"kind": "map"|"player"|"npc", ...}
        self.pending_queue: list[dict[str, Any]] = []
        self.editing_queue_index: int | None = None

        self.selected_app_char = CharacterInfo(912, 979, "Olly Gammy", "Olly", 4, 97900, 466, 979, 13, 0, False)
        self.selected_npc_char = CharacterInfo(1344, 1751, "Agent gare 1", "Agent gare 1", 1, 0, 706, 1751, 45, 0, True)

        self._configure_style()
        self._build_header()
        self._build_main_panes()
        self._after_poll_logs()

        self.log("Chargement des données, portraits 64×64 et mini-corps 32×32 de la ROM originale...")
        threading.Thread(target=self._init_db_thread, daemon=True).start()

    def _configure_style(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Header.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Section.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), padding=(10, 6))
        style.configure("QueueCompile.TButton", font=("Segoe UI", 10, "bold"), padding=(10, 8))
        style.configure("Action.TButton", font=("Segoe UI", 9), padding=(6, 4))

    def _build_header(self):
        hdr = ttk.Frame(self, padding=(14, 8, 14, 6))
        hdr.pack(fill="x")
        left = ttk.Frame(hdr)
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(left, text="⚡ IE2 Mod Studio v5 — Tempête de Feu (Édition Complète)", style="Header.TLabel").pack(anchor="w")

        rom_bar = ttk.Frame(left)
        rom_bar.pack(fill="x", pady=(4, 0))
        ttk.Label(
            rom_bar, text="🎯 ROM de sortie commune :", font=("Segoe UI", 9, "bold")
        ).pack(side="left")
        self.var_target_rom = tk.StringVar(value="rom/build/mod_complet.nds")
        ttk.Entry(rom_bar, textvariable=self.var_target_rom, width=30).pack(side="left", padx=6)
        ttk.Button(
            rom_bar, text="Choisir...", command=lambda: self._browse_rom_file(self.var_target_rom, save=True)
        ).pack(side="left")

        ttk.Label(rom_bar, text="💾 Save (.sav) :", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(12, 0))
        self.var_player_save_out = tk.StringVar(value="saves/test_luca.sav")
        ttk.Entry(rom_bar, textvariable=self.var_player_save_out, width=20).pack(side="left", padx=6)

        ttk.Label(
            rom_bar,
            text="🛡️ Source : rom/original/jeu.nds (toujours intacte)",
            font=("Segoe UI", 8, "bold"),
            foreground="#276749",
        ).pack(side="left", padx=(10, 0))

        right = ttk.Frame(hdr)
        right.pack(side="right")
        ttk.Button(
            right, text="📂 Dossier rom/build", style="Action.TButton",
            command=lambda: self._open_folder(ROOT / "rom/build"),
        ).pack(side="left", padx=4)
        ttk.Button(
            right, text="📂 Dossier saves", style="Action.TButton",
            command=lambda: self._open_folder(ROOT / "saves"),
        ).pack(side="left", padx=4)

    def _build_main_panes(self):
        paned_v = ttk.PanedWindow(self, orient="vertical")
        paned_v.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # Partie haute : Gauche = Onglets de creation / Droite = File d'attente (Queue)
        paned_h = ttk.PanedWindow(paned_v, orient="horizontal")
        paned_v.add(paned_h, weight=5)

        self.notebook = ttk.Notebook(paned_h)
        paned_h.add(self.notebook, weight=3)

        self.tab_player = ttk.Frame(self.notebook, padding=10)
        self.tab_map = ttk.Frame(self.notebook, padding=10)
        self.tab_npc = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(self.tab_player, text=" ⚽ 1. Créer un Joueur ")
        self.notebook.add(self.tab_map, text=" 🗺️ 2. Ajouter une Map 3D (Portes, Spawn & Défis) ")
        self.notebook.add(self.tab_npc, text=" 🚶 3. Placer un PNJ ")

        self._build_tab_player()
        self._build_tab_map()
        self._build_tab_npc()

        # Panneau de droite : File d'attente (Queue)
        self.queue_panel = ttk.LabelFrame(
            paned_h, text="📋 File d'attente du Projet (Queue)", style="Section.TLabelframe", padding=10
        )
        paned_h.add(self.queue_panel, weight=1)
        self._build_queue_panel()

        # Bas : Console
        log_frame = ttk.LabelFrame(paned_v, text="Console d'exécution", style="Section.TLabelframe", padding=6)
        paned_v.add(log_frame, weight=1)

        btn_bar = ttk.Frame(log_frame)
        btn_bar.pack(fill="x", pady=(0, 4))
        self.lbl_status = ttk.Label(btn_bar, text="Prêt.", font=("Segoe UI", 9, "bold"))
        self.lbl_status.pack(side="left")
        ttk.Button(btn_bar, text="Effacer la console", command=self._clear_log).pack(side="right")

        self.txt_log = scrolledtext.ScrolledText(
            log_frame, height=6, font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4", insertbackground="white"
        )
        self.txt_log.pack(fill="both", expand=True)

    # -----------------------------------------------------------------------
    # PANNEAU DROIT : FILE D'ATTENTE (QUEUE)
    # -----------------------------------------------------------------------
    def _build_queue_panel(self):
        ttk.Label(
            self.queue_panel,
            text=(
                "Préparez vos Maps, Joueurs et PNJ ici.\n"
                "• Double-cliquez sur un élément pour le modifier.\n"
                "• Les Maps en attente sont directement utilisables\n"
                "  pour y poser vos PNJ et vos Joueurs !"
            ),
            font=("Segoe UI", 8),
            foreground="#333333",
        ).pack(anchor="w", pady=(0, 6))

        self.lbl_edit_banner = tk.Label(
            self.queue_panel,
            text="",
            bg="#fff3cd",
            fg="#856404",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=4,
        )

        # Treeview de la file d'attente
        tree_frame = ttk.Frame(self.queue_panel)
        tree_frame.pack(fill="both", expand=True, pady=4)

        cols = ("type", "summary", "target")
        self.tree_queue = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse", height=12)
        self.tree_queue.heading("type", text="Type")
        self.tree_queue.heading("summary", text="Élément")
        self.tree_queue.heading("target", text="Destination / Détails")
        self.tree_queue.column("type", width=68, stretch=False)
        self.tree_queue.column("summary", width=135, stretch=True)
        self.tree_queue.column("target", width=155, stretch=True)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree_queue.yview)
        self.tree_queue.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree_queue.pack(side="left", fill="both", expand=True)
        self.tree_queue.bind("<Double-1>", lambda *_: self._on_queue_edit())

        # Boutons de gestion de la file
        btn_row1 = ttk.Frame(self.queue_panel)
        btn_row1.pack(fill="x", pady=(4, 2))
        ttk.Button(
            btn_row1, text="✏️ Modifier / Revoir", style="Action.TButton", command=self._on_queue_edit
        ).pack(side="left", fill="x", expand=True, padx=(0, 2))
        ttk.Button(
            btn_row1, text="🗑️ Supprimer", style="Action.TButton", command=self._on_queue_delete
        ).pack(side="left", fill="x", expand=True, padx=(2, 0))

        btn_row2 = ttk.Frame(self.queue_panel)
        btn_row2.pack(fill="x", pady=2)
        ttk.Button(
            btn_row2, text="💾 Sauver Projet (.json)", style="Action.TButton", command=self._on_queue_save_json
        ).pack(side="left", fill="x", expand=True, padx=(0, 2))
        ttk.Button(
            btn_row2, text="📂 Charger Projet (.json)", style="Action.TButton", command=self._on_queue_load_json
        ).pack(side="left", fill="x", expand=True, padx=(2, 0))

        ttk.Separator(self.queue_panel, orient="horizontal").pack(fill="x", pady=8)

        self.btn_compile_all = ttk.Button(
            self.queue_panel,
            text="🚀 TOUT COMPILER D'UN COUP (0 élément)",
            style="QueueCompile.TButton",
            command=self._on_compile_queue,
        )
        self.btn_compile_all.pack(fill="x", pady=(0, 4))

        ttk.Button(
            self.queue_panel,
            text="🔄 Vider toute la file d'attente",
            style="Action.TButton",
            command=self._on_queue_clear,
        ).pack(fill="x")

    # -----------------------------------------------------------------------
    # ONGLET 1 : CREER UN JOUEUR
    # -----------------------------------------------------------------------
    def _build_tab_player(self):
        cols = ttk.Frame(self.tab_player)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)

        left = ttk.Frame(cols)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        f_id = ttk.LabelFrame(left, text="Identité & Profil", style="Section.TLabelframe", padding=8)
        f_id.pack(fill="x", pady=(0, 6))
        f_id.columnconfigure(1, weight=1)
        f_id.columnconfigure(3, weight=1)

        ttk.Label(f_id, text="Nom complet (max 31) :").grid(row=0, column=0, sticky="w", pady=2)
        self.var_full_name = tk.StringVar(value="Luca Storms")
        ttk.Entry(f_id, textvariable=self.var_full_name).grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(f_id, text="Nom court (max 15) :").grid(row=0, column=2, sticky="w", padx=(8, 0), pady=2)
        self.var_short_name = tk.StringVar(value="Luca")
        ttk.Entry(f_id, textvariable=self.var_short_name).grid(row=0, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(f_id, text="Élément :").grid(row=1, column=0, sticky="w", pady=2)
        self.var_element = tk.StringVar(value="3 - Feu")
        ttk.Combobox(
            f_id, textvariable=self.var_element, state="readonly",
            values=["1 - Vent", "2 - Bois", "3 - Feu", "4 - Terre"]
        ).grid(row=1, column=1, sticky="ew", padx=4, pady=2)

        ttk.Label(f_id, text="Poste :").grid(row=1, column=2, sticky="w", padx=(8, 0), pady=2)
        self.var_position = tk.StringVar(value="MF - Milieu (0x60)")
        ttk.Combobox(
            f_id, textvariable=self.var_position, state="readonly",
            values=[
                "Comme le modèle d'apparence",
                "GK - Gardien (0x20)",
                "DF - Défenseur (0x40)",
                "MF - Milieu (0x60)",
                "FW - Attaquant (0x80)",
            ]
        ).grid(row=1, column=3, sticky="ew", padx=4, pady=2)

        ttk.Label(f_id, text="Description (2 lignes max) :").grid(row=2, column=0, sticky="nw", pady=2)
        self.txt_desc = tk.Text(f_id, height=2, width=40, font=("Segoe UI", 9))
        self.txt_desc.grid(row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=2)
        self.txt_desc.insert("1.0", "Un milieu offensif mysterieux\nvenu du Nord.")

        f_mod = ttk.LabelFrame(
            left, text="Apparence (Portrait + Mini-Corps) & Lieu de Recrutement", style="Section.TLabelframe", padding=8
        )
        f_mod.pack(fill="x", pady=(0, 6))
        f_mod.columnconfigure(1, weight=1)

        app_row = ttk.Frame(f_mod)
        app_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))

        self.lbl_app_portrait = tk.Label(app_row, width=56, height=56, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_app_portrait.pack(side="left", padx=(0, 6))
        self.lbl_app_body = tk.Label(app_row, width=56, height=56, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_app_body.pack(side="left", padx=(0, 10))

        app_info = ttk.Frame(app_row)
        app_info.pack(side="left", fill="x", expand=True)
        self.lbl_app_name = ttk.Label(
            app_info, text="Olly Gammy (ID 979 • Slot 912 • Terre)", font=("Segoe UI", 9, "bold")
        )
        self.lbl_app_name.pack(anchor="w", pady=(0, 4))
        ttk.Button(
            app_info,
            text="🖼️ Choisir dans la Grille Visuelle (Portraits & Mini-Corps)...",
            style="Action.TButton",
            command=self._open_appearance_grid,
        ).pack(anchor="w")

        ttk.Label(f_mod, text="Lieu de rencontre de base (modèle de défi & région) :").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 1)
        )
        self.var_location = tk.StringVar(
            value="📍 Hokkaïdo — dans la vallée enneigée. (modèle : Glen, ID 898)"
        )
        self.cb_location = ttk.Combobox(f_mod, textvariable=self.var_location, state="readonly", height=25)
        self.cb_location.grid(row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=2)

        self.var_recruit_custom_map = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f_mod,
            text="🌟 Faire apparaître ce joueur sur une Map 3D personnalisée (de la file ou de la ROM)",
            variable=self.var_recruit_custom_map,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 2))

        cm_bar = ttk.Frame(f_mod)
        cm_bar.grid(row=4, column=0, columnspan=2, sticky="ew")
        ttk.Label(cm_bar, text="Map perso :").pack(side="left")
        self.var_recruit_map_name = tk.StringVar(value="mr99i04")
        self.cb_recruit_map = ttk.Combobox(
            cm_bar, textvariable=self.var_recruit_map_name, width=9,
            values=[m for m, _, _ in CUSTOM_MAP_SLOTS]
        )
        self.cb_recruit_map.pack(side="left", padx=3)
        ttk.Label(cm_bar, text="X:").pack(side="left")
        self.var_recruit_x = tk.DoubleVar(value=-3.5)
        ttk.Entry(cm_bar, textvariable=self.var_recruit_x, width=5).pack(side="left", padx=2)
        ttk.Label(cm_bar, text="Z:").pack(side="left")
        self.var_recruit_z = tk.DoubleVar(value=10.0)
        ttk.Entry(cm_bar, textvariable=self.var_recruit_z, width=5).pack(side="left", padx=2)
        ttk.Button(
            cm_bar,
            text="🗺️ Choisir sur Minimap...",
            command=self._open_player_minimap_picker,
        ).pack(side="left", padx=4)
        ttk.Label(cm_bar, text="Indice :").pack(side="left", padx=(4, 2))
        self.var_recruit_hint = tk.StringVar(value="dans la nouvelle rue près du Pic du Nord.")
        ttk.Entry(cm_bar, textvariable=self.var_recruit_hint, width=16).pack(side="left", fill="x", expand=True)

        f_stats = ttk.LabelFrame(left, text="Statistiques (Départ / Niveau 99)", style="Section.TLabelframe", padding=6)
        f_stats.pack(fill="x", pady=(0, 6))

        preset_bar = ttk.Frame(f_stats)
        preset_bar.grid(row=0, column=0, columnspan=7, sticky="ew", pady=(0, 4))
        ttk.Label(preset_bar, text="Préréglage :").pack(side="left")
        ttk.Button(preset_bar, text="Milieu Offensif", command=lambda: self._apply_stat_preset("MF")).pack(side="left", padx=3)
        ttk.Button(preset_bar, text="Buteur (FW)", command=lambda: self._apply_stat_preset("FW")).pack(side="left", padx=3)
        ttk.Button(preset_bar, text="Mur Défensif (DF)", command=lambda: self._apply_stat_preset("DF")).pack(side="left", padx=3)
        ttk.Button(preset_bar, text="Gardien (GK)", command=lambda: self._apply_stat_preset("GK")).pack(side="left", padx=3)

        defaults = {
            "PE": (50, 190, 1),
            "PT": (55, 150, 1),
            "Frappe": (13, 72, 1),
            "Puissance": (12, 60, 2),
            "Defense": (9, 48, 4),
            "Precision": (15, 74, 2),
            "Vitesse": (14, 70, 1),
            "Hargne": (12, 64, 1),
            "Endurance": (12, 62, 2),
        }
        self.stat_vars: dict[str, tuple[tk.IntVar, tk.IntVar, tk.IntVar]] = {}
        stat_names = ["PE", "PT"] + add_character.STAT_ORDER
        for idx, sname in enumerate(stat_names):
            r_idx = 1 + (idx // 3)
            c_base = (idx % 3) * 2
            d_start, d_max, d_curve = defaults[sname]
            v_start = tk.IntVar(value=d_start)
            v_max = tk.IntVar(value=d_max)
            v_curve = tk.IntVar(value=d_curve)
            self.stat_vars[sname] = (v_start, v_max, v_curve)

            cell = ttk.Frame(f_stats)
            cell.grid(row=r_idx, column=c_base, sticky="w", padx=6, pady=1)
            ttk.Label(cell, text=f"{sname:9s}", width=9).pack(side="left")
            ttk.Spinbox(cell, from_=1, to=999, textvariable=v_start, width=4).pack(side="left", padx=1)
            ttk.Label(cell, text="/").pack(side="left")
            ttk.Spinbox(cell, from_=1, to=999, textvariable=v_max, width=4).pack(side="left", padx=1)

        f_moves = ttk.LabelFrame(
            left, text="4 Techniques Spéciales & Niveau d'apprentissage", style="Section.TLabelframe", padding=6
        )
        f_moves.pack(fill="x")
        f_moves.columnconfigure(1, weight=1)

        ttk.Label(f_moves, text="Filtrer techniques :").grid(row=0, column=0, sticky="w", pady=1)
        self.var_move_filter = tk.StringVar()
        self.var_move_filter.trace_add("write", lambda *_: self._filter_moves())
        ttk.Entry(f_moves, textvariable=self.var_move_filter).grid(row=0, column=1, columnspan=2, sticky="ew", padx=4, pady=1)

        default_moves = [
            ("107 - Charge enflammée [Dribble Feu]", 1),
            ("385 - Tacle incendiaire [Défense Feu]", 1),
            ("143 - Tornade de feu [Tir Feu]", 9),
            ("323 - Course tempête [Dribble Feu]", 9),
        ]
        self.move_cbs: list[ttk.Combobox] = []
        self.move_vars: list[tuple[tk.StringVar, tk.IntVar]] = []
        for i, (m_str, m_lvl) in enumerate(default_moves):
            ttk.Label(f_moves, text=f"Technique {i + 1} :").grid(row=i + 1, column=0, sticky="w", pady=1)
            v_m = tk.StringVar(value=m_str)
            v_l = tk.IntVar(value=m_lvl)
            cb = ttk.Combobox(f_moves, textvariable=v_m, state="readonly", height=25)
            cb.grid(row=i + 1, column=1, sticky="ew", padx=4, pady=1)
            sp = ttk.Spinbox(f_moves, from_=1, to=99, textvariable=v_l, width=5)
            sp.grid(row=i + 1, column=2, sticky="e", padx=4, pady=1)
            self.move_cbs.append(cb)
            self.move_vars.append((v_m, v_l))

        right = ttk.Frame(cols)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        f_dlg = ttk.LabelFrame(
            right,
            text="Répliques du Recrutement (max 44 caract./ligne, max 3 lignes, accents OK)",
            style="Section.TLabelframe",
            padding=8,
        )
        f_dlg.pack(fill="both", expand=True, pady=(0, 8))
        f_dlg.columnconfigure(1, weight=1)

        labels_dlg = {
            4: "4. 1re rencontre :",
            5: "5. Propose défi :",
            6: "6. Défi accepté :",
            7: "7. Défi refusé :",
            8: "8. Retour le voir :",
            9: "9. Relance défi :",
            10: "10. Défi gagné :",
            11: "11. Défi perdu :",
        }
        self.dlg_widgets: dict[int, tk.Text] = {}
        for row_idx, (msg_num, lbl_text) in enumerate(labels_dlg.items()):
            ttk.Label(f_dlg, text=lbl_text).grid(row=row_idx, column=0, sticky="nw", pady=2)
            t = tk.Text(f_dlg, height=2, width=38, font=("Consolas", 9))
            t.grid(row=row_idx, column=1, sticky="ew", padx=4, pady=2)
            t.insert("1.0", add_character.NEW_TEXTS[msg_num])
            self.dlg_widgets[msg_num] = t

        f_act = ttk.LabelFrame(right, text="Validation du Joueur", style="Section.TLabelframe", padding=8)
        f_act.pack(fill="x")

        self.btn_queue_player = ttk.Button(
            f_act,
            text="➕ Ajouter ce Joueur à la File d'attente (Queue)",
            style="Accent.TButton",
            command=self._on_queue_add_player,
        )
        self.btn_queue_player.pack(fill="x", pady=(0, 4))

        sub_btns = ttk.Frame(f_act)
        sub_btns.pack(fill="x")
        ttk.Button(
            sub_btns,
            text="⚡ Injecter directement maintenant",
            style="Action.TButton",
            command=self._on_direct_inject_player,
        ).pack(side="left", fill="x", expand=True, padx=(0, 2))
        ttk.Button(
            sub_btns,
            text="🔄 Restaurer joueurs d'origine",
            style="Action.TButton",
            command=self._on_restore_players,
        ).pack(side="right", padx=(2, 0))

    # -----------------------------------------------------------------------
    # ONGLET 2 : AJOUTER UNE MAP 3D (AVEC PORTES, SPAWN & DEFIS)
    # -----------------------------------------------------------------------
    def _build_tab_map(self):
        cols = ttk.Frame(self.tab_map)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=3)
        cols.columnconfigure(1, weight=2)

        left = ttk.Frame(cols)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        f_src = ttk.LabelFrame(left, text="1. Modèle 3D de la Map (Blender ou Scène extraite)", style="Section.TLabelframe", padding=6)
        f_src.pack(fill="x", pady=(0, 4))
        f_src.columnconfigure(1, weight=1)

        self.var_use_blend = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f_src,
            text="Extraire automatiquement depuis un fichier .blend (via Blender 5.2)",
            variable=self.var_use_blend,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 2))

        ttk.Label(f_src, text="Fichier .blend :").grid(row=1, column=0, sticky="w", pady=1)
        self.var_blend_file = tk.StringVar(value=str(ROOT / "rom/export/ma_map.blend"))
        ttk.Entry(f_src, textvariable=self.var_blend_file).grid(row=1, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_blend).grid(row=1, column=2, pady=1)

        ttk.Label(f_src, text="Exécutable Blender :").grid(row=2, column=0, sticky="w", pady=1)
        self.var_blender_exe = tk.StringVar(value=str(BLENDER_DEFAULT))
        ttk.Entry(f_src, textvariable=self.var_blender_exe).grid(row=2, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_blender_exe).grid(row=2, column=2, pady=1)

        ttk.Label(f_src, text="Dossier Scène (scene.json) :").grid(row=3, column=0, sticky="w", pady=1)
        self.var_scene_dir = tk.StringVar(value="rom/export/ma_map_blender")
        ttk.Entry(f_src, textvariable=self.var_scene_dir).grid(row=3, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_scene_dir).grid(row=3, column=2, pady=1)

        f_cal = ttk.LabelFrame(left, text="2. Minimap (PNG 256×192) & Calibration de l'Échelle", style="Section.TLabelframe", padding=6)
        f_cal.pack(fill="x", pady=(0, 4))
        f_cal.columnconfigure(1, weight=1)

        ttk.Label(f_cal, text="Image Minimap (.png) :").grid(row=0, column=0, sticky="w", pady=1)
        self.var_minimap_png = tk.StringVar(value="rom/export/ma_minimap.png")
        self.var_minimap_png.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        ttk.Entry(f_cal, textvariable=self.var_minimap_png).grid(row=0, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_cal, text="Parcourir...", command=self._browse_minimap_png).grid(row=0, column=2, pady=1)

        grid_cal = ttk.Frame(f_cal)
        grid_cal.grid(row=1, column=0, columnspan=3, sticky="ew", pady=2)

        ttk.Label(grid_cal, text="Origine X (px) :").grid(row=0, column=0, sticky="w", padx=4, pady=1)
        self.var_orig_x = tk.IntVar(value=128)
        ttk.Spinbox(grid_cal, from_=-512, to=512, textvariable=self.var_orig_x, width=7).grid(row=0, column=1, padx=4, pady=1)

        ttk.Label(grid_cal, text="Origine Y (px) :").grid(row=0, column=2, sticky="w", padx=12, pady=1)
        self.var_orig_y = tk.IntVar(value=136)
        ttk.Spinbox(grid_cal, from_=-512, to=512, textvariable=self.var_orig_y, width=7).grid(row=0, column=3, padx=4, pady=1)

        ttk.Label(grid_cal, text="Échelle X (px/u) :").grid(row=1, column=0, sticky="w", padx=4, pady=1)
        self.var_scale_x = tk.DoubleVar(value=4.0)
        ttk.Entry(grid_cal, textvariable=self.var_scale_x, width=9).grid(row=1, column=1, padx=4, pady=1)

        ttk.Label(grid_cal, text="Échelle Z (px/u) :").grid(row=1, column=2, sticky="w", padx=12, pady=1)
        self.var_scale_z = tk.DoubleVar(value=5.333333)
        ttk.Entry(grid_cal, textvariable=self.var_scale_z, width=9).grid(row=1, column=3, padx=4, pady=1)

        info_box = tk.Frame(f_cal, bg="#eef4ff", bd=1, relief="solid", padx=6, pady=4)
        info_box.grid(row=2, column=0, columnspan=3, sticky="ew", pady=2)
        tk.Label(
            info_box,
            bg="#eef4ff",
            fg="#1a365d",
            justify="left",
            font=("Segoe UI", 8),
            text=(
                "📐 Origine (px) vs Point de Spawn :\n"
                "• L'Origine (X=128, Y=136) sert uniquement à aligner le centre (0,0) de Blender sur l'image 256×192 de la minimap :\n"
                "  Pixel_X = Origine_X + X_3D × Échelle_X     |     Pixel_Y = Origine_Y + Z_3D × Échelle_Z\n"
                "• Le Point de Spawn (où Mark apparaît en entrant) et la Porte de Sortie se règlent juste en dessous (Section 3) !"
            ),
        ).pack(anchor="w")

        # Section 3 : Portes, Connexions & Point de Spawn
        f_doors = ttk.LabelFrame(
            left,
            text="3. Portes, Entrée/Sortie & Point de Spawn (Cliquez sur la Minimap à droite !)",
            style="Section.TLabelframe",
            padding=6,
        )
        f_doors.pack(fill="x", pady=(0, 4))
        f_doors.columnconfigure(1, weight=1)

        ttk.Label(f_doors, text="🔗 Relier à la Map (Entrée/Sortie) :").grid(row=0, column=0, sticky="w", pady=2)
        self.var_entry_connection = tk.StringVar(value=ENTRY_MAP_CONNECTIONS[0][3])
        ttk.Combobox(
            f_doors,
            textvariable=self.var_entry_connection,
            state="readonly",
            values=[label for _, _, _, label in ENTRY_MAP_CONNECTIONS],
        ).grid(row=0, column=1, sticky="ew", padx=4, pady=2)

        sp_bar = ttk.Frame(f_doors)
        sp_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=2)
        ttk.Label(sp_bar, text="🟢 Spawn d'arrivée dans ta map — X :", font=("Segoe UI", 8, "bold")).pack(side="left")
        self.var_map_spawn_x = tk.DoubleVar(value=-0.03)
        ttk.Entry(sp_bar, textvariable=self.var_map_spawn_x, width=6).pack(side="left", padx=3)
        ttk.Label(sp_bar, text="Z :").pack(side="left")
        self.var_map_spawn_z = tk.DoubleVar(value=19.15)
        ttk.Entry(sp_bar, textvariable=self.var_map_spawn_z, width=6).pack(side="left", padx=3)

        ttk.Label(sp_bar, text="   🚪 Porte de sortie — X :", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(8, 0))
        self.var_map_door_x = tk.DoubleVar(value=0.0)
        ttk.Entry(sp_bar, textvariable=self.var_map_door_x, width=6).pack(side="left", padx=3)
        ttk.Label(sp_bar, text="Z :").pack(side="left")
        self.var_map_door_z = tk.DoubleVar(value=22.5)
        ttk.Entry(sp_bar, textvariable=self.var_map_door_z, width=6).pack(side="left", padx=3)
        ttk.Label(sp_bar, text="Largeur :").pack(side="left")
        self.var_map_door_lx = tk.DoubleVar(value=24.0)
        ttk.Entry(sp_bar, textvariable=self.var_map_door_lx, width=5).pack(side="left", padx=3)

        # Section 4 : Slot, Nom et Defis aleatoires
        f_out = ttk.LabelFrame(
            left,
            text="4. Emplacement de la Nouvelle Map & Défis Aléatoires",
            style="Section.TLabelframe",
            padding=6,
        )
        f_out.pack(fill="x")
        f_out.columnconfigure(1, weight=1)

        ttk.Label(f_out, text="Slot de Nouvelle Map :").grid(row=0, column=0, sticky="w", pady=1)
        self.var_custom_map_slot = tk.StringVar(value=CUSTOM_MAP_SLOTS[0][2])
        ttk.Combobox(
            f_out, textvariable=self.var_custom_map_slot, state="readonly",
            values=[label for _, _, label in CUSTOM_MAP_SLOTS]
        ).grid(row=0, column=1, sticky="ew", padx=4, pady=1)

        row_title_enc = ttk.Frame(f_out)
        row_title_enc.grid(row=1, column=0, columnspan=2, sticky="ew", pady=2)
        ttk.Label(row_title_enc, text="Nom affiché de la zone :").pack(side="left")
        self.var_map_title = tk.StringVar(value="Nouvelle rue")
        ttk.Entry(row_title_enc, textvariable=self.var_map_title, width=18).pack(side="left", padx=6)

        self.var_enable_encounters = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            row_title_enc,
            text="⚽ Activer les défis de foot aléatoires dans cette map",
            variable=self.var_enable_encounters,
        ).pack(side="left", padx=8)

        self.btn_queue_map = ttk.Button(
            f_out,
            text="➕ Ajouter cette Map 3D à la File d'attente (Queue)",
            style="Accent.TButton",
            command=self._on_queue_add_map,
        )
        self.btn_queue_map.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 2))

        right = ttk.Frame(cols)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        f_prev = ttk.LabelFrame(
            right, text="Aperçu Interactif de la Minimap (Cliquez pour placer !)", style="Section.TLabelframe", padding=8
        )
        f_prev.pack(fill="both", expand=True)

        mode_frame = ttk.Frame(f_prev)
        mode_frame.pack(fill="x", pady=(0, 4))
        ttk.Label(mode_frame, text="🖱️ Clic sur la carte déplace :", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.var_map_click_mode = tk.StringVar(value="spawn")
        rb_row = ttk.Frame(mode_frame)
        rb_row.pack(fill="x", pady=2)
        ttk.Radiobutton(
            rb_row, text="🟢 Point de Spawn", value="spawn", variable=self.var_map_click_mode
        ).pack(side="left", padx=(0, 6))
        ttk.Radiobutton(
            rb_row, text="🚪 Porte de Sortie", value="door", variable=self.var_map_click_mode
        ).pack(side="left", padx=(0, 6))
        ttk.Radiobutton(
            rb_row, text="🎯 Origine (0,0)", value="origin", variable=self.var_map_click_mode
        ).pack(side="left")

        self.canvas_minimap = tk.Canvas(f_prev, width=256, height=192, bg="#252526", highlightthickness=1, cursor="crosshair")
        self.canvas_minimap.pack(pady=6)
        self.canvas_minimap.bind("<Button-1>", self._on_click_tab2_minimap)
        self.canvas_minimap.bind("<B1-Motion>", self._on_click_tab2_minimap)

        ttk.Label(
            f_prev,
            text=(
                "Légende visuelle sur la Minimap :\n"
                "• ➕ Croix rouge : Origine Blender (X=0, Z=0).\n"
                "• 🟢 Rond vert : Point de Spawn (où Mark apparaît quand il entre).\n"
                "• 🟧 Rectangle orange : Zone de la Porte de sortie (retour).\n"
                "• Astuce : place le Rond vert (Spawn) légèrement devant le\n"
                "  Rectangle orange (Porte) pour ne pas ressortir aussitôt !"
            ),
            justify="left",
            font=("Segoe UI", 8),
        ).pack(anchor="w", padx=4, pady=4)

        for v in (
            self.var_orig_x, self.var_orig_y, self.var_scale_x, self.var_scale_z,
            self.var_map_spawn_x, self.var_map_spawn_z, self.var_map_door_x, self.var_map_door_z, self.var_map_door_lx
        ):
            v.trace_add("write", lambda *_: self._refresh_all_map_canvases())


    # -----------------------------------------------------------------------
    # ONGLET 3 : PLACER DES PNJ (SANS CHAMP D'INSTANCE CONFUS + GESTION QUEUE)
    # -----------------------------------------------------------------------
    def _build_tab_npc(self):
        frame = ttk.Frame(self.tab_npc)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)

        left = ttk.LabelFrame(
            frame,
            text="1. Choisissez la Map cible & Cliquez sur la Minimap pour placer le PNJ",
            style="Section.TLabelframe",
            padding=10,
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        map_sel_row = ttk.Frame(left)
        map_sel_row.pack(fill="x", pady=(0, 6))
        ttk.Label(map_sel_row, text="🗺️ Map où placer le PNJ :", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.var_npc_target_map = tk.StringVar(value="mr99i04")
        self.cb_npc_map = ttk.Combobox(
            map_sel_row, textvariable=self.var_npc_target_map, state="readonly", width=18,
            values=[m for m, _, _ in CUSTOM_MAP_SLOTS] + ["mr99i03"]
        )
        self.cb_npc_map.pack(side="left", padx=6)
        self.cb_npc_map.bind("<<ComboboxSelected>>", lambda *_: self._refresh_existing_npcs())

        self.lbl_map_queue_status = ttk.Label(map_sel_row, text="", font=("Segoe UI", 8, "bold"), foreground="#2b6cb0")
        self.lbl_map_queue_status.pack(side="left")

        self.canvas_npc_map = tk.Canvas(left, width=256, height=192, bg="#252526", highlightthickness=1, cursor="crosshair")
        self.canvas_npc_map.pack(pady=4)
        self.canvas_npc_map.bind("<Button-1>", self._on_click_npc_minimap)
        self.canvas_npc_map.bind("<B1-Motion>", self._on_click_npc_minimap)

        ttk.Label(
            left,
            text="🖱️ Cliquez sur la carte : Or = position actuelle | Vert = en attente (Queue) | Bleu = déjà dans la ROM",
            font=("Segoe UI", 8, "bold"),
        ).pack(pady=(0, 6))

        coord_bar = ttk.Frame(left)
        coord_bar.pack(fill="x", pady=4)
        ttk.Label(coord_bar, text="X (Gauche/Droite) :").grid(row=0, column=0, sticky="w")
        self.var_npc_x = tk.DoubleVar(value=3.5)
        ttk.Entry(coord_bar, textvariable=self.var_npc_x, width=8).grid(row=0, column=1, padx=4)

        ttk.Label(coord_bar, text="Y (Hauteur sol) :").grid(row=0, column=2, sticky="w", padx=(8, 0))
        self.var_npc_y = tk.DoubleVar(value=0.0)
        ttk.Entry(coord_bar, textvariable=self.var_npc_y, width=6).grid(row=0, column=3, padx=4)

        ttk.Label(coord_bar, text="Z (Nord/Sud) :").grid(row=0, column=4, sticky="w", padx=(8, 0))
        self.var_npc_z = tk.DoubleVar(value=10.0)
        ttk.Entry(coord_bar, textvariable=self.var_npc_z, width=8).grid(row=0, column=5, padx=4)

        dir_bar = ttk.Frame(left)
        dir_bar.pack(fill="x", pady=4)
        ttk.Label(dir_bar, text="Orientation (degrés) :").pack(side="left")
        self.var_npc_dir = tk.DoubleVar(value=180.0)
        ttk.Combobox(
            dir_bar, textvariable=self.var_npc_dir, width=8, values=["0.0", "90.0", "180.0", "270.0"]
        ).pack(side="left", padx=6)
        ttk.Label(dir_bar, text="(0°=Nord, 90°=Est, 180°=Sud, 270°=Ouest)", font=("Segoe UI", 8)).pack(side="left")

        ttk.Label(left, text="Occupants de cette map (ROM + File d'attente, max 9 PNJ) :", font=("Segoe UI", 9, "bold")).pack(
            anchor="w", pady=(8, 2)
        )
        list_row = ttk.Frame(left)
        list_row.pack(fill="both", expand=True)
        self.lst_existing_npcs = tk.Listbox(list_row, height=4, font=("Consolas", 8))
        self.lst_existing_npcs.pack(side="left", fill="both", expand=True)
        ttk.Button(list_row, text="🔄", width=3, command=self._refresh_existing_npcs).pack(side="right", padx=(4, 0), anchor="n")

        self.var_npc_x.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        self.var_npc_z.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        self.var_npc_dir.trace_add("write", lambda *_: self._refresh_all_map_canvases())

        # Colonne droite : Choix visuel du PNJ + Dialogue + Ajout a la file
        right = ttk.LabelFrame(
            frame, text="2. Choix du PNJ (Mini-Corps Map 32×32) & Dialogue", style="Section.TLabelframe", padding=10
        )
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.columnconfigure(0, weight=1)

        npc_pick_row = ttk.Frame(right)
        npc_pick_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.lbl_npc_body = tk.Label(npc_pick_row, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_npc_body.pack(side="left", padx=(0, 6))
        self.lbl_npc_portrait = tk.Label(npc_pick_row, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_npc_portrait.pack(side="left", padx=(0, 10))

        npc_info = ttk.Frame(npc_pick_row)
        npc_info.pack(side="left", fill="x", expand=True)
        ttk.Label(npc_info, text="Mini-Corps In-Game & Portrait sélectionnés :", font=("Segoe UI", 8)).pack(anchor="w")
        self.lbl_npc_name = ttk.Label(
            npc_info, text="Agent gare 1 (ID 1751 • Sprite 706)", font=("Segoe UI", 10, "bold")
        )
        self.lbl_npc_name.pack(anchor="w", pady=(0, 4))
        ttk.Button(
            npc_info,
            text="🚶 Choisir le PNJ dans la Grille des Mini-Corps (Sprites Map)...",
            style="Action.TButton",
            command=self._open_npc_grid,
        ).pack(anchor="w")

        self.var_npc_use_dlg = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            right,
            text="Donner un dialogue personnalisé à ce PNJ (décochez pour garder son texte d'origine)",
            variable=self.var_npc_use_dlg,
        ).grid(row=1, column=0, sticky="w", pady=(6, 4))

        ttk.Label(right, text="Texte du PNJ (max 3 lignes, max 44 caractères/ligne, accents français OK) :").grid(
            row=2, column=0, sticky="w", pady=2
        )
        self.txt_npc_dlg = tk.Text(right, height=4, width=42, font=("Consolas", 10))
        self.txt_npc_dlg.grid(row=3, column=0, sticky="ew", pady=4)
        self.txt_npc_dlg.insert("1.0", "Bienvenue dans la rue d'Inazuma !\nLa gare est ouverte.")

        ttk.Label(
            right,
            text=(
                "💡 Numéro d'instance géré automatiquement :\n"
                "Même si tu places 3 fois le même modèle de PNJ (ex. trois Agents de gare) avec 3 textes\n"
                "différents, l'application leur attribue automatiquement un numéro d'instance unique (1, 2, 3...) !"
            ),
            font=("Segoe UI", 8),
            foreground="#555555",
        ).grid(row=4, column=0, sticky="w", pady=6)

        self.var_npc_replace_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            right,
            text="Effacer les anciens PNJ déjà enregistrés dans la ROM sur cette map avant d'ajouter",
            variable=self.var_npc_replace_all,
        ).grid(row=5, column=0, sticky="w", pady=4)

        self.btn_queue_npc = ttk.Button(
            right,
            text="➕ Ajouter ce PNJ à la File d'attente (Queue)",
            style="Accent.TButton",
            command=self._on_queue_add_npc,
        )
        self.btn_queue_npc.grid(row=6, column=0, sticky="ew", pady=(10, 4))

        self._refresh_all_map_canvases()

    # -----------------------------------------------------------------------
    # GESTION DE LA FILE D'ATTENTE (AJOUT, EDITION, SUPPRESSION, DEPENDANCES)
    # -----------------------------------------------------------------------
    def _set_editing_mode(self, idx: int | None):
        self.editing_queue_index = idx
        if idx is None:
            self.lbl_edit_banner.pack_forget()
            self.btn_queue_player.configure(text="➕ Ajouter ce Joueur à la File d'attente (Queue)")
            self.btn_queue_map.configure(text="➕ Ajouter cette Map 3D à la File d'attente (Queue)")
            self.btn_queue_npc.configure(text="➕ Ajouter ce PNJ à la File d'attente (Queue)")
        else:
            item = self.pending_queue[idx]
            self.lbl_edit_banner.configure(text=f"✏️ Mode Édition : modification de #{idx + 1} ({item['title']})")
            self.lbl_edit_banner.pack(fill="x", pady=(0, 4), before=self.tree_queue.master)
            self.btn_queue_player.configure(text=f"💾 Enregistrer les modifications du Joueur (#{idx + 1})")
            self.btn_queue_map.configure(text=f"💾 Enregistrer les modifications de la Map (#{idx + 1})")
            self.btn_queue_npc.configure(text=f"💾 Enregistrer les modifications du PNJ (#{idx + 1})")

    def _refresh_queue_ui(self):
        for row in self.tree_queue.get_children():
            self.tree_queue.delete(row)

        type_icons = {"map": "🗺️ Map", "player": "⚽ Joueur", "npc": "🚶 PNJ"}
        for idx, item in enumerate(self.pending_queue):
            kind = item["kind"]
            t_lbl = type_icons.get(kind, kind)
            self.tree_queue.insert("", "end", iid=str(idx), values=(t_lbl, item["title"], item["target_desc"]))

        n = len(self.pending_queue)
        self.btn_compile_all.configure(
            text=f"🚀 TOUT COMPILER D'UN COUP ({n} élément{'s' if n > 1 else ''})"
        )
        self._refresh_existing_npcs()

    def _get_queued_map_item(self, map_name: str) -> dict[str, Any] | None:
        for item in reversed(self.pending_queue):
            if item["kind"] == "map" and item["dest_map"] == map_name:
                return item
        return None

    def _collect_player_form(self) -> dict[str, Any]:
        full_name = self.var_full_name.get().strip()
        short_name = self.var_short_name.get().strip()
        desc = self.txt_desc.get("1.0", "end-1c").strip()
        if not full_name or not short_name:
            raise ValueError("Le nom complet et le nom court sont obligatoires.")
        full_name.encode("ascii")
        short_name.encode("ascii")
        desc.encode("ascii")
        if len(full_name) >= 32:
            raise ValueError("Nom complet trop long (max 31 caractères ASCII).")
        if len(short_name) >= 16:
            raise ValueError("Nom court trop long (max 15 caractères ASCII).")

        elem = int(self.var_element.get().split("-")[0].strip())
        pos_str = self.var_position.get()
        pos_byte = None
        for code, val in (("0x20", 0x20), ("0x40", 0x40), ("0x60", 0x60), ("0x80", 0x80)):
            if code in pos_str:
                pos_byte = val

        app_idx = self.selected_app_char.index
        loc_str = self.var_location.get()
        scene_id = int(loc_str.rsplit("ID ", 1)[-1].rstrip(")"))

        pe = [v.get() for v in self.stat_vars["PE"]]
        pt = [v.get() for v in self.stat_vars["PT"]]
        stats = {k: [v.get() for v in self.stat_vars[k]] for k in add_character.STAT_ORDER}

        moves = []
        for v_m, v_l in self.move_vars:
            mid = int(v_m.get().split("-")[0].strip())
            moves.append([mid, int(v_l.get()), v_m.get()])
        moves.sort(key=lambda x: x[1])

        texts = {}
        for num, w in self.dlg_widgets.items():
            txt = w.get("1.0", "end-1c").strip()
            for line in txt.split("\n"):
                if len(line) > 44:
                    raise ValueError(f"Réplique {num} : ligne > 44 caractères ({len(line)}) :\n{line}")
            if txt.count("\n") > 2:
                raise ValueError(f"Réplique {num} : plus de 3 lignes.")
            add_character.encode_game_text(txt)
            texts[str(num)] = txt

        use_custom_map = self.var_recruit_custom_map.get()
        custom_map_name = self.var_recruit_map_name.get().strip()
        rx = float(self.var_recruit_x.get())
        rz = float(self.var_recruit_z.get())
        rhint = self.var_recruit_hint.get().strip()
        if use_custom_map:
            add_character.encode_game_text(rhint)
            target_desc = f"Map perso {custom_map_name} (X={rx}, Z={rz})"
        else:
            target_desc = loc_str.split("—")[0].replace("📍", "").strip()

        return {
            "kind": "player",
            "title": f"{full_name} ({short_name})",
            "target_desc": target_desc,
            "full_name": full_name,
            "short_name": short_name,
            "desc": desc,
            "elem": elem,
            "elem_str": self.var_element.get(),
            "pos_str": pos_str,
            "pos_byte": pos_byte,
            "app_idx": app_idx,
            "loc_str": loc_str,
            "scene_id": scene_id,
            "pe": pe,
            "pt": pt,
            "stats": stats,
            "moves": moves,
            "texts": texts,
            "use_custom_map": use_custom_map,
            "custom_map": custom_map_name if use_custom_map else None,
            "rx": rx,
            "rz": rz,
            "rhint": rhint,
        }

    def _on_queue_add_player(self):
        try:
            item = self._collect_player_form()
        except Exception as e:
            messagebox.showerror("Validation du joueur", str(e))
            return

        if self.editing_queue_index is not None and self.pending_queue[self.editing_queue_index]["kind"] == "player":
            self.pending_queue[self.editing_queue_index] = item
            self.log(f"✏️ Joueur '{item['title']}' mis à jour dans la file d'attente.")
            self._set_editing_mode(None)
        else:
            self.pending_queue.append(item)
            self.log(f"➕ Joueur '{item['title']}' ajouté à la file d'attente ({item['target_desc']}).")
        self._refresh_queue_ui()

    def _on_queue_add_map(self):
        scene_dir = self.var_scene_dir.get().strip()
        minimap_png = self.var_minimap_png.get().strip()
        use_blend = self.var_use_blend.get()
        blend_file = self.var_blend_file.get().strip()
        blender_exe = self.var_blender_exe.get().strip()

        if use_blend:
            if not Path(blend_file).exists():
                messagebox.showerror("Fichier .blend", f"Fichier .blend introuvable :\n{blend_file}")
                return
        else:
            if not (ROOT / scene_dir / "scene.json").exists() and not (Path(scene_dir) / "scene.json").exists():
                messagebox.showerror("Scène 3D", f"scene.json introuvable dans :\n{scene_dir}")
                return

        slot_label = self.var_custom_map_slot.get()
        dest_map, dest_a, _ = next((m, a, l) for m, a, l in CUSTOM_MAP_SLOTS if l == slot_label)
        map_title = self.var_map_title.get().strip() or "Nouvelle rue"

        conn_label = self.var_entry_connection.get()
        entry_map, entry_door, ret_xyz, _ = next(
            (em, ed, rxyz, lbl) for em, ed, rxyz, lbl in ENTRY_MAP_CONNECTIONS if lbl == conn_label
        )
        spawn_x = float(self.var_map_spawn_x.get())
        spawn_z = float(self.var_map_spawn_z.get())
        door_x = float(self.var_map_door_x.get())
        door_z = float(self.var_map_door_z.get())
        door_lx = float(self.var_map_door_lx.get())
        enable_enc = bool(self.var_enable_encounters.get())

        item = {
            "kind": "map",
            "title": f"{dest_map} ({map_title})",
            "target_desc": f"<-> {entry_map} • {'⚽ Défis' if enable_enc else 'Sans défis'}",
            "dest_map": dest_map,
            "dest_a": dest_a,
            "slot_label": slot_label,
            "map_title": map_title,
            "use_blend": use_blend,
            "blend_file": blend_file,
            "blender_exe": blender_exe,
            "scene_dir": scene_dir,
            "minimap_png": minimap_png,
            "orig_x": int(self.var_orig_x.get()),
            "orig_y": int(self.var_orig_y.get()),
            "scale_x": float(self.var_scale_x.get()),
            "scale_z": float(self.var_scale_z.get()),
            "conn_label": conn_label,
            "entry_map": entry_map,
            "entry_door": entry_door,
            "return_xyz": list(ret_xyz),
            "spawn_x": spawn_x,
            "spawn_z": spawn_z,
            "door_x": door_x,
            "door_z": door_z,
            "door_lx": door_lx,
            "enable_encounters": enable_enc,
        }

        if self.editing_queue_index is not None and self.pending_queue[self.editing_queue_index]["kind"] == "map":
            self.pending_queue[self.editing_queue_index] = item
            self.log(f"✏️ Map '{dest_map}' mise à jour dans la file d'attente.")
            self._set_editing_mode(None)
        else:
            # Remplacer si la meme dest_map etait deja en file
            existing_idx = next(
                (i for i, x in enumerate(self.pending_queue) if x["kind"] == "map" and x["dest_map"] == dest_map),
                None,
            )
            if existing_idx is not None:
                self.pending_queue[existing_idx] = item
                self.log(f"🔄 Map '{dest_map}' mise à jour dans la file d'attente.")
            else:
                self.pending_queue.append(item)
                self.log(
                    f"➕ Map '{dest_map}' ({map_title}) reliée à {entry_map} ajoutée à la file d'attente !"
                )

        # Selectionner automatiquement cette map dans les onglets PNJ et Joueur !
        self.var_npc_target_map.set(dest_map)
        self.var_recruit_map_name.set(dest_map)
        self._refresh_queue_ui()

    def _on_queue_add_npc(self):
        try:
            char_id = self.selected_npc_char.pid
            char_name = self.selected_npc_char.full_name
            target_map = self.var_npc_target_map.get().strip()
            x = float(self.var_npc_x.get())
            y = float(self.var_npc_y.get())
            z = float(self.var_npc_z.get())
            direction = float(self.var_npc_dir.get())
            use_dlg = self.var_npc_use_dlg.get()
            dlg_text = self.txt_npc_dlg.get("1.0", "end-1c").strip()
            if use_dlg:
                if not dlg_text:
                    raise ValueError("Le texte du dialogue est vide.")
                for line in dlg_text.split("\n"):
                    if len(line) > 44:
                        raise ValueError(f"Ligne trop longue ({len(line)} > 44 caractères) :\n{line}")
                if dlg_text.count("\n") > 2:
                    raise ValueError("Le dialogue ne doit pas dépasser 3 lignes.")
                add_map_npc.encode_game_text(dlg_text)
        except Exception as e:
            messagebox.showerror("Validation du PNJ", str(e))
            return

        item = {
            "kind": "npc",
            "title": f"{char_name} (ID {char_id})",
            "target_desc": f"{target_map} (X={x}, Z={z})",
            "char_id": char_id,
            "char_index": self.selected_npc_char.index,
            "char_name": char_name,
            "target_map": target_map,
            "x": x,
            "y": y,
            "z": z,
            "direction": direction,
            "use_dlg": use_dlg,
            "dlg_text": dlg_text,
            "replace_all": self.var_npc_replace_all.get(),
        }

        if self.editing_queue_index is not None and self.pending_queue[self.editing_queue_index]["kind"] == "npc":
            self.pending_queue[self.editing_queue_index] = item
            self.log(f"✏️ PNJ '{char_name}' sur {target_map} mis à jour dans la file d'attente.")
            self._set_editing_mode(None)
        else:
            self.pending_queue.append(item)
            self.log(f"➕ PNJ '{char_name}' ajouté à la file d'attente sur {target_map} (X={x}, Z={z}).")
        self._refresh_queue_ui()

    def _on_queue_edit(self):
        sel = self.tree_queue.selection()
        if not sel:
            messagebox.showinfo("Modifier un élément", "Sélectionnez d'abord une ligne dans la file d'attente à droite.")
            return
        idx = int(sel[0])
        item = self.pending_queue[idx]
        self._set_editing_mode(idx)

        if item["kind"] == "player":
            self.notebook.select(self.tab_player)
            self.var_full_name.set(item["full_name"])
            self.var_short_name.set(item["short_name"])
            self.txt_desc.delete("1.0", "end")
            self.txt_desc.insert("1.0", item["desc"])
            self.var_element.set(item["elem_str"])
            self.var_position.set(item["pos_str"])
            ch = next((c for c in self.db.characters if c.index == item["app_idx"]), self.selected_app_char)
            self._set_appearance_char(ch)
            self.var_location.set(item["loc_str"])
            for i, v in enumerate(item["pe"]):
                self.stat_vars["PE"][i].set(v)
            for i, v in enumerate(item["pt"]):
                self.stat_vars["PT"][i].set(v)
            for k, vals in item["stats"].items():
                for i, v in enumerate(vals):
                    self.stat_vars[k][i].set(v)
            for i, (_, lvl, m_lbl) in enumerate(item["moves"]):
                if i < len(self.move_vars):
                    self.move_vars[i][0].set(m_lbl)
                    self.move_vars[i][1].set(lvl)
            for num_s, txt in item["texts"].items():
                w = self.dlg_widgets.get(int(num_s))
                if w:
                    w.delete("1.0", "end")
                    w.insert("1.0", txt)
            self.var_recruit_custom_map.set(item["use_custom_map"])
            if item.get("custom_map"):
                self.var_recruit_map_name.set(item["custom_map"])
            self.var_recruit_x.set(item["rx"])
            self.var_recruit_z.set(item["rz"])
            self.var_recruit_hint.set(item["rhint"])

        elif item["kind"] == "map":
            self.notebook.select(self.tab_map)
            self.var_custom_map_slot.set(item["slot_label"])
            self.var_map_title.set(item["map_title"])
            self.var_use_blend.set(item["use_blend"])
            self.var_blend_file.set(item["blend_file"])
            self.var_blender_exe.set(item["blender_exe"])
            self.var_scene_dir.set(item["scene_dir"])
            self.var_minimap_png.set(item["minimap_png"])
            self.var_orig_x.set(item["orig_x"])
            self.var_orig_y.set(item["orig_y"])
            self.var_scale_x.set(item["scale_x"])
            self.var_scale_z.set(item["scale_z"])
            if "conn_label" in item:
                self.var_entry_connection.set(item["conn_label"])
            if "spawn_x" in item:
                self.var_map_spawn_x.set(item["spawn_x"])
                self.var_map_spawn_z.set(item["spawn_z"])
            if "door_x" in item:
                self.var_map_door_x.set(item["door_x"])
                self.var_map_door_z.set(item["door_z"])
                self.var_map_door_lx.set(item.get("door_lx", 24.0))
            if "enable_encounters" in item:
                self.var_enable_encounters.set(item["enable_encounters"])

        elif item["kind"] == "npc":
            self.notebook.select(self.tab_npc)
            ch = next((c for c in self.db.characters if c.pid == item["char_id"]), self.selected_npc_char)
            self._set_npc_char(ch)
            self.var_npc_target_map.set(item["target_map"])
            self.var_npc_x.set(item["x"])
            self.var_npc_y.set(item["y"])
            self.var_npc_z.set(item["z"])
            self.var_npc_dir.set(item["direction"])
            self.var_npc_use_dlg.set(item["use_dlg"])
            self.txt_npc_dlg.delete("1.0", "end")
            self.txt_npc_dlg.insert("1.0", item["dlg_text"])
            self.var_npc_replace_all.set(item["replace_all"])
            self._refresh_existing_npcs()

    def _on_queue_delete(self):
        sel = self.tree_queue.selection()
        if not sel:
            return
        idx = int(sel[0])
        item = self.pending_queue[idx]

        # Verification intelligente des dependances si on supprime une Map !
        if item["kind"] == "map":
            mname = item["dest_map"]
            dependents = [
                (i, x) for i, x in enumerate(self.pending_queue)
                if i != idx and (
                    (x["kind"] == "npc" and x["target_map"] == mname)
                    or (x["kind"] == "player" and x.get("use_custom_map") and x.get("custom_map") == mname)
                )
            ]
            if dependents:
                dep_names = "\n".join(f"  • [{x['kind'].upper()}] {x['title']}" for _, x in dependents)
                choice = messagebox.askyesnocancel(
                    "⚠️ Attention — Éléments dépendants de cette Map !",
                    f"La map '{mname}' que vous voulez retirer est utilisée par {len(dependents)} autre(s) élément(s) "
                    f"dans votre file d'attente :\n\n{dep_names}\n\n"
                    f"• Cliquez sur OUI pour supprimer la map ET ces éléments dépendants.\n"
                    f"• Cliquez sur NON pour supprimer uniquement la map (si '{mname}' est déjà dans votre ROM).\n"
                    f"• Cliquez sur ANNULER pour tout conserver.",
                )
                if choice is None:
                    return
                if choice is True:
                    to_remove = {idx} | {i for i, _ in dependents}
                    self.pending_queue = [x for i, x in enumerate(self.pending_queue) if i not in to_remove]
                    self._set_editing_mode(None)
                    self._refresh_queue_ui()
                    self.log(f"🗑️ Map '{mname}' et ses {len(dependents)} élément(s) dépendant(s) retirés de la file.")
                    return

        del self.pending_queue[idx]
        self._set_editing_mode(None)
        self._refresh_queue_ui()
        self.log(f"🗑️ Élément '{item['title']}' retiré de la file d'attente.")

    def _on_queue_clear(self):
        if not self.pending_queue:
            return
        if messagebox.askyesno("Vider la file", "Voulez-vous vider tous les éléments en attente ?"):
            self.pending_queue.clear()
            self._set_editing_mode(None)
            self._refresh_queue_ui()
            self.log("🗑️ File d'attente vidée.")

    def _on_queue_save_json(self):
        p = filedialog.asksaveasfilename(
            initialdir=str(ROOT),
            defaultextension=".json",
            initialfile="mon_projet_ie2.json",
            filetypes=[("Projet IE2 Mod Studio", "*.json")],
        )
        if not p:
            return
        Path(p).write_text(json.dumps(self.pending_queue, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log(f"💾 File d'attente sauvegardée dans : {p}")

    def _on_queue_load_json(self):
        p = filedialog.askopenfilename(
            initialdir=str(ROOT), filetypes=[("Projet IE2 Mod Studio", "*.json")]
        )
        if not p:
            return
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
            if isinstance(data, list):
                self.pending_queue = data
                self._set_editing_mode(None)
                self._refresh_queue_ui()
                self.log(f"📂 Projet chargé ({len(data)} éléments) depuis : {p}")
        except Exception as e:
            messagebox.showerror("Erreur de chargement", str(e))

    # -----------------------------------------------------------------------
    # COMPILATION GLOBALE DE LA FILE D'ATTENTE EN 1 CLIC
    # -----------------------------------------------------------------------
    def _on_compile_queue(self):
        if not self.pending_queue:
            messagebox.showinfo(
                "File d'attente vide",
                "Votre file d'attente est vide !\n"
                "Ajoutez d'abord des Joueurs, des Maps 3D ou des PNJ avec les boutons « ➕ Ajouter à la File d'attente ».",
            )
            return

        rom_out = ROOT / self.var_target_rom.get().strip()
        save_out = ROOT / self.var_player_save_out.get().strip()
        items_snapshot = list(self.pending_queue)

        def worker():
            try:
                self._set_status("🚀 Compilation globale de la file d'attente en cours...")
                maps_q = [x for x in items_snapshot if x["kind"] == "map"]
                players_q = [x for x in items_snapshot if x["kind"] == "player"]
                npcs_q = [x for x in items_snapshot if x["kind"] == "npc"]

                self.log(
                    f"=== DÉBUT DE LA COMPILATION DU PROJET : "
                    f"{len(maps_q)} Map(s), {len(players_q)} Joueur(s), {len(npcs_q)} PNJ ==="
                )

                # 1. Injecter tous les joueurs dans rom/extracted
                created_players: list[tuple[int, dict[str, Any]]] = []
                for p_item in players_q:
                    new_index, new_id, usearch_slot = find_next_free_character_slot()
                    self.log(f"⚽ [Joueur] Injection de '{p_item['full_name']}' (Slot={new_index}, ID={new_id})...")
                    add_character.EXTRACTED = EXTRACTED
                    add_character.ROM_ORIG = ROM_ORIG
                    add_character.NEW_FULL_NAME = p_item["full_name"]
                    add_character.NEW_SHORT_NAME = p_item["short_name"]
                    add_character.NEW_DESCRIPTION = p_item["desc"]
                    add_character.ELEMENT = p_item["elem"]
                    add_character.APPEARANCE_TEMPLATE_INDEX = p_item["app_idx"]
                    add_character.SCENE_TEMPLATE_ID = p_item["scene_id"]
                    add_character.NEW_INDEX = new_index
                    add_character.NEW_ID = new_id
                    add_character.USEARCH_SLOT = usearch_slot
                    add_character.NEW_PE = tuple(p_item["pe"])
                    add_character.NEW_PT = tuple(p_item["pt"])
                    add_character.NEW_STATS = {k: tuple(v) for k, v in p_item["stats"].items()}
                    add_character.NEW_MOVES = [(m[0], m[1]) for m in p_item["moves"]]
                    add_character.NEW_TEXTS = {int(k): v for k, v in p_item["texts"].items()}
                    add_character.SAVE_OUT = save_out
                    add_character.apply()

                    if p_item["pos_byte"] is not None:
                        ub_path = EXTRACTED / "data_iz/logic/fr/unitbase.dat"
                        ub_data = bytearray(ub_path.read_bytes())
                        ub_data[new_index * 96 + 0x55] = p_item["pos_byte"]
                        ub_path.write_bytes(ub_data)

                    created_players.append((new_id, p_item))

                # Si aucune map n'est dans la file mais que la ROM n'existe pas encore ou qu'on a des joueurs :
                if not maps_q:
                    if rom_out.exists() and players_q:
                        rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_out))
                        for rel_p in add_character.FILES:
                            rom.setFileByName(rel_p, (EXTRACTED / rel_p).read_bytes())
                        rom.saveToFile(str(rom_out))
                    elif not rom_out.exists():
                        self._run_cmd([sys.executable, str(ROOT / "tools/build_rom.py"), str(EXTRACTED.parent), str(rom_out)])

                # 2. Construire et separer chacune des Maps 3D en attente
                tmp_rom1 = ROOT / "rom/build/_tmp_q_scene1.nds"
                tmp_rom2 = ROOT / "rom/build/_tmp_q_scene2.nds"
                for m_item in maps_q:
                    dest_map = m_item["dest_map"]
                    dest_a = m_item["dest_a"]
                    scene_dir = ROOT / m_item["scene_dir"] if not Path(m_item["scene_dir"]).is_absolute() else Path(m_item["scene_dir"])
                    minimap_png = ROOT / m_item["minimap_png"] if not Path(m_item["minimap_png"]).is_absolute() else Path(m_item["minimap_png"])

                    if m_item["use_blend"]:
                        blend_path = Path(m_item["blend_file"])
                        blender_exe = Path(m_item["blender_exe"])
                        self.log(f"🗺️ [Blender] Extraction de {blend_path.name} -> {scene_dir} ...")
                        expr = (
                            f"OUT={str(scene_dir)!r}; "
                            f"exec(open({str(ROOT / 'tools/blender_extract.py')!r}, encoding='utf-8').read())"
                        )
                        self._run_cmd([str(blender_exe), "-b", str(blend_path), "--python-expr", expr])

                    player_backups = {p: (EXTRACTED / p).read_bytes() for p in add_character.FILES if (EXTRACTED / p).exists()}

                    self.log(f"🗺️ [Map 3D] Import de la scène {scene_dir.name} vers {dest_map} (A={dest_a})...")
                    cmd_scene = [
                        sys.executable,
                        str(ROOT / "tools/make_test_rom_scene.py"),
                        str(scene_dir),
                        "--host",
                        "mr99i03",
                    ]
                    if minimap_png.exists():
                        cmd_scene += ["--minimap", str(minimap_png)]
                    self._run_cmd(cmd_scene)

                    for p, data in player_backups.items():
                        (EXTRACTED / p).write_bytes(data)
                    self._run_cmd([sys.executable, str(ROOT / "tools/build_rom.py"), str(EXTRACTED.parent), str(tmp_rom1)])

                    self._run_cmd([
                        sys.executable,
                        str(ROOT / "tools/fix_test_minimap.py"),
                        "--input", str(tmp_rom1),
                        "--output", str(tmp_rom2),
                        "--image", str(minimap_png),
                        "--origin-x", str(m_item["orig_x"]),
                        "--origin-y", str(m_item["orig_y"]),
                        "--scale-x", str(m_item["scale_x"]),
                        "--scale-z", str(m_item["scale_z"]),
                        "--remove-caravan-crew",
                    ])

                    entry_map = m_item.get("entry_map", "mr10b05")
                    entry_door = m_item.get("entry_door", 8)
                    ret_xyz = m_item.get("return_xyz", [15.0, 0.0, -29.5])
                    spawn_x = m_item.get("spawn_x", -0.03)
                    spawn_z = m_item.get("spawn_z", 19.15)
                    door_x = m_item.get("door_x", 0.0)
                    door_z = m_item.get("door_z", 22.5)
                    door_lx = m_item.get("door_lx", 24.0)

                    self._run_cmd([
                        sys.executable,
                        str(ROOT / "tools/separate_custom_map.py"),
                        "--input", str(tmp_rom2),
                        "--output", str(rom_out),
                        "--dest-map", dest_map,
                        "--dest-a", str(dest_a),
                        "--title", m_item["map_title"],
                        "--entry-map", entry_map,
                        "--entry-door", str(entry_door),
                        "--spawn-x", str(spawn_x),
                        "--spawn-z", str(spawn_z),
                        "--door-x", str(door_x),
                        "--door-z", str(door_z),
                        "--door-lx", str(door_lx),
                        "--return-x", str(ret_xyz[0]),
                        "--return-y", str(ret_xyz[1]),
                        "--return-z", str(ret_xyz[2]),
                    ])

                    if m_item.get("enable_encounters", True):
                        self.log(f"⚽ [Défis] Activation des défis aléatoires de foot sur {dest_map} (A={dest_a})...")
                        self._run_cmd([
                            sys.executable,
                            str(ROOT / "tools/enable_map_encounters.py"),
                            "--input", str(rom_out),
                            "--output", str(rom_out),
                            "--area-a", str(dest_a),
                            "--map-name", dest_map,
                            "--title", m_item["map_title"],
                        ])

                for f in (tmp_rom1, tmp_rom2):
                    if f.exists():
                        f.unlink()

                # 3. Deplacer les joueurs qui ont choisi une Map 3D personnalisee comme lieu de rencontre
                for new_id, p_item in created_players:
                    if p_item["use_custom_map"] and p_item.get("custom_map"):
                        cmap = p_item["custom_map"]
                        self.log(f"🌟 [Recrutement] Placement de '{p_item['full_name']}' (ID {new_id}) sur {cmap}...")
                        self._run_cmd([
                            sys.executable,
                            str(ROOT / "tools/move_luca_recruitment.py"),
                            "--input", str(rom_out),
                            "--output", str(rom_out),
                            "--player-id", str(new_id),
                            "--new-map", cmap,
                            "--hint", p_item["rhint"],
                            "--x", str(p_item["rx"]),
                            "--y", "0.0",
                            "--z", str(p_item["rz"]),
                            "--direction", "180.0",
                        ])

                # 4. Placer tous les PNJ en attente avec attribution automatique de variante unique (1..99)
                used_variants_per_char: dict[int, int] = {}
                for n_item in npcs_q:
                    cid = n_item["char_id"]
                    tmap = n_item["target_map"]
                    variant = used_variants_per_char.get(cid, 0) + 1
                    used_variants_per_char[cid] = variant
                    self.log(
                        f"🚶 [PNJ] Placement de '{n_item['char_name']}' (ID {cid}, instance auto #{variant}) "
                        f"sur {tmap} en (X={n_item['x']}, Z={n_item['z']})..."
                    )
                    cmd_npc = [
                        sys.executable,
                        str(ROOT / "tools/add_map_npc.py"),
                        "--input", str(rom_out),
                        "--output", str(rom_out),
                        "--map", tmap,
                        "--character", str(cid),
                        "--x", str(n_item["x"]),
                        "--y", str(n_item["y"]),
                        "--z", str(n_item["z"]),
                        "--direction", str(n_item["direction"]),
                        "--dialogue-variant", str(variant),
                    ]
                    if n_item.get("replace_all"):
                        cmd_npc.append("--replace-all")
                    if n_item["use_dlg"]:
                        cmd_npc += ["--dialogue", n_item["dlg_text"].replace("\n", r"\n")]
                    self._run_cmd(cmd_npc)

                # Synchroniser eve/evet dans rom/extracted
                if rom_out.exists():
                    rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_out))
                    for rel_p in ("data_iz/script/fr/eve.pkh", "data_iz/script/fr/eve.pkb",
                                  "data_iz/script/fr/evet.pkh", "data_iz/script/fr/evet.pkb"):
                        (EXTRACTED / rel_p).write_bytes(rom.getFileByName(rel_p))

                self.after(0, self._refresh_existing_npcs)
                self.log(f"🎉 COMPILATION TERMINÉE AVEC SUCCÈS ! ROM prête : {rom_out}")
                self._set_status("Prêt — Compilation terminée !")
            except Exception as e:
                self.log(f"❌ Erreur pendant la compilation : {e}")
                self._set_status("Erreur lors de la compilation.")

        threading.Thread(target=worker, daemon=True).start()

    # -----------------------------------------------------------------------
    # Chargement initial & Grilles de selection
    # -----------------------------------------------------------------------
    def _init_db_thread(self):
        try:
            self.db.load()
            self.after(0, self._on_db_ready)
        except Exception as e:
            self.log(f"[ERREUR] Impossible de lire {ROM_ORIG} : {e}")

    def _on_db_ready(self):
        self._filter_moves()
        loc_vals = [label for _, label in self.db.locations]
        self.cb_location["values"] = loc_vals
        if loc_vals:
            glen = next((l for pid, l in self.db.locations if pid == 898), loc_vals[0])
            self.var_location.set(glen)

        olly = next((c for c in self.db.characters if c.index == 912), self.db.characters[0])
        agent = next((c for c in self.db.characters if c.pid == 1751), self.db.characters[0])
        self._set_appearance_char(olly)
        self._set_npc_char(agent)
        self._refresh_existing_npcs()

        self.log(
            f"✅ Base chargée : {len(self.db.characters)} personnages (Mini-Corps 32×32 + Portraits 64×64), "
            f"{len(self.db.moves)} techniques spéciales, {len(self.db.locations)} lieux de recrutement."
        )

    def _set_appearance_char(self, ch: CharacterInfo):
        self.selected_app_char = ch
        p_face = self.db.get_char_preview(ch, mode="face", size=56)
        p_body = self.db.get_char_preview(ch, mode="body", size=56)
        self.lbl_app_portrait.configure(image=p_face)
        self.lbl_app_portrait.image = p_face
        self.lbl_app_body.configure(image=p_body)
        self.lbl_app_body.image = p_body
        self.lbl_app_name.configure(text=f"{ch.full_name} (ID {ch.pid} • Slot {ch.index} • {ch.elem_label})")

    def _set_npc_char(self, ch: CharacterInfo):
        self.selected_npc_char = ch
        p_body = self.db.get_char_preview(ch, mode="body", size=64)
        p_face = self.db.get_char_preview(ch, mode="face", size=64)
        self.lbl_npc_body.configure(image=p_body)
        self.lbl_npc_body.image = p_body
        self.lbl_npc_portrait.configure(image=p_face)
        self.lbl_npc_portrait.image = p_face
        self.lbl_npc_name.configure(text=f"{ch.full_name} (ID {ch.pid} • Sprite {ch.spr_id})")

    def _open_appearance_grid(self):
        if not self.db.loaded:
            return
        CharacterGridPicker(
            self, self.db, "Choisir le modèle d'apparence (Portrait & Mini-Corps)", "face", self._set_appearance_char
        )

    def _open_npc_grid(self):
        if not self.db.loaded:
            return
        CharacterGridPicker(
            self, self.db, "Choisir le PNJ à placer sur la Map (Mini-Corps In-Game 32×32)", "body", self._set_npc_char
        )

    def _filter_moves(self):
        q = self.var_move_filter.get().strip().lower()
        vals = [label for _, label in self.db.moves if not q or q in label.lower()]
        for cb in self.move_cbs:
            cb["values"] = vals

    def _apply_stat_preset(self, role: str):
        presets = {
            "MF": {
                "PE": (50, 190, 1), "PT": (55, 150, 1),
                "Frappe": (13, 72, 1), "Puissance": (12, 60, 2), "Defense": (9, 48, 4),
                "Precision": (15, 74, 2), "Vitesse": (14, 70, 1), "Hargne": (12, 64, 1), "Endurance": (12, 62, 2),
            },
            "FW": {
                "PE": (48, 185, 1), "PT": (50, 145, 1),
                "Frappe": (16, 82, 1), "Puissance": (14, 70, 1), "Defense": (8, 42, 4),
                "Precision": (13, 66, 2), "Vitesse": (15, 75, 1), "Hargne": (14, 72, 1), "Endurance": (11, 58, 2),
            },
            "DF": {
                "PE": (54, 198, 1), "PT": (48, 140, 1),
                "Frappe": (8, 45, 4), "Puissance": (15, 76, 1), "Defense": (16, 80, 1),
                "Precision": (11, 58, 2), "Vitesse": (11, 60, 2), "Hargne": (15, 74, 1), "Endurance": (14, 72, 1),
            },
            "GK": {
                "PE": (55, 200, 1), "PT": (52, 150, 1),
                "Frappe": (7, 40, 4), "Puissance": (15, 78, 1), "Defense": (14, 70, 2),
                "Precision": (12, 62, 2), "Vitesse": (10, 56, 2), "Hargne": (16, 82, 1), "Endurance": (15, 76, 1),
            },
        }
        for k, (s, m, c) in presets[role].items():
            vs, vm, vc = self.stat_vars[k]
            vs.set(s)
            vm.set(m)
            vc.set(c)

    # -----------------------------------------------------------------------
    # Carte interactive Minimap (prend en compte les Maps & PNJ en attente !)
    # -----------------------------------------------------------------------
    def _get_active_map_calibration(self, map_name: str) -> tuple[Path, float, float, float, float]:
        """Si la map choisie est dans la file d'attente, utilise sa minimap et sa calibration !"""
        q_map = self._get_queued_map_item(map_name)
        if q_map is not None:
            p_raw = q_map["minimap_png"]
            p = ROOT / p_raw if not Path(p_raw).is_absolute() else Path(p_raw)
            return p, float(q_map["orig_x"]), float(q_map["orig_y"]), float(q_map["scale_x"]), float(q_map["scale_z"])
        p_raw = self.var_minimap_png.get().strip()
        p = ROOT / p_raw if not Path(p_raw).is_absolute() else Path(p_raw)
        ox = float(self.var_orig_x.get())
        oy = float(self.var_orig_y.get())
        sx = float(self.var_scale_x.get()) or 4.0
        sz = float(self.var_scale_z.get()) or (16.0 / 3.0)
        return p, ox, oy, sx, sz

    def _on_click_tab2_minimap(self, event):
        try:
            mode = self.var_map_click_mode.get()
            if mode == "origin":
                self.var_orig_x.set(int(event.x))
                self.var_orig_y.set(int(event.y))
                return
            ox = float(self.var_orig_x.get())
            oy = float(self.var_orig_y.get())
            sx = float(self.var_scale_x.get()) or 4.0
            sz = float(self.var_scale_z.get()) or (16.0 / 3.0)
            x_3d = round((event.x - ox) / sx, 2)
            z_3d = round((event.y - oy) / sz, 2)
            if mode == "spawn":
                self.var_map_spawn_x.set(x_3d)
                self.var_map_spawn_z.set(z_3d)
            elif mode == "door":
                self.var_map_door_x.set(x_3d)
                self.var_map_door_z.set(z_3d)
        except Exception:
            pass

    def _open_player_minimap_picker(self):
        self.var_recruit_custom_map.set(True)
        tmap = self.var_recruit_map_name.get().strip() or "mr99i04"
        p_img, ox, oy, sx, sz = self._get_active_map_calibration(tmap)

        dlg = tk.Toplevel(self)
        dlg.title(f"Choisir la position du joueur sur {tmap}")
        dlg.geometry("360x320")
        dlg.transient(self)
        dlg.grab_set()

        ttk.Label(
            dlg,
            text=f"🖱️ Cliquez sur la minimap de {tmap}\npour placer « {self.var_short_name.get()} » :",
            font=("Segoe UI", 9, "bold"),
            justify="center",
        ).pack(pady=(8, 4))

        cv = tk.Canvas(dlg, width=256, height=192, bg="#252526", highlightthickness=1, cursor="crosshair")
        cv.pack(pady=4)

        if p_img.exists() and p_img.is_file():
            try:
                im = Image.open(p_img).convert("RGBA").resize((256, 192), Image.Resampling.NEAREST)
                dlg._tk_img = ImageTk.PhotoImage(im)
                cv.create_image(0, 0, anchor="nw", image=dlg._tk_img)
            except Exception:
                pass

        lbl_coords = ttk.Label(dlg, text=f"X = {self.var_recruit_x.get()}   |   Z = {self.var_recruit_z.get()}", font=("Segoe UI", 9, "bold"))
        lbl_coords.pack(pady=4)

        marker = [None]

        def draw_marker(x3d: float, z3d: float):
            if marker[0] is not None:
                cv.delete(marker[0])
            px = ox + x3d * sx
            py = oy + z3d * sz
            marker[0] = cv.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#9b59b6", outline="white", width=2)
            lbl_coords.configure(text=f"X = {x3d}   |   Z = {z3d}")

        draw_marker(float(self.var_recruit_x.get()), float(self.var_recruit_z.get()))

        def on_click(ev):
            x3d = round((ev.x - ox) / sx, 2)
            z3d = round((ev.y - oy) / sz, 2)
            self.var_recruit_x.set(x3d)
            self.var_recruit_z.set(z3d)
            draw_marker(x3d, z3d)

        cv.bind("<Button-1>", on_click)
        cv.bind("<B1-Motion>", on_click)

        ttk.Button(dlg, text="✅ Valider cette position", style="Accent.TButton", command=dlg.destroy).pack(pady=6)

    def _on_click_npc_minimap(self, event):
        try:
            tmap = self.var_npc_target_map.get().strip()
            _, ox, oy, sx, sz = self._get_active_map_calibration(tmap)
            x_3d = round((event.x - ox) / sx, 2)
            z_3d = round((event.y - oy) / sz, 2)
            self.var_npc_x.set(x_3d)
            self.var_npc_z.set(z_3d)
            self.var_recruit_x.set(x_3d)
            self.var_recruit_z.set(z_3d)
        except Exception:
            pass

    def _read_rom_npcs(self, map_name: str) -> list[tuple[int, int, tuple[float, float, float], float]]:
        rom_path = ROOT / self.var_target_rom.get().strip()
        if not rom_path.exists():
            return []
        try:
            rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_path))
            index = rom.getFileByName("data_iz/logic/mapidx.dat")
            target_b = map_name.encode().ljust(8, b"\0")
            area = next(
                (struct.unpack_from("<H", index, o + 8)[0]
                 for o in range(0, len(index), 12) if index[o:o + 8] == target_b),
                None,
            )
            if area is None:
                return []
            script = fix_test_minimap.block(rom, fix_test_minimap.EVE, 25020000 + area)
            return add_map_npc.read_existing_npcs(script)
        except Exception:
            return []

    def _refresh_existing_npcs(self):
        if not hasattr(self, "lst_existing_npcs"):
            return
        self.lst_existing_npcs.delete(0, "end")
        tmap = self.var_npc_target_map.get().strip()
        q_map = self._get_queued_map_item(tmap)
        if hasattr(self, "lbl_map_queue_status"):
            if q_map:
                self.lbl_map_queue_status.configure(text=f"✅ Map en attente dans la Queue ({q_map['map_title']})")
            else:
                self.lbl_map_queue_status.configure(text="")

        rom_npcs = self._read_rom_npcs(tmap)
        by_id = {c.pid: c.full_name for c in self.db.characters}
        count = 0
        for cid, inst, (x, y, z), angle in rom_npcs:
            count += 1
            cname = by_id.get(cid, f"ID {cid}")
            self.lst_existing_npcs.insert(
                "end", f"[ROM]   #{count} | {cname} (ID {cid}) -> X={x:.1f}, Z={z:.1f} ({angle:.0f}°)"
            )

        # Ajouter aussi les PNJ et Joueurs en attente dans la Queue sur cette map !
        for q_item in self.pending_queue:
            if q_item["kind"] == "npc" and q_item["target_map"] == tmap:
                count += 1
                self.lst_existing_npcs.insert(
                    "end",
                    f"[QUEUE] #{count} | PNJ {q_item['char_name']} -> X={q_item['x']:.1f}, Z={q_item['z']:.1f} ({q_item['direction']:.0f}°)",
                )
            elif q_item["kind"] == "player" and q_item.get("use_custom_map") and q_item.get("custom_map") == tmap:
                self.lst_existing_npcs.insert(
                    "end",
                    f"[QUEUE] ⚽ Joueur {q_item['full_name']} -> X={q_item['rx']:.1f}, Z={q_item['rz']:.1f}",
                )

        if count == 0 and not any(
            q["kind"] == "player" and q.get("use_custom_map") and q.get("custom_map") == tmap
            for q in self.pending_queue
        ):
            self.lst_existing_npcs.insert("end", f"(Aucun PNJ sur {tmap} pour l'instant)")
        self._refresh_all_map_canvases()

    def _refresh_all_map_canvases(self):
        # 1. Canvas de l'onglet 2 (Minimap en cours d'edition avec Origine + Porte + Spawn)
        if hasattr(self, "canvas_minimap"):
            self.canvas_minimap.delete("all")
            p = ROOT / self.var_minimap_png.get().strip()
            if p.exists() and p.is_file():
                try:
                    img = Image.open(p).convert("RGBA").resize((256, 192), Image.Resampling.NEAREST)
                    self.minimap_preview_img = ImageTk.PhotoImage(img)
                    self.canvas_minimap.create_image(0, 0, anchor="nw", image=self.minimap_preview_img)
                except Exception:
                    pass
            try:
                ox = float(self.var_orig_x.get())
                oy = float(self.var_orig_y.get())
                sx = float(self.var_scale_x.get()) or 4.0
                sz = float(self.var_scale_z.get()) or (16.0 / 3.0)

                # Rectangle orange = Zone de la porte de sortie
                dx = float(self.var_map_door_x.get())
                dz = float(self.var_map_door_z.get())
                dlx = float(self.var_map_door_lx.get())
                d_px = ox + dx * sx
                d_py = oy + dz * sz
                half_w = max(6.0, (dlx * sx) / 2.0)
                half_h = max(4.0, (3.0 * sz) / 2.0)
                self.canvas_minimap.create_rectangle(
                    d_px - half_w, d_py - half_h, d_px + half_w, d_py + half_h,
                    outline="#ff8800", width=2, fill="#ff8800", stipple="gray50"
                )

                # Croix rouge = Origine (0,0)
                self.canvas_minimap.create_line(ox - 10, oy, ox + 10, oy, fill="#ff3333", width=2)
                self.canvas_minimap.create_line(ox, oy - 10, ox, oy + 10, fill="#ff3333", width=2)
                self.canvas_minimap.create_oval(ox - 3, oy - 3, ox + 3, oy + 3, outline="white", width=1)

                # Rond vert = Point de Spawn d'arrivee dans la map
                spx = float(self.var_map_spawn_x.get())
                spz = float(self.var_map_spawn_z.get())
                s_px = ox + spx * sx
                s_py = oy + spz * sz
                self.canvas_minimap.create_oval(
                    s_px - 6, s_py - 6, s_px + 6, s_py + 6, fill="#00e676", outline="#004d26", width=2
                )
            except Exception:
                pass

        # 2. Canvas interactif de l'onglet 3 (utilise la minimap de la map cible, meme si elle est en Queue !)
        if hasattr(self, "canvas_npc_map"):
            self.canvas_npc_map.delete("all")
            tmap = self.var_npc_target_map.get().strip()
            try:
                p_npc, ox, oy, sx, sz = self._get_active_map_calibration(tmap)
                if p_npc.exists() and p_npc.is_file():
                    img2 = Image.open(p_npc).convert("RGBA").resize((256, 192), Image.Resampling.NEAREST)
                    self.npc_map_preview_img = ImageTk.PhotoImage(img2)
                    self.canvas_npc_map.create_image(0, 0, anchor="nw", image=self.npc_map_preview_img)

                self.canvas_npc_map.create_line(ox - 6, oy, ox + 6, oy, fill="#aaaaaa", width=1)
                self.canvas_npc_map.create_line(ox, oy - 6, ox, oy + 6, fill="#aaaaaa", width=1)

                # PNJ deja dans la ROM en bleu
                for cid, inst, (ex, ey, ez), _ in self._read_rom_npcs(tmap):
                    px = ox + ex * sx
                    py = oy + ez * sz
                    self.canvas_npc_map.create_oval(px - 4, py - 4, px + 4, py + 4, fill="#00a2ff", outline="white")

                # PNJ et Joueurs en attente dans la Queue sur cette map en vert / violet
                for q_item in self.pending_queue:
                    if q_item["kind"] == "npc" and q_item["target_map"] == tmap:
                        px = ox + q_item["x"] * sx
                        py = oy + q_item["z"] * sz
                        self.canvas_npc_map.create_oval(px - 5, py - 5, px + 5, py + 5, fill="#2ecc71", outline="white", width=1)
                    elif q_item["kind"] == "player" and q_item.get("use_custom_map") and q_item.get("custom_map") == tmap:
                        px = ox + q_item["rx"] * sx
                        py = oy + q_item["rz"] * sz
                        self.canvas_npc_map.create_rectangle(px - 5, py - 5, px + 5, py + 5, fill="#9b59b6", outline="white")

                # Curseur du PNJ en cours de placement en or/rouge
                nx = float(self.var_npc_x.get())
                nz = float(self.var_npc_z.get())
                px = ox + nx * sx
                py = oy + nz * sz
                self.canvas_npc_map.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#ffcc00", outline="#cc0000", width=2)
            except Exception:
                pass


    # -----------------------------------------------------------------------
    # Actions directes (optionnelles)
    # -----------------------------------------------------------------------
    def _on_direct_inject_player(self):
        self._on_queue_add_player()
        self._on_compile_queue()

    def _on_restore_players(self):
        if not messagebox.askyesno(
            "Restaurer les joueurs d'origine",
            "Voulez-vous remettre les tables de joueurs à l'état de la ROM originale ?"
        ):
            return

        def worker():
            try:
                self._set_status("Restauration des fichiers joueurs...")
                add_character.EXTRACTED = EXTRACTED
                add_character.ROM_ORIG = ROM_ORIG
                add_character.restore()
                self.log("✅ Fichiers joueurs restaurés à l'état d'origine dans rom/extracted.")
                self._set_status("Prêt.")
            except Exception as e:
                self.log(f"❌ Erreur : {e}")
                self._set_status("Erreur.")

        threading.Thread(target=worker, daemon=True).start()

    # -----------------------------------------------------------------------
    # Utilitaires
    # -----------------------------------------------------------------------
    def _run_cmd(self, cmd: list[str]):
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            self.log(line.rstrip())
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"La commande s'est terminée avec le code d'erreur {rc}.")

    def _browse_blend(self):
        p = filedialog.askopenfilename(initialdir=str(ROOT / "rom/export"), filetypes=[("Blender", "*.blend")])
        if p:
            self.var_blend_file.set(p)
            self.var_use_blend.set(True)

    def _browse_blender_exe(self):
        p = filedialog.askopenfilename(filetypes=[("Blender executable", "blender.exe")])
        if p:
            self.var_blender_exe.set(p)

    def _browse_scene_dir(self):
        p = filedialog.askdirectory(initialdir=str(ROOT / "rom/export"))
        if p:
            self.var_scene_dir.set(p)

    def _browse_minimap_png(self):
        p = filedialog.askopenfilename(initialdir=str(ROOT / "rom/export"), filetypes=[("PNG Image", "*.png")])
        if p:
            self.var_minimap_png.set(p)

    def _browse_rom_file(self, var: tk.StringVar, save: bool):
        if save:
            p = filedialog.asksaveasfilename(
                initialdir=str(ROOT / "rom/build"), defaultextension=".nds", filetypes=[("Nintendo DS ROM", "*.nds")]
            )
        else:
            p = filedialog.askopenfilename(
                initialdir=str(ROOT / "rom/build"), filetypes=[("Nintendo DS ROM", "*.nds")]
            )
        if p:
            var.set(p)
            self._refresh_existing_npcs()

    def _open_folder(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(folder)])

    def log(self, msg: str):
        self.log_queue.put(msg)

    def _set_status(self, text: str):
        self.after(0, lambda: self.lbl_status.config(text=text))

    def _clear_log(self):
        self.txt_log.delete("1.0", "end")

    def _after_poll_logs(self):
        while not self.log_queue.empty():
            line = self.log_queue.get_nowait()
            self.txt_log.insert("end", line + "\n")
            self.txt_log.see("end")
        self.after(80, self._after_poll_logs)


if __name__ == "__main__":
    app = ModStudioApp()
    app.mainloop()
