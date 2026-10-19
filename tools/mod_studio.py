"""
IE2 Mod Studio v6 — Projets validés, compilation transactionnelle et multi-maps.

Le Studio regroupe la création de joueurs, l'import de maps 3D, les minimaps,
les connexions, les défis et les PNJ dans une file de projet enregistrable.
La v6 valide les fichiers avant compilation, conserve plusieurs maps dans une
même ROM et ne remplace la dernière ROM valide qu'après un succès complet.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import traceback
import tkinter as tk
import customtkinter as ctk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any

import minimap_ds
import ndspy.lz10
import ndspy.rom
import numpy as np
from PIL import Image, ImageTk

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import add_character
import add_map_npc
import create_npc_character
import free_npc_slots
import fix_test_minimap
from ie2_text import IE2_DECODE_MAP
from zoom_canvas import ScrollFrame, ZoomCanvas

BLENDER_DEFAULT = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
ROM_ORIG = ROOT / "rom/original/jeu.nds"
EXTRACTED = ROOT / "rom/extracted/data"
PROJECT_FORMAT = 1
PROJECT_KIND = "ie2-mod-studio-project"


ELEM_NAMES = {1: "Vent", 2: "Bois", 3: "Feu", 4: "Terre"}
MOVE_CAT_NAMES = {5: "Dribble", 6: "Défense", 7: "Tir", 8: "Gardien", 9: "Talent"}

# Emplacements de maps custom : nom mr99iNN (NN = 04..40) et numero de zone A = 2697 + NN.
# Locuteurs d'une bulle de dialogue : (code, libelle). "Mark" et les equipiers ont leur portrait et leur nom.
BUBBLE_SPEAKERS = [
    ("npc", "Le PNJ"),
    ("mark", "Mark (portrait + nom)"),
    ("team1", "Équipier 2 (selon l'équipe)"),
    ("team2", "Équipier 3 (selon l'équipe)"),
    ("team3", "Équipier 4 (selon l'équipe)"),
]

CUSTOM_MAP_SLOTS = [
    (f"mr99i{n:02d}", 2697 + n, f"mr99i{n:02d} (A={2697 + n}) — Nouvelle Map Custom #{n - 3}")
    for n in range(4, 41)
]
AUTO_SLOT = "Automatique (prochain emplacement libre)"

# Presets de connexion (map d'entree, id de porte, spawn de retour X/Y/Z quand on ressort de la map custom)
ENTRY_MAP_CONNECTIONS = [
    ("mr10b05", 8, (15.0, 0.0, -29.5), "mr10b05 (Porte 8) — Hokkaïdo : Pic du Nord (Nord de la vallée enneigée)"),
    ("mr02b07", 8, (0.0, 0.0, -32.0), "mr02b07 (Porte 8) — Tokyo : Place de la gare (Sortie Nord)"),
    ("mr02b08", 8, (33.0, 5.0, -15.5), "mr02b08 (Porte 8) — Tokyo : Rue commerçante (Sortie Est)"),
    ("mr07b01", 8, (-23.5, 1.5, -21.7), "mr07b01 (Porte 8) — Collège Raimon : Cour du collège (Portail Ouest)"),
    ("mr08b01", 8, (0.0, 0.0, 23.0), "mr08b01 (Porte 8) — Nara : Parc aux daims (Sortie Sud)"),
    ("mr09b01", 8, (0.0, 1.0, -9.5), "mr09b01 (Porte 8) — Kyôto : Ville (Sortie Nord)"),
    ("mr99i04", 8, (0.0, 0.0, 19.15), "mr99i04 (Porte 8) — Ma map custom #1 (slot mr99i04)"),
    ("mr99i05", 8, (0.0, 0.0, 19.15), "mr99i05 (Porte 8) — Ma map custom #2 (slot mr99i05)"),
    ("mr99i06", 8, (0.0, 0.0, 19.15), "mr99i06 (Porte 8) — Ma map custom #3 (slot mr99i06)"),
]


def load_connections() -> list[tuple[str, int, tuple[float, float, float], str]]:
    """Toutes les portes du jeu : (map, n° porte, spawn de retour, libelle).

    Le spawn de retour (ou Mark reapparait dans la map d'entree quand il ressort de la map custom)
    est l'arrivee de la porte reciproque (destination -> map d'entree), sinon la position de la porte.
    Donnees : rom/export/map_connections.json (genere par tools/build_connections_db.py).
    """
    path = ROOT / "rom/export/map_connections.json"
    db: dict = {}
    try:
        if not path.exists():
            import build_connections_db
            cwd = os.getcwd()
            os.chdir(ROOT)
            try:
                build_connections_db.main()
            finally:
                os.chdir(cwd)
        db = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        db = {}
    static = {(m, d): (m, d, r, l) for m, d, r, l in ENTRY_MAP_CONNECTIONS}
    out = []
    for name in sorted(db):
        info = db[name]
        for door in info["doors"]:
            dest = door.get("dest")
            if not dest or (name, door["rec"]) in static:
                continue
            ret = None
            for back in db.get(dest, {}).get("doors", []):
                if back.get("dest") == name:
                    ret = tuple(back["arrivee"])
                    break
            if ret is None:
                px, py, pz = door["pos"]
                ret = (px, py, pz + (3.0 if pz < 0 else -3.0))
            ret = tuple(round(v, 2) for v in ret)
            label = f"{name} (Porte {door['rec']}) — {info.get('label') or '?'} → {dest}"
            out.append((name, door["rec"], ret, label))
    out = list(static.values()) + out
    return out or list(ENTRY_MAP_CONNECTIONS)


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
        "face_key", "spr_id", "pal_id", "body_id", "body_var", "has_npc_dlg", "outfit_row"
    )

    def __init__(
        self, index: int, pid: int, full_name: str, short_name: str, elem: int,
        face_key: int, spr_id: int, pal_id: int, body_id: int, body_var: int, has_npc_dlg: bool,
        outfit_row: int = 0,
    ):
        self.outfit_row = outfit_row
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
                    face_key, spr_id, pal_id, body_id, body_var, has_dlg,
                    r[0x50] | (r[0x51] << 8)
                )
            )
        self._load_wear(rom)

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

    # ---- Tenues : table data_iz/logic/wearset.dat (484 lignes de 12 octets) -------------------------------------
    # Le champ +0x50 de la fiche (2 octets) = numero de ligne. Une ligne donne l'equipe (octet 0), le groupe de corps
    # (octet 4 : sprite pcb `groupe*100`, +10000 pour la corpulence 1) et la palette de couleurs (octets 6-7 : cle ppb).
    # Constate en jeu : ligne 403 = survetement, 467 = manteau sombre, 396 = veste olive ; un groupe sans sprite pcb
    # n'affiche que la tete.
    def _load_wear(self, rom):
        ws = bytes(rom.getFileByName("data_iz/logic/wearset.dat"))
        sch = bytes(rom.getFileByName("data_iz/logic/fr/schinfo.dat"))
        names = [decode_ie2_text(sch[i * 12:(i + 1) * 12]) for i in range(len(sch) // 12)]

        def school(team: int) -> str:
            a = team * 4
            if a >= len(names) or not names[a]:
                return f"Équipe {team}"
            return (names[a] + (names[a + 1] if a + 1 < len(names) and len(names[a + 1]) <= 3 else "")).strip()

        self.wear_rows = [
            {"row": i, "team": ws[i * 12], "school": school(ws[i * 12]), "group": ws[i * 12 + 4],
             "pal": struct.unpack_from("<H", ws, i * 12 + 6)[0]}
            for i in range(len(ws) // 12)
        ]

    def wear_label(self, row: int) -> str:
        if 0 <= row < len(self.wear_rows):
            w = self.wear_rows[row]
            return f"{w['school']} (ligne {row})"
        return f"ligne {row}"

    def body_image(self, row: int, build: int = 0, suffix: int | None = None):
        """(image, x, y) du corps de la tenue `row` (corpulence `build` : 1 = autre silhouette), ou None si le jeu
        n'a aucun sprite de corps pour cette ligne (alors seule la tete s'affiche)."""
        if not (0 <= row < len(self.wear_rows)):
            return None
        w = self.wear_rows[row]
        # Le corps se marie a la tete de meme suffixe (00 ou 50) ; 32 groupes (civils, David Evans...) n'existent qu'en 50.
        key = next((w["group"] * 100 + sfx + (10000 if build == 1 else 0) for sfx in ((0, 50) if suffix is None else (suffix,))
                    if w["group"] * 100 + sfx + (10000 if build == 1 else 0) in self.pcb_entries), None)
        pal = self.ppb_map.get(w["pal"])
        if key is None or not pal:
            return None
        ck = ("body", key, w["pal"])
        if ck not in self._photo_cache:
            try:
                off, sz = self.pcb_entries[key]
                self._photo_cache[ck] = decode_spr_frame0(ndspy.lz10.decompress(self.pcb_pkb[off:off + sz]), pal)
            except Exception:
                self._photo_cache[ck] = None
        return self._photo_cache[ck]

    def has_body(self, row: int, build: int = 0, head: "CharacterInfo | None" = None) -> bool:
        return self.body_image(row, build, self.head_suffix(head) if head else None) is not None

    def has_portrait(self, ch: "CharacterInfo") -> bool:
        """Le personnage a-t-il un portrait (visage 64x64) ? Constat : seuls 40 des 282 PNJ du jeu en ont un, les autres
        (Nageur 1, Aloha 1...) ne montrent probablement que le texte, sans nom ni visage."""
        return bool(ch.face_key) and ch.face_key in self.fac_entries

    def portrait_note(self, ch: "CharacterInfo") -> str:
        if self.has_portrait(ch):
            return "Portrait : oui → le dialogue affiche probablement son visage et son nom."
        return "Portrait : non → le dialogue affiche probablement le texte seul, sans nom ni visage (PNJ « anonyme »)."

    def head_suffix(self, ch: "CharacterInfo") -> int:
        """Suffixe (0 ou 50) de la cle de sprite de tete utilisee pour ce personnage."""
        return 0 if (ch.spr_id * 100) in self.pch_entries else 50

    def is_full_sprite(self, ch: CharacterInfo) -> bool:
        """Le sprite hors match de ce personnage est-il complet (tete + corps) ? Alors on ne peut pas changer sa tete."""
        key = ("full", ch.spr_id, ch.pal_id)
        if key in self._photo_cache:
            return self._photo_cache[key]
        res = False
        k = ch.spr_id * 100 + 50
        pal = self.pph_map.get(ch.pal_id) or self.pph_map.get(ch.spr_id)
        if k in self.pch_entries and pal:
            try:
                off, sz = self.pch_entries[k]
                im, _, _ = decode_spr_frame0(ndspy.lz10.decompress(self.pch_pkb[off:off + sz]), pal)
                bb = im.getbbox()
                res = bool(bb) and (bb[3] - bb[1]) >= 24
            except Exception:
                res = False
        self._photo_cache[key] = res
        return res

    def get_composite_preview(self, head: CharacterInfo, row: int, size: int = 64) -> ImageTk.PhotoImage:
        """Tete de `head` + tenue `row` : meme assemblage que le jeu hors match."""
        key = ("compose", head.index, row, size)
        if key in self._photo_cache:
            return self._photo_cache[key]
        img = self.get_body_sprite_image(head, row)
        if img is None:
            return self.get_char_preview(head, mode="body", size=size)
        photo = ImageTk.PhotoImage(img.resize((size, size), Image.Resampling.NEAREST))
        self._photo_cache[key] = photo
        return photo

    def get_body_sprite_image(self, ch: CharacterInfo, outfit_row: int | None = None) -> Image.Image | None:
        row = ch.outfit_row if outfit_row is None else outfit_row
        head_key = ch.spr_id * 100 if (ch.spr_id * 100) in self.pch_entries else (
            ch.spr_id * 100 + 50 if (ch.spr_id * 100 + 50) in self.pch_entries else 0
        )
        # Palette de la tete : champ +0x4A de la fiche (confirme en jeu : Bryce = cheveux blancs, Frost = bleu-vert).
        head_pal = self.pph_map.get(ch.pal_id) or self.pph_map.get(ch.spr_id)
        if not head_key or not head_pal:
            return None
        try:
            off, sz = self.pch_entries[head_key]
            img_h, hx, hy = decode_spr_frame0(ndspy.lz10.decompress(self.pch_pkb[off:off + sz]), head_pal)
            if img_h.size == (32, 32) and head_key % 100 == 50:         # sprite complet (agent, papy...)
                return img_h
            canvas = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
            body = self.body_image(row, 1 if ch.body_var == 1 else 0, head_key % 100)
            if body is not None:
                img_b, bx, by = body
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
# Fenetre modale : catalogue des types de corps (tenues)
# ---------------------------------------------------------------------------
class OutfitPicker(tk.Toplevel):
    """Choix d'une tenue parmi les 484 lignes du fichier wearset.dat, regroupees par equipe."""

    def __init__(self, parent: tk.Widget, db: GameDatabase, head: CharacterInfo, current_row: int, on_select):
        super().__init__(parent)
        self.title("Choisir la tenue")
        self.geometry("820x540")
        self.db, self.head, self.on_select, self.current_row = db, head, on_select, current_row
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        ttk.Label(
            self, padding=8, wraplength=780, justify="left",
            text=("Le jeu possède une table de tenues : chaque ligne = un type de corps + des couleurs, rangées par équipe. "
                  "Aperçu exact (même assemblage que le jeu, tête choisie + tenue). Les lignes sans corps n'affichent "
                  "que la tête."),
        ).pack(fill="x")
        top = ttk.Frame(self, padding=(8, 0))
        top.pack(fill="x")
        self.var_body_only = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="N'afficher que les tenues avec un corps", variable=self.var_body_only,
                        command=self._fill).pack(side="left")
        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=("ligne", "corps", "pal"), selectmode="browse", height=16)
        self.tree.heading("#0", text="Équipe / variante")
        self.tree.heading("ligne", text="Ligne")
        self.tree.heading("corps", text="Corps")
        self.tree.heading("pal", text="Palette")
        self.tree.column("#0", width=260)
        for c, w in (("ligne", 60), ("corps", 60), ("pal", 70)):
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        vsb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_preview())
        side = ttk.Frame(body, padding=(10, 0))
        side.pack(side="left", fill="y")
        self.lbl_prev = tk.Label(side, width=128, height=128, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_prev.pack(pady=(0, 6))
        self.lbl_info = ttk.Label(side, text="", wraplength=220, justify="left", font=("Segoe UI", 8))
        self.lbl_info.pack(anchor="w")
        self.btn_ok = ttk.Button(self, text="✅ Utiliser cette tenue", style="Accent.TButton", command=self._ok)
        self.btn_ok.pack(pady=8)
        self._fill()

    def _row(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel and sel[0].isdigit() else None

    def _fill(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        build = 1 if self.head.body_var == 1 else 0
        teams: dict[int, str] = {}
        for w in self.db.wear_rows:
            if w["row"] == 0 or (self.var_body_only.get() and not self.db.has_body(w["row"], build, self.head)):
                continue
            tid = f"team{w['team']}"
            if w["team"] not in teams:
                teams[w["team"]] = w["school"]
                self.tree.insert("", "end", iid=tid, text=w["school"], open=False)
            self.tree.insert(tid, "end", iid=str(w["row"]), text=f"variante {len(self.tree.get_children(tid)) + 1}",
                             values=(w["row"], w["group"], w["pal"]))
        cur = str(self.current_row)
        if self.tree.exists(cur):
            self.tree.item(self.tree.parent(cur), open=True)
            self.tree.selection_set(cur)
            self.tree.see(cur)

    def _update_preview(self):
        row = self._row()
        if row is None:
            return
        build = 1 if self.head.body_var == 1 else 0
        photo = self.db.get_composite_preview(self.head, row, 128)
        self.lbl_prev.configure(image=photo)
        self.lbl_prev.image = photo
        ok = self.db.has_body(row, build, self.head)
        self.lbl_info.configure(
            text=f"{self.db.wear_label(row)}\n" + ("Corps disponible." if ok else
                                                  "❌ Aucun corps pour cette ligne : seule la tête s'affiche en jeu."))
        self.btn_ok.configure(state="normal" if ok else "disabled")

    def _ok(self):
        row = self._row()
        if row is not None and self.db.has_body(row, 1 if self.head.body_var == 1 else 0, self.head):
            self.on_select(row)
        self.destroy()


# ---------------------------------------------------------------------------
# Fenetre modale : import (complet ou partiel) d'un projet
# ---------------------------------------------------------------------------
class ImportProjectDialog(tk.Toplevel):
    """Choix des elements d'un projet a charger, et du mode : remplacer le projet courant ou y ajouter."""

    KIND_LABEL = {"map": "🗺️ Map", "npc": "🚶 PNJ", "npc_remove": "🗑 Retrait PNJ", "player": "⚽ Joueur"}

    def __init__(self, parent: tk.Widget, items: list[dict], has_current: bool, file_name: str, on_done):
        super().__init__(parent)
        self.title("Importer un projet")
        self.geometry("720x520")
        self.transient(parent.winfo_toplevel())
        self.grab_set()
        self.items, self.on_done = items, on_done
        self.checked = [True] * len(items)
        ttk.Label(self, padding=8, wraplength=680, justify="left",
                  text=f"Projet : {file_name} — {len(items)} élément(s). Clique sur une ligne pour la cocher ou la "
                       "décocher : seuls les éléments cochés sont importés.").pack(fill="x")
        mode = ttk.Frame(self, padding=(8, 0))
        mode.pack(fill="x")
        self.var_mode = tk.StringVar(value="merge" if has_current else "replace")
        ttk.Radiobutton(mode, variable=self.var_mode, value="replace",
                        text="Remplacer mon projet actuel (reprend aussi la ROM de sortie, de départ et la sauvegarde)"
                        ).pack(anchor="w")
        ttk.Radiobutton(mode, variable=self.var_mode, value="merge",
                        text="Ajouter à mon projet actuel (les maps déjà présentes sont ignorées)").pack(anchor="w")
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="Tout cocher", command=lambda: self._set_all(True)).pack(side="left")
        ttk.Button(bar, text="Tout décocher", command=lambda: self._set_all(False)).pack(side="left", padx=6)
        self.lbl_count = ttk.Label(bar, text="")
        self.lbl_count.pack(side="left", padx=10)
        body = ttk.Frame(self, padding=(8, 0))
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=("ok", "type", "detail"), show="headings", selectmode="none")
        for c, t_, w in (("ok", "", 34), ("type", "Type", 110), ("detail", "Élément", 480)):
            self.tree.heading(c, text=t_)
            self.tree.column(c, width=w, anchor="w")
        vsb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="left", fill="y")
        self.tree.bind("<Button-1>", self._on_click)
        ttk.Button(self, text="📥 Importer", style="Accent.TButton", command=self._ok).pack(pady=8)
        self._fill()

    def _fill(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        for i, it in enumerate(self.items):
            self.tree.insert("", "end", iid=str(i), values=(
                "☑" if self.checked[i] else "☐", self.KIND_LABEL.get(it.get("kind"), it.get("kind", "?")),
                f"{it.get('title', '?')}  —  {it.get('target_desc', '')}"))
        self.lbl_count.configure(text=f"{sum(self.checked)}/{len(self.items)} coché(s)")

    def _on_click(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self.checked[int(iid)] = not self.checked[int(iid)]
            self._fill()
        return "break"

    def _set_all(self, value: bool):
        self.checked = [value] * len(self.items)
        self._fill()

    def _ok(self):
        chosen = [it for it, ok in zip(self.items, self.checked) if ok]
        if not chosen:
            messagebox.showinfo("Importer", "Aucun élément coché.", parent=self)
            return
        mode = self.var_mode.get()
        self.destroy()
        self.on_done(chosen, mode, all(self.checked))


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
class ModStudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("IE2 Mod Studio v6 — Inazuma Eleven 2 : Tempête de Feu")
        self.geometry("1500x920")
        self.minsize(1200, 780)
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color="#f3f6fb")

        self.db = GameDatabase()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.minimap_preview_img = None
        self.npc_map_preview_img = None

        # File d'attente (Queue) des elements a compiler : dicts {"kind": "map"|"player"|"npc", ...}
        self.pending_queue: list[dict[str, Any]] = []
        self.editing_queue_index: int | None = None
        self.compiling = False
        self.var_ui_mode = tk.StringVar(value="simple")
        self._advanced_grid_widgets: list[tk.Widget] = []
        self._advanced_pack_widgets: list[tuple[tk.Widget, dict[str, Any]]] = []

        self.selected_app_char = CharacterInfo(912, 979, "Olly Gammy", "Olly", 4, 97900, 466, 979, 13, 0, False)
        self.selected_npc_char = CharacterInfo(1344, 1751, "Agent gare 1", "Agent gare 1", 1, 0, 706, 1751, 45, 0, True)
        self.npc_outfit_row = self.selected_npc_char.outfit_row
        self._npc_outfit_custom = False

        self._configure_style()
        self._build_header()
        self._build_main_panes()
        self._apply_ui_mode()
        self._after_poll_logs()

        self.log("Chargement des données, portraits 64×64 et mini-corps 32×32 de la ROM originale...")
        threading.Thread(target=self._init_db_thread, daemon=True).start()

    def _configure_style(self):
        style = ttk.Style(self)
        # "clam" permet d'appliquer une palette coherente sur toutes les versions de Windows.
        if "clam" in style.theme_names():
            style.theme_use("clam")
        c = self.colors = {
            "page": "#f3f6fb", "surface": "#ffffff", "surface_alt": "#eef3fb",
            "border": "#d8e0ec", "text": "#172033", "muted": "#64748b",
            "primary": "#315efb", "primary_dark": "#2447c6", "green": "#16835b",
            "green_dark": "#106747", "danger": "#c83f49", "selection": "#dfe8ff",
        }
        style.configure(".", font=("Segoe UI", 9), background=c["page"], foreground=c["text"])
        style.configure("TFrame", background=c["surface"])
        style.configure("Surface.TFrame", background=c["surface"])
        style.configure("TLabel", background=c["surface"], foreground=c["text"])
        style.configure("Header.TLabel", background=c["surface"], foreground=c["text"],
                        font=("Segoe UI Semibold", 17))
        style.configure("Subtitle.TLabel", background=c["surface"], foreground=c["muted"],
                        font=("Segoe UI", 9))
        style.configure("HeaderBar.TFrame", background=c["surface"])
        style.configure("Section.TLabelframe", background=c["surface"], bordercolor=c["border"],
                        lightcolor=c["border"], darkcolor=c["border"], relief="solid", borderwidth=1)
        style.configure("Section.TLabelframe.Label", background=c["surface"], foreground=c["text"],
                        font=("Segoe UI Semibold", 10), padding=(4, 2))
        style.configure("TButton", background="#e8edf5", foreground=c["text"], borderwidth=0,
                        focusthickness=0, padding=(9, 6))
        style.map("TButton", background=[("active", "#dce4f0"), ("pressed", "#cfd9e8")])
        style.configure("Accent.TButton", background=c["primary"], foreground="#ffffff",
                        font=("Segoe UI Semibold", 10), padding=(12, 8))
        style.map("Accent.TButton", background=[("active", c["primary_dark"]), ("pressed", "#19399e")],
                  foreground=[("disabled", "#dce3f5")])
        style.configure("QueueCompile.TButton", background=c["green"], foreground="#ffffff",
                        font=("Segoe UI Semibold", 10), padding=(12, 10))
        style.map("QueueCompile.TButton",
                  background=[("active", c["green_dark"]), ("pressed", "#0b5038"), ("disabled", "#a8b9b2")])
        style.configure("Action.TButton", background="#edf1f7", foreground=c["text"], padding=(8, 6))
        style.map("Action.TButton", background=[("active", "#dfe6f1"), ("pressed", "#d3ddeb")])
        style.configure("TNotebook", background=c["page"], borderwidth=0, tabmargins=(0, 5, 0, 0))
        style.configure("TNotebook.Tab", background="#e4eaf3", foreground=c["muted"],
                        font=("Segoe UI Semibold", 9), padding=(14, 8), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", c["surface"]), ("active", "#edf2fa")],
                  foreground=[("selected", c["primary"]), ("active", c["text"])])
        style.configure("Treeview", background=c["surface"], fieldbackground=c["surface"],
                        foreground=c["text"], rowheight=30, borderwidth=0)
        style.configure("Treeview.Heading", background="#e9eef6", foreground="#43516a",
                        font=("Segoe UI Semibold", 9), relief="flat", padding=(5, 7))
        style.map("Treeview", background=[("selected", c["selection"])],
                  foreground=[("selected", c["text"])])
        style.map("Treeview.Heading", background=[("active", "#dde5f1")])
        style.configure("TEntry", fieldbackground=c["surface"], bordercolor=c["border"],
                        lightcolor=c["border"], darkcolor=c["border"], padding=4)
        style.configure("TCombobox", fieldbackground=c["surface"], bordercolor=c["border"], padding=3)
        style.configure("TSpinbox", fieldbackground=c["surface"], bordercolor=c["border"], padding=3)
        style.configure("TCheckbutton", background=c["surface"], foreground=c["text"], padding=2)
        style.configure("TRadiobutton", background=c["surface"], foreground=c["text"], padding=2)
        style.configure("Horizontal.TProgressbar", background=c["primary"], troughcolor="#dce4f0",
                        bordercolor="#dce4f0", lightcolor=c["primary"], darkcolor=c["primary"])
        style.layout("Modern.TNotebook", [("Notebook.client", {"sticky": "nswe"})])
        style.layout("Modern.TNotebook.Tab", [])

    def _build_header(self):
        hdr = ctk.CTkFrame(self, height=146, corner_radius=0, fg_color="#ffffff", border_width=0)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        left = ctk.CTkFrame(hdr, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=(22, 8), pady=12)
        ctk.CTkLabel(left, text="⚡ IE2 Mod Studio", anchor="w",
                     font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
                     text_color="#172033").pack(anchor="w")
        ctk.CTkLabel(left, text="Créez et assemblez votre mod Inazuma Eleven 2", anchor="w",
                     font=ctk.CTkFont(family="Segoe UI", size=12),
                     text_color="#64748b").pack(anchor="w", pady=(0, 7))

        rom_bar = ctk.CTkFrame(left, fg_color="transparent")
        rom_bar.pack(fill="x")
        ctk.CTkLabel(rom_bar, text="ROM de sortie", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#43516a").pack(side="left")
        self.var_target_rom = tk.StringVar(value="rom/build/mod_complet.nds")
        ctk.CTkEntry(rom_bar, textvariable=self.var_target_rom, width=250, height=30, corner_radius=8,
                     border_color="#d8e0ec").pack(side="left", padx=7)
        ctk.CTkButton(rom_bar, text="Choisir", width=70, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: self._browse_rom_file(self.var_target_rom, save=True)).pack(side="left")

        ctk.CTkLabel(rom_bar, text="Sauvegarde", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#43516a").pack(side="left", padx=(14, 0))
        self.var_player_save_out = tk.StringVar(value="saves/test_luca.sav")
        ctk.CTkEntry(rom_bar, textvariable=self.var_player_save_out, width=180, height=30, corner_radius=8,
                     border_color="#d8e0ec").pack(side="left", padx=7)
        ctk.CTkButton(rom_bar, text="Choisir", width=70, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: self._browse_save_file(self.var_player_save_out)).pack(side="left")

        base_bar = ctk.CTkFrame(left, fg_color="transparent")
        base_bar.pack(fill="x", pady=(5, 0))
        ctk.CTkLabel(base_bar, text="ROM de départ", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#43516a").pack(side="left")
        self.var_base_rom = tk.StringVar(value="")
        ctk.CTkEntry(base_bar, textvariable=self.var_base_rom, width=250, height=30, corner_radius=8,
                     border_color="#d8e0ec", placeholder_text="(base du projet : rom/extracted)").pack(side="left", padx=7)
        ctk.CTkButton(base_bar, text="Choisir", width=70, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: self._browse_rom_file(self.var_base_rom, save=False)).pack(side="left")
        ctk.CTkButton(base_bar, text="Base du projet", width=100, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: (self.var_base_rom.set(""), self._refresh_existing_npcs())).pack(side="left", padx=6)
        self.var_base_rom.trace_add("write", lambda *_: self._refresh_existing_npcs())

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.pack(side="right", padx=18, pady=16)
        self.ui_mode_segment = ctk.CTkSegmentedButton(
            right, values=["Simple", "Avancé"], width=170, height=32, corner_radius=8,
            command=self._on_ui_mode_segment,
        )
        self.ui_mode_segment.set("Simple")
        self.ui_mode_segment.pack(anchor="e", pady=(0, 7))
        folder_row = ctk.CTkFrame(right, fg_color="transparent")
        folder_row.pack(anchor="e")
        ctk.CTkButton(folder_row, text="ROMs", width=74, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: self._open_folder(ROOT / "rom/build")).pack(side="left", padx=3)
        ctk.CTkButton(folder_row, text="Saves", width=74, height=30, corner_radius=8,
                      fg_color="#edf1f7", hover_color="#dfe6f1", text_color="#172033",
                      command=lambda: self._open_folder(ROOT / "saves")).pack(side="left", padx=3)
        ttk.Separator(self, orient="horizontal").pack(fill="x")

    def _on_ui_mode_segment(self, value: str):
        self.var_ui_mode.set("advanced" if value == "Avancé" else "simple")
        self._apply_ui_mode()

    def _build_main_panes(self):
        paned_v = ttk.PanedWindow(self, orient="vertical")
        self.main_paned_v = paned_v
        paned_v.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # Partie haute : Gauche = Onglets de creation / Droite = File d'attente (Queue)
        paned_h = ttk.PanedWindow(paned_v, orient="horizontal")
        self.main_paned_h = paned_h
        paned_v.add(paned_h, weight=5)

        self.sidebar = ctk.CTkFrame(paned_h, width=205, corner_radius=12, fg_color="#18243b")
        self.sidebar.pack_propagate(False)
        paned_h.add(self.sidebar, weight=0)
        ctk.CTkLabel(
            self.sidebar, text="MON PROJET", anchor="w",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color="#8fa4c8",
        ).pack(fill="x", padx=18, pady=(20, 10))
        self.nav_buttons: list[ctk.CTkButton] = []
        for index, (icon, title) in enumerate((("⚽", "Joueur"), ("🗺️", "Map 3D"), ("🚶", "PNJ & dialogues"))):
            button = ctk.CTkButton(
                self.sidebar, text=f"{icon}   {title}", anchor="w", height=42, corner_radius=9,
                fg_color="transparent", hover_color="#263653", text_color="#dce6f8",
                font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
                command=lambda i=index: self._select_section(i),
            )
            button.pack(fill="x", padx=10, pady=3)
            self.nav_buttons.append(button)
        ctk.CTkFrame(self.sidebar, height=1, fg_color="#31415e").pack(fill="x", padx=14, pady=16)
        ctk.CTkLabel(
            self.sidebar, text="La compilation conserve\ntoujours la dernière ROM valide.",
            justify="left", anchor="w", text_color="#9fb0ce", font=ctk.CTkFont(size=11),
        ).pack(fill="x", padx=18)
        ctk.CTkLabel(
            self.sidebar, text="IE2 • Tempête de Feu", text_color="#667b9f", font=ctk.CTkFont(size=10),
        ).pack(side="bottom", anchor="w", padx=18, pady=18)

        self.notebook = ttk.Notebook(paned_h, style="Modern.TNotebook")
        paned_h.add(self.notebook, weight=3)

        # Chaque onglet defile en entier (le contenu depasse la hauteur de la fenetre).
        def scroll_tab(title: str):
            outer = ScrollFrame(self.notebook)
            self.notebook.add(outer, text=title)
            body = ttk.Frame(outer.body, padding=10)
            body.pack(fill="both", expand=True)
            return outer, body

        self.tab_player_outer, self.tab_player = scroll_tab(" ⚽ 1. Créer un Joueur ")
        self.tab_map_outer, self.tab_map = scroll_tab(" 🗺️ 2. Ajouter une Map 3D (Portes, Spawn & Défis) ")
        self.tab_npc_outer, self.tab_npc = scroll_tab(" 🚶 3. Placer un PNJ ")

        self._build_tab_player()
        self._build_tab_map()
        self._build_tab_npc()
        self.notebook.bind("<<NotebookTabChanged>>", self._sync_nav_from_notebook)
        self._select_section(0)

        # Panneau de droite : File d'attente (Queue)
        self.queue_panel = ctk.CTkFrame(
            paned_h, width=390, corner_radius=12, fg_color="#ffffff",
            border_width=1, border_color="#d8e0ec"
        )
        paned_h.add(self.queue_panel, weight=0)
        self.queue_title = ctk.CTkLabel(
            self.queue_panel, text="🧩  Contenu du projet", anchor="w",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"), text_color="#172033",
        )
        self.queue_title.pack(fill="x", padx=12, pady=(12, 2))
        self._build_queue_panel()

        # Bas : Console
        log_frame = ttk.LabelFrame(paned_v, text="Détails techniques de la compilation", style="Section.TLabelframe", padding=6)
        self.log_frame = log_frame
        paned_v.add(log_frame, weight=1)

        btn_bar = ttk.Frame(log_frame)
        btn_bar.pack(fill="x", pady=(0, 4))
        self.lbl_status = ttk.Label(btn_bar, text="Prêt.", font=("Segoe UI", 9, "bold"))
        self.lbl_status.pack(side="left")
        ttk.Button(btn_bar, text="Effacer la console", command=self._clear_log).pack(side="right")

        row_prog = ttk.Frame(log_frame)
        row_prog.pack(fill="x", pady=(0, 4))
        self.progress = ttk.Progressbar(row_prog, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True)
        self.lbl_progress = ttk.Label(row_prog, text="Aucune compilation en cours.", width=58, anchor="w")
        self.lbl_progress.pack(side="left", padx=(8, 0))
        self._prog_total = 1
        self._prog_done = 0

        self.txt_log = scrolledtext.ScrolledText(
            log_frame, height=6, font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4", insertbackground="white"
        )
        self.txt_log.pack(fill="both", expand=True)

    def _select_section(self, index: int):
        if hasattr(self, "notebook") and self.notebook.tabs():
            self.notebook.select(index)
        for i, button in enumerate(getattr(self, "nav_buttons", [])):
            button.configure(fg_color="#315efb" if i == index else "transparent")

    def _sync_nav_from_notebook(self, _event=None):
        try:
            self._select_section(self.notebook.index(self.notebook.select()))
        except (tk.TclError, ValueError):
            pass

    def _apply_ui_mode(self):
        """Masque la plomberie du format DS en mode simple, sans changer les valeurs du projet."""
        advanced = self.var_ui_mode.get() == "advanced"
        if hasattr(self, "ui_mode_segment"):
            self.ui_mode_segment.set("Avancé" if advanced else "Simple")
        for widget in self._advanced_grid_widgets:
            try:
                widget.grid() if advanced else widget.grid_remove()
            except tk.TclError:
                pass
        for widget, pack_opts in self._advanced_pack_widgets:
            try:
                if advanced:
                    if not widget.winfo_manager():
                        widget.pack(**pack_opts)
                else:
                    widget.pack_forget()
            except tk.TclError:
                pass
        if hasattr(self, "main_paned_v") and hasattr(self, "log_frame"):
            panes = tuple(str(p) for p in self.main_paned_v.panes())
            present = str(self.log_frame) in panes
            if advanced and not present:
                self.main_paned_v.add(self.log_frame, weight=1)
            elif not advanced and present:
                self.main_paned_v.forget(self.log_frame)
        if hasattr(self, "queue_title"):
            self.queue_title.configure(
                text="🧩 Contenu du projet" if not advanced else "🧩 Contenu du projet — détails avancés"
            )

    # -----------------------------------------------------------------------
    # PANNEAU DROIT : FILE D'ATTENTE (QUEUE)
    # -----------------------------------------------------------------------
    def _build_queue_panel(self):
        ttk.Label(
            self.queue_panel,
            text=(
                "Le contenu final de votre mod apparaît ici.\n"
                "Double-cliquez sur un élément pour le modifier."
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
        self.tree_queue = ttk.Treeview(tree_frame, columns=cols, show="tree headings", selectmode="browse", height=8)
        self.tree_queue.heading("#0", text="Projet")
        self.tree_queue.column("#0", width=118, stretch=True)
        self.tree_queue.heading("type", text="Type")
        self.tree_queue.heading("summary", text="Élément")
        self.tree_queue.heading("target", text="Destination / Détails")
        self.tree_queue.column("type", width=56, stretch=False)
        self.tree_queue.column("summary", width=90, stretch=True)
        self.tree_queue.column("target", width=110, stretch=True)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree_queue.yview)
        self.tree_queue.configure(yscrollcommand=vsb.set)
        self.tree_queue.tag_configure("project", background="#e9efff", foreground="#2447c6",
                                      font=("Segoe UI Semibold", 9))
        self.tree_queue.tag_configure("map", background="#f4f7ff")
        self.tree_queue.tag_configure("player", background="#f7fbf8")
        self.tree_queue.tag_configure("npc", background="#ffffff")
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
            btn_row2, text="📂 Charger / Importer Projet (.json)", style="Action.TButton", command=self._on_queue_load_json
        ).pack(side="left", fill="x", expand=True, padx=(2, 0))

        ttk.Button(
            self.queue_panel, text="✅ Vérifier le projet", style="Action.TButton",
            command=self._on_validate_project,
        ).pack(fill="x", pady=(3, 0))

        ttk.Separator(self.queue_panel, orient="horizontal").pack(fill="x", pady=8)

        self.btn_compile_all = ttk.Button(
            self.queue_panel,
            text="🚀 Vérifier et construire la ROM (0 élément)",
            style="QueueCompile.TButton",
            command=self._on_compile_queue,
        )
        self.btn_compile_all.pack(fill="x", pady=(0, 4))

        compact_progress = ttk.Frame(self.queue_panel)
        compact_progress.pack(fill="x", pady=(1, 5))
        self.simple_progress = ttk.Progressbar(compact_progress, mode="determinate", maximum=100)
        self.simple_progress.pack(fill="x")
        self.simple_progress_label = ttk.Label(
            compact_progress, text="Projet prêt à être vérifié.", anchor="w", font=("Segoe UI", 8)
        )
        self.simple_progress_label.pack(fill="x", pady=(2, 0))

        self.lbl_project_health = tk.Label(
            self.queue_panel, text="Ajoutez une map, un joueur ou un PNJ.",
            bg="#eef4ff", fg="#1a365d", justify="left", anchor="w",
            font=("Segoe UI", 8, "bold"), padx=7, pady=5,
        )
        self.lbl_project_health.pack(fill="x", pady=(0, 6))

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
        self._advanced_pack_widgets.append((sub_btns, {"fill": "x"}))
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

        f_cal = ttk.LabelFrame(left, text="2. Minimap (PNG 256×256) & Calibration de l'Échelle", style="Section.TLabelframe", padding=6)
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

        row_ds = ttk.Frame(f_cal)
        row_ds.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Label(row_ds, text="🎨 Rendu DS (15 couleurs) :", font=("Segoe UI", 8, "bold")).pack(side="left")
        self.var_minimap_mode = tk.StringVar(value=minimap_ds.DEFAULT_MODE)
        for val, txt in minimap_ds.MODES:
            ttk.Radiobutton(row_ds, text=txt.split(" (")[0], value=val,
                            variable=self.var_minimap_mode).pack(side="left", padx=4)
        self.var_minimap_preview = tk.BooleanVar(value=True)
        ttk.Checkbutton(row_ds, text="👁 Aperçu exact DS", variable=self.var_minimap_preview).pack(side="left", padx=8)
        self.lbl_ds_info = ttk.Label(f_cal, text="", font=("Segoe UI", 8), foreground="#555555", wraplength=520,
                                     justify="left")
        self.lbl_ds_info.grid(row=4, column=0, columnspan=3, sticky="w", pady=(2, 0))
        self.var_minimap_mode.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        self.var_minimap_preview.trace_add("write", lambda *_: self._refresh_all_map_canvases())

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
                "• L'Origine (X=128, Y=136) sert uniquement à aligner le centre (0,0) de Blender sur l'image 256×256 de la minimap (celle du jeu) :\n"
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

        self.connections = load_connections()
        ttk.Label(f_doors, text=f"🔗 Connexion ({len(self.connections)} dispos, tape pour filtrer) :").grid(
            row=0, column=0, sticky="w", pady=2)
        self.var_entry_connection = tk.StringVar(value=self.connections[0][3])
        self.cb_conn = ttk.Combobox(
            f_doors,
            textvariable=self.var_entry_connection,
            values=[c[3] for c in self.connections],
            height=18,
        )
        self.cb_conn.grid(row=0, column=1, sticky="ew", padx=4, pady=2)
        self.cb_conn.bind("<<ComboboxSelected>>", lambda _e: self._apply_connection_preset())
        self.cb_conn.bind("<KeyRelease>", self._filter_connections)

        def num_row(parent, row, title, specs):
            ttk.Label(parent, text=title, font=("Segoe UI", 8, "bold")).grid(row=row, column=0, sticky="w", pady=1)
            bar = ttk.Frame(parent)
            bar.grid(row=row, column=1, sticky="w", padx=4, pady=1)
            out = []
            for lbl, val in specs:
                ttk.Label(bar, text=lbl).pack(side="left", padx=(4, 1))
                v = tk.DoubleVar(value=val)
                ttk.Entry(bar, textvariable=v, width=7).pack(side="left")
                out.append(v)
            return out

        ttk.Label(f_doors, text="Map reliée (nom) / N° porte :", font=("Segoe UI", 8, "bold")).grid(row=1, column=0, sticky="w", pady=1)
        row_em = ttk.Frame(f_doors)
        row_em.grid(row=1, column=1, sticky="w", padx=4, pady=1)
        self.var_entry_map = tk.StringVar(value=self.connections[0][0])
        ttk.Entry(row_em, textvariable=self.var_entry_map, width=10).pack(side="left")
        ttk.Label(row_em, text="  Porte n° :").pack(side="left")
        self.var_entry_door = tk.IntVar(value=self.connections[0][1])
        ttk.Spinbox(row_em, from_=0, to=99, textvariable=self.var_entry_door, width=4).pack(side="left", padx=2)
        ttk.Label(row_em, text="(ex. mr10b05 ou une autre map custom mr99i05)", font=("Segoe UI", 8)).pack(side="left", padx=6)

        self.var_map_spawn_x, self.var_map_spawn_y, self.var_map_spawn_z = num_row(
            f_doors, 2, "🟢 Spawn d'arrivée (Y=0 : sol auto) :", [("X", -0.03), ("Y", 0.0), ("Z", 19.15)])
        self.var_map_door_x, self.var_map_door_y, self.var_map_door_z = num_row(
            f_doors, 3, "🚪 Porte de sortie (position, Y=0 : auto) :", [("X", 0.0), ("Y", 0.0), ("Z", 22.5)])
        self.var_map_door_lx, self.var_map_door_ly, self.var_map_door_lz = num_row(
            f_doors, 4, "📏 Porte de sortie (taille) :", [("Larg. X", 24.0), ("Haut. Y", 4.0), ("Prof. Z", 3.0)])
        _r0 = self.connections[0][2]
        self.var_ret_x, self.var_ret_y, self.var_ret_z = num_row(
            f_doors, 5, "↩️ Spawn de retour (dans la map reliée) :",
            [("X", _r0[0]), ("Y", _r0[1]), ("Z", _r0[2])])

        row_btn = ttk.Frame(f_doors)
        row_btn.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        ttk.Button(row_btn, text="🎯 Spawn devant la porte", command=self._auto_spawn_before_door).pack(side="left", padx=2)
        ttk.Button(row_btn, text="↔️ Porte pleine largeur", command=self._door_full_width).pack(side="left", padx=2)
        ttk.Button(row_btn, text="♻️ Valeurs par défaut", command=self._reset_doors_defaults).pack(side="left", padx=2)

        # Section 3b : portes supplementaires
        f_extra = ttk.LabelFrame(
            left, text="3b. Portes supplémentaires (ex. porte du collège) — plusieurs possibles",
            style="Section.TLabelframe", padding=6,
        )
        f_extra.pack(fill="x", pady=(0, 4))
        f_extra.columnconfigure(1, weight=1)
        self.extra_doors: list[dict[str, Any]] = []
        self.tree_doors = ttk.Treeview(
            f_extra, columns=("n", "dest", "pos", "taille", "arrivee", "retour"), show="headings", height=3)
        for col, txt, w in (("n", "#", 24), ("dest", "Mène à", 70), ("pos", "Position X / Z", 100),
                            ("taille", "Taille L×P", 70), ("arrivee", "Arrivée X / Z", 100), ("retour", "Retour", 90)):
            self.tree_doors.heading(col, text=txt)
            self.tree_doors.column(col, width=w, anchor="w")
        self.tree_doors.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.tree_doors.bind("<<TreeviewSelect>>", self._on_extra_door_select)

        ttk.Label(f_extra, text="🔗 Connexion (remplit la suite) :").grid(row=1, column=0, sticky="w", pady=2)
        self.var_xd_conn = tk.StringVar(value="")
        self.cb_xd_conn = ttk.Combobox(f_extra, textvariable=self.var_xd_conn,
                                       values=[c[3] for c in self.connections], height=18)
        self.cb_xd_conn.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        self.cb_xd_conn.bind("<<ComboboxSelected>>", lambda _e: self._xd_apply_connection())
        self.cb_xd_conn.bind("<KeyRelease>", self._xd_filter_connections)

        ttk.Label(f_extra, text="Map reliée / porte à rediriger :", font=("Segoe UI", 8, "bold")).grid(
            row=2, column=0, sticky="w", pady=1)
        row_xd = ttk.Frame(f_extra)
        row_xd.grid(row=2, column=1, sticky="w", padx=4, pady=1)
        self.var_xd_dest = tk.StringVar(value="mr07b01")
        ttk.Entry(row_xd, textvariable=self.var_xd_dest, width=10).pack(side="left")
        ttk.Label(row_xd, text="  Porte n° (-1 = pas de retour) :").pack(side="left")
        self.var_xd_back = tk.IntVar(value=-1)
        ttk.Spinbox(row_xd, from_=-1, to=99, textvariable=self.var_xd_back, width=4).pack(side="left", padx=2)

        self.var_xd_x, self.var_xd_y, self.var_xd_z = num_row(
            f_extra, 3, "🚪 Porte (position, Y=0 : auto) :", [("X", 0.0), ("Y", 0.0), ("Z", 0.0)])
        self.var_xd_lx, self.var_xd_ly, self.var_xd_lz = num_row(
            f_extra, 4, "📏 Porte (taille) :", [("Larg. X", 3.0), ("Haut. Y", 3.0), ("Prof. Z", 3.0)])
        self.var_xd_ax, self.var_xd_ay, self.var_xd_az = num_row(
            f_extra, 5, "➡️ Arrivée dans la map reliée :", [("X", 0.0), ("Y", 0.0), ("Z", 0.0)])
        self.var_xd_bx, self.var_xd_by, self.var_xd_bz = num_row(
            f_extra, 6, "↩️ Arrivée chez toi au retour :", [("X", 0.0), ("Y", 0.0), ("Z", 0.0)])
        row_xb = ttk.Frame(f_extra)
        row_xb.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        ttk.Button(row_xb, text="➕ Ajouter / mettre à jour", command=self._on_extra_door_add).pack(side="left", padx=2)
        ttk.Button(row_xb, text="🗑 Supprimer", command=self._on_extra_door_del).pack(side="left", padx=2)
        ttk.Button(row_xb, text="📍 Placer sur la minimap",
                   command=lambda: self.var_map_click_mode.set("xdoor")).pack(side="left", padx=2)
        ttk.Button(row_xb, text="Nouvelle", command=self._xd_clear_selection).pack(side="left", padx=2)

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
        self.var_custom_map_slot = tk.StringVar(value=AUTO_SLOT)
        self.cb_slot = ttk.Combobox(
            f_out, textvariable=self.var_custom_map_slot, state="readonly",
            values=[AUTO_SLOT] + [label for _, _, label in CUSTOM_MAP_SLOTS]
        )
        self.cb_slot.grid(row=0, column=1, sticky="ew", padx=4, pady=1)
        self.cb_slot.bind("<<ComboboxSelected>>", lambda _e: self._on_slot_selected())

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

        # Le mode simple conserve les choix utiles et les cartes interactives.
        # Les chemins internes, calibrations et coordonnees numeriques restent disponibles en mode avance.
        for row in (2, 3):
            self._advanced_grid_widgets.extend(f_src.grid_slaves(row=row))
        # La calibration reste visible : tant qu'elle n'est pas automatique, elle est necessaire meme en mode simple.
        self._advanced_grid_widgets.append(info_box)
        for row in range(1, 6):
            self._advanced_grid_widgets.extend(f_doors.grid_slaves(row=row))
        for row in range(2, 7):
            self._advanced_grid_widgets.extend(f_extra.grid_slaves(row=row))
        self._advanced_grid_widgets.extend(f_out.grid_slaves(row=0))

        right = ttk.Frame(cols)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        f_prev = ttk.LabelFrame(
            right, text="Aperçu Interactif de la Minimap (Cliquez pour placer !)", style="Section.TLabelframe", padding=8
        )
        f_prev.pack(fill="x")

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
            rb_row, text="➕ Porte suppl.", value="xdoor", variable=self.var_map_click_mode
        ).pack(side="left", padx=(0, 6))
        ttk.Radiobutton(
            rb_row, text="🎯 Origine (0,0)", value="origin", variable=self.var_map_click_mode
        ).pack(side="left")

        self.canvas_minimap = ZoomCanvas(f_prev, self._refresh_all_map_canvases)
        self.canvas_minimap.toolbar(f_prev).pack(fill="x")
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

        f_entry = ttk.LabelFrame(
            right, text="Aperçu de la map reliée (clic = placer le point d'arrivée)",
            style="Section.TLabelframe", padding=6,
        )
        f_entry.pack(fill="both", expand=True, pady=(6, 0))
        self.var_prev_mode = tk.StringVar(value="main")
        row_pm = ttk.Frame(f_entry)
        row_pm.pack(fill="x", pady=(0, 3))
        ttk.Label(row_pm, text="Aperçu de :", font=("Segoe UI", 8, "bold")).pack(side="left")
        ttk.Radiobutton(row_pm, text="Connexion principale", value="main",
                        variable=self.var_prev_mode).pack(side="left", padx=4)
        ttk.Radiobutton(row_pm, text="Porte supplémentaire (formulaire 3b)", value="extra",
                        variable=self.var_prev_mode).pack(side="left", padx=4)
        self.canvas_entry = tk.Canvas(f_entry, width=256, height=256, bg="#252526", highlightthickness=1, cursor="crosshair")
        self.canvas_entry.pack()
        self.canvas_entry.bind("<Button-1>", self._on_click_entry_preview)
        self.canvas_entry.bind("<B1-Motion>", self._on_click_entry_preview)
        self.lbl_entry_info = ttk.Label(f_entry, text="", justify="left", font=("Segoe UI", 8), wraplength=330)
        self.lbl_entry_info.pack(anchor="w", pady=(4, 0))
        try:
            self.conn_db = json.loads((ROOT / "rom/export/map_connections.json").read_text(encoding="utf-8"))
        except Exception:
            self.conn_db = {}
        self._entry_calib = None

        self.var_entry_map.trace_add("write", lambda *_: self.var_prev_mode.set("main"))
        self.var_xd_dest.trace_add("write", lambda *_: self.var_prev_mode.set("extra"))
        for v in (
            self.var_entry_map, self.var_entry_door, self.var_ret_x, self.var_ret_z,
            self.var_prev_mode, self.var_xd_dest, self.var_xd_back, self.var_xd_ax, self.var_xd_az,
            self.var_orig_x, self.var_orig_y, self.var_scale_x, self.var_scale_z,
            self.var_map_spawn_x, self.var_map_spawn_z, self.var_map_door_x, self.var_map_door_z, self.var_map_door_lx,
            self.var_map_door_lz, self.var_xd_x, self.var_xd_z, self.var_xd_lx, self.var_xd_lz,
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

        self.canvas_npc_map = ZoomCanvas(left, self._refresh_all_map_canvases)
        self.canvas_npc_map.toolbar(left).pack(fill="x")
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
        ttk.Label(dir_bar, text="(constaté en jeu : 0°=Est, 180°=Ouest, 270°=Nord ; 90°=Sud d'après la logique)", font=("Segoe UI", 8)).pack(side="left")

        ttk.Label(left, text="Occupants de cette map (ROM + File d'attente, max 20 PNJ) :", font=("Segoe UI", 9, "bold")).pack(
            anchor="w", pady=(8, 2)
        )
        list_row = ttk.Frame(left)
        list_row.pack(fill="both", expand=True)
        self.lst_existing_npcs = tk.Listbox(list_row, height=4, font=("Consolas", 8))
        self.lst_existing_npcs.pack(side="left", fill="both", expand=True)
        btn_col = ttk.Frame(list_row)
        btn_col.pack(side="right", padx=(4, 0), anchor="n")
        ttk.Button(btn_col, text="🔄", width=3, command=self._refresh_existing_npcs).pack(anchor="n")
        ttk.Button(btn_col, text="🗑", width=3, command=self._on_remove_occupant).pack(anchor="n", pady=(3, 0))
        self._occupant_refs: list[tuple | None] = []

        self.var_npc_x.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        self.var_npc_z.trace_add("write", lambda *_: self._refresh_all_map_canvases())
        self.var_npc_dir.trace_add("write", lambda *_: self._refresh_all_map_canvases())

        # Colonne droite : Choix visuel du PNJ + Dialogue + Ajout a la file
        right = ttk.LabelFrame(
            frame, text="2. Choix du PNJ (Mini-Corps Map 32×32) & Dialogue", style="Section.TLabelframe", padding=10
        )
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.columnconfigure(0, weight=1)

        npc_block = ttk.Frame(right)
        npc_block.grid(row=0, column=0, sticky="ew")
        npc_pick_row = ttk.Frame(npc_block)
        npc_pick_row.pack(fill="x", pady=(0, 8))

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
        self.btn_npc_head = ttk.Button(
            npc_info,
            text="🙂 Choisir la TÊTE (visage, cheveux, peau)...",
            style="Action.TButton",
            command=self._open_npc_grid,
        )
        self.btn_npc_head.pack(anchor="w")

        outfit_row = ttk.Frame(npc_block)
        outfit_row.pack(fill="x", pady=(0, 8))
        self.lbl_npc_outfit_img = tk.Label(outfit_row, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_npc_outfit_img.pack(side="left", padx=(0, 6))
        outfit_info = ttk.Frame(outfit_row)
        outfit_info.pack(side="left", fill="x", expand=True)
        ttk.Label(outfit_info, text="Résultat (tête + tenue) — aperçu hors match :", font=("Segoe UI", 8)).pack(anchor="w")
        self.lbl_npc_outfit = ttk.Label(outfit_info, text="", font=("Segoe UI", 9, "bold"))
        self.lbl_npc_outfit.pack(anchor="w", pady=(0, 2))
        self.lbl_npc_outfit_note = ttk.Label(outfit_info, text="", font=("Segoe UI", 8), foreground="#555555",
                                             wraplength=300, justify="left")
        self.lbl_npc_outfit_note.pack(anchor="w", pady=(0, 4))
        self.btn_npc_outfit = ttk.Button(
            outfit_info,
            text="👕 Choisir la TENUE (type de corps)...",
            style="Action.TButton",
            command=self._open_npc_outfit_grid,
        )
        self.btn_npc_outfit.pack(anchor="w")

        self.var_npc_create_new = tk.BooleanVar(value=True)
        row_new = ttk.Frame(npc_block)
        row_new.pack(fill="x")
        ttk.Label(row_new, text="Type de PNJ (ce choix change les options) :", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        ttk.Radiobutton(
            row_new, variable=self.var_npc_create_new, value=False,
            text="Personnage EXISTANT, tel quel (apparence d'origine : sprites complets possibles)",
        ).pack(anchor="w")
        ttk.Radiobutton(
            row_new, variable=self.var_npc_create_new, value=True,
            text="Apparence COMPOSÉE (une tête + une tenue au choix) — occupe l'une des 51 places de PNJ qui parlent",
        ).pack(anchor="w")
        self.lbl_npc_mode_note = ttk.Label(row_new, text="", font=("Segoe UI", 8), foreground="#555555",
                                           wraplength=480, justify="left")
        self.lbl_npc_mode_note.pack(anchor="w", pady=(2, 0))
        self.row_npc_name = ttk.Frame(row_new)
        self.row_npc_name.pack(anchor="w", pady=(3, 0))
        ttk.Label(self.row_npc_name, text="Nom du nouveau PNJ :").pack(side="left")
        self.var_npc_name = tk.StringVar(value="Passant")
        ttk.Entry(self.row_npc_name, textvariable=self.var_npc_name, width=22).pack(side="left", padx=6)
        self.var_npc_create_new.trace_add("write", lambda *_: self._on_npc_mode())
        self._on_npc_mode()

        self.var_npc_use_dlg = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            right,
            text="Donner un dialogue personnalisé à ce PNJ (décochez pour garder son texte d'origine)",
            variable=self.var_npc_use_dlg,
        ).grid(row=1, column=0, sticky="w", pady=(6, 4))

        ttk.Label(
            right,
            text="Dialogue : une ou plusieurs BULLES (max 3 lignes de 44 caractères, accents français OK) :",
        ).grid(row=2, column=0, sticky="w", pady=2)
        dlg_box = ttk.Frame(right)
        dlg_box.grid(row=3, column=0, sticky="ew", pady=4)
        dlg_box.columnconfigure(0, weight=1)
        self.npc_bubbles: list[dict[str, str]] = [
            {"who": "npc", "text": "Bienvenue dans la rue d'Inazuma !\nLa gare est ouverte."}]
        self.tree_bubbles = ttk.Treeview(dlg_box, columns=("n", "who", "text"), show="headings", height=4,
                                         selectmode="browse")
        for c, t_, w in (("n", "#", 26), ("who", "Qui parle", 110), ("text", "Texte", 260)):
            self.tree_bubbles.heading(c, text=t_)
            self.tree_bubbles.column(c, width=w, anchor="w")
        self.tree_bubbles.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.tree_bubbles.bind("<<TreeviewSelect>>", lambda _e: self._on_bubble_select())
        bar_b = ttk.Frame(dlg_box)
        bar_b.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 3))
        self.var_bubble_who = tk.StringVar(value=BUBBLE_SPEAKERS[0][1])
        cb_who = ttk.Combobox(bar_b, textvariable=self.var_bubble_who, state="readonly", width=26,
                              values=[lbl for _, lbl in BUBBLE_SPEAKERS])
        cb_who.pack(side="left")
        cb_who.bind("<<ComboboxSelected>>", lambda _e: self._on_bubble_edit())
        ttk.Button(bar_b, text="➕ Bulle", width=8, command=self._on_bubble_add).pack(side="left", padx=(6, 2))
        ttk.Button(bar_b, text="🗑", width=3, command=self._on_bubble_del).pack(side="left", padx=2)
        ttk.Button(bar_b, text="⬆", width=3, command=lambda: self._on_bubble_move(-1)).pack(side="left", padx=2)
        ttk.Button(bar_b, text="⬇", width=3, command=lambda: self._on_bubble_move(1)).pack(side="left", padx=2)
        self.txt_npc_dlg = tk.Text(dlg_box, height=3, width=42, font=("Consolas", 10))
        self.txt_npc_dlg.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.txt_npc_dlg.bind("<KeyRelease>", lambda _e: self._on_bubble_edit())
        self._refresh_bubbles(select=0)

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

    def _slot_label(self, map_name: str, title: str | None = None) -> str:
        _, a, default = next(x for x in CUSTOM_MAP_SLOTS if x[0] == map_name)
        if title is None:
            q = self._get_queued_map_item(map_name)
            title = q["map_title"] if q else None
        return f"{map_name} (A={a}) — {title}" if title else default

    def _refresh_slot_labels(self):
        """Les libelles des slots et des connexions affichent le nom donne a chaque map en file."""
        if not hasattr(self, "cb_slot"):
            return
        cur_raw = self.var_custom_map_slot.get()
        self.cb_slot.configure(values=[AUTO_SLOT] + [self._slot_label(m) for m, _, _ in CUSTOM_MAP_SLOTS])
        if cur_raw != AUTO_SLOT:
            self.var_custom_map_slot.set(self._slot_label(cur_raw.split()[0]))
        queued = [x["dest_map"] for x in self.pending_queue if x["kind"] == "map"]
        if hasattr(self, "cb_recruit_map"):
            self.cb_recruit_map.configure(values=queued or ["mr99i04"])
        if hasattr(self, "cb_npc_map"):
            self.cb_npc_map.configure(values=queued + ["mr99i03"] if queued else ["mr99i04", "mr99i03"])
        # Connexions vers les maps custom en file d'attente (une entree par map, porte 8)
        self.connections = [c for c in self.connections if not c[0].startswith("mr99i")]
        for x in self.pending_queue:
            if x["kind"] == "map":
                m = x["dest_map"]
                self.connections.append(
                    (m, 8, (0.0, 0.0, 19.15), f"{m} (Porte 8) — Ma map custom « {x['map_title']} »"))
        self.cb_conn.configure(values=[c[3] for c in self.connections])
        if hasattr(self, "cb_xd_conn"):
            self.cb_xd_conn.configure(values=[c[3] for c in self.connections])
        sel = self.var_entry_map.get()
        for m, d, r, lbl in self.connections:
            if m == sel and d == self.var_entry_door.get():
                self.var_entry_connection.set(lbl)
                break

    def _next_free_slot(self) -> tuple[str, int]:
        used = {x["dest_map"] for x in self.pending_queue if x["kind"] == "map"}
        for m, a, _ in CUSTOM_MAP_SLOTS:
            if m not in used:
                return m, a
        raise RuntimeError("Tous les emplacements de maps custom sont utilisés")

    def _on_slot_selected(self):
        if self.var_custom_map_slot.get() == AUTO_SLOT:
            return
        q = self._get_queued_map_item(self.var_custom_map_slot.get().split()[0])
        if q:
            self.var_map_title.set(q["map_title"])

    def _refresh_queue_ui(self):
        for row in self.tree_queue.get_children():
            self.tree_queue.delete(row)

        self.tree_queue.insert("", "end", iid="project", text="Mon mod", open=True, tags=("project",),
                               values=("", f"{len(self.pending_queue)} élément(s)", ""))
        map_nodes: dict[str, str] = {}
        for idx, item in enumerate(self.pending_queue):
            if item["kind"] != "map":
                continue
            iid = f"item:{idx}"
            map_nodes[item["dest_map"]] = iid
            self.tree_queue.insert("project", "end", iid=iid, text=f"🗺️ {item['map_title']}", open=True, tags=("map",),
                                   values=("Map", item["dest_map"], item["target_desc"]))

        loose_groups = {
            "player": ("group:players", "⚽ Joueurs"),
            "npc": ("group:npcs", "🚶 PNJ sans map du projet"),
            "npc_remove": ("group:npcrm", "🗑 Retraits de PNJ sans map du projet"),
        }
        for idx, item in enumerate(self.pending_queue):
            kind = item["kind"]
            if kind == "map":
                continue
            target = item.get("target_map") if kind in ("npc", "npc_remove") else item.get("custom_map")
            parent = map_nodes.get(target)
            if parent is None:
                group_iid, group_text = loose_groups[kind]
                if not self.tree_queue.exists(group_iid):
                    self.tree_queue.insert("project", "end", iid=group_iid, text=group_text, open=True)
                parent = group_iid
            icon = {"npc": "🚶", "npc_remove": "🗑"}.get(kind, "⚽")
            label = {"npc": "PNJ", "npc_remove": "Retrait PNJ"}.get(kind, "Joueur")
            self.tree_queue.insert(parent, "end", iid=f"item:{idx}", text=f"{icon} {item['title']}", tags=(kind,),
                                   values=(label, "", item["target_desc"]))

        n = len(self.pending_queue)
        self.btn_compile_all.configure(
            text=f"🚀 Vérifier et construire la ROM ({n} élément{'s' if n > 1 else ''})",
            state="disabled" if self.compiling else "normal",
        )
        self._refresh_existing_npcs()
        self._refresh_slot_labels()
        self._refresh_project_health()

    def _refresh_project_health(self):
        if not hasattr(self, "lbl_project_health"):
            return
        maps = [x for x in self.pending_queue if x.get("kind") == "map"]
        players = [x for x in self.pending_queue if x.get("kind") == "player"]
        npcs = [x for x in self.pending_queue if x.get("kind") == "npc"]
        doors = sum(1 + len(x.get("extra_doors", [])) for x in maps)
        errors = self._validate_project() if self.pending_queue else []
        summary = (
            f"{len(maps)} map(s) • {doors} porte(s) • "
            f"{len(npcs)} PNJ • {len(players)} joueur(s)"
        )
        if not self.pending_queue:
            self.lbl_project_health.configure(
                text="Ajoutez une map, un joueur ou un PNJ.", bg="#eef4ff", fg="#1a365d")
        elif errors:
            self.lbl_project_health.configure(
                text=f"⚠ {summary}\n{len(errors)} point(s) à corriger avant la compilation.",
                bg="#fff3cd", fg="#856404")
        else:
            self.lbl_project_health.configure(
                text=f"✓ {summary}\nProjet prêt à construire.", bg="#e6ffed", fg="#276749")

    def _selected_queue_index(self) -> int | None:
        sel = self.tree_queue.selection()
        if not sel or not sel[0].startswith("item:"):
            return None
        try:
            return int(sel[0].split(":", 1)[1])
        except ValueError:
            return None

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
        editing = self.editing_queue_index
        if slot_label == AUTO_SLOT:
            if editing is not None and self.pending_queue[editing]["kind"] == "map":
                dest_map = self.pending_queue[editing]["dest_map"]
                dest_a = next(a for m, a, _ in CUSTOM_MAP_SLOTS if m == dest_map)
            else:
                try:
                    dest_map, dest_a = self._next_free_slot()
                except RuntimeError as exc:
                    messagebox.showerror("Emplacements", str(exc))
                    return
        else:
            dest_map, dest_a, _ = next((m, a, l) for m, a, l in CUSTOM_MAP_SLOTS if slot_label.startswith(m))
        map_title = self.var_map_title.get().strip() or "Nouvelle rue"

        conn_label = self.var_entry_connection.get()
        entry_map = self.var_entry_map.get().strip()
        if not re.fullmatch(r"mr\d\d[a-z]\d\d", entry_map):
            messagebox.showerror("Map reliée", f"Nom de map invalide : '{entry_map}'\n(format attendu : mr10b05)")
            return
        if entry_map == dest_map:
            messagebox.showerror("Map reliée", "Une map ne peut pas être reliée à elle-même.")
            return
        try:
            entry_door = int(self.var_entry_door.get())
            ret_xyz = (float(self.var_ret_x.get()), float(self.var_ret_y.get()), float(self.var_ret_z.get()))
            spawn_x = float(self.var_map_spawn_x.get())
            spawn_y = float(self.var_map_spawn_y.get())
            spawn_z = float(self.var_map_spawn_z.get())
            door_x = float(self.var_map_door_x.get())
            door_y = float(self.var_map_door_y.get())
            door_z = float(self.var_map_door_z.get())
            door_lx = float(self.var_map_door_lx.get())
            door_ly = float(self.var_map_door_ly.get())
            door_lz = float(self.var_map_door_lz.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Portes / Spawn", "Une valeur numérique de la section 3 est invalide.")
            return
        # Le spawn ne doit pas etre dans la zone de la porte, sinon on ressort aussitot.
        if (abs(spawn_x - door_x) <= door_lx / 2 and abs(spawn_z - door_z) <= door_lz / 2
                and abs(spawn_y - door_y) <= door_ly):
            if not messagebox.askyesno(
                "Spawn dans la porte",
                "Le point de spawn est à l'intérieur de la zone de la porte de sortie :\n"
                "Mark ressortirait immédiatement.\n\nAjouter quand même ?",
            ):
                return
        enable_enc = bool(self.var_enable_encounters.get())

        item = {
            "kind": "map",
            "title": f"{dest_map} ({map_title})",
            "target_desc": f"<-> {entry_map}" + (f" (+{len(self.extra_doors)} porte(s))" if self.extra_doors else "")
                           + f" • {'⚽ Défis' if enable_enc else 'Sans défis'}",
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
            "spawn_y": spawn_y,
            "spawn_z": spawn_z,
            "door_x": door_x,
            "door_y": door_y,
            "door_z": door_z,
            "door_lx": door_lx,
            "door_ly": door_ly,
            "door_lz": door_lz,
            "enable_encounters": enable_enc,
            "minimap_mode": self.var_minimap_mode.get(),
            "extra_doors": [dict(d) for d in self.extra_doors],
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
        self.var_custom_map_slot.set(AUTO_SLOT)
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
            bubbles = [dict(b) for b in self.npc_bubbles]
            dlg_text = bubbles[0]["text"].strip() if bubbles else ""
            create_new = bool(self.var_npc_create_new.get())
            npc_name = self.var_npc_name.get().strip() or "Passant"
            outfit_row = self.npc_outfit_row
            if create_new and len(npc_name) > 30:
                raise ValueError("Le nom du nouveau PNJ est trop long (30 caractères maximum).")
            if create_new and self.db.is_full_sprite(self.selected_npc_char):
                raise ValueError(
                    f"« {char_name} » a un sprite complet (tête et corps dans une même image) : on ne peut pas le "
                    "composer. Choisis une autre tête, ou le type « Personnage existant ».")
            if not create_new and use_dlg and not 1280 <= char_id <= 1791:
                raise ValueError(
                    f"« {char_name} » (ID {char_id}) est hors de la plage 1280-1791 : le jeu ne déclenche pas de "
                    "dialogue personnalisé pour lui. Décoche le dialogue personnalisé, ou choisis « Apparence "
                    "composée » avec sa tête et sa tenue.")
            if not create_new and char_id == 1 and not messagebox.askyesno(
                "Mark Evans",
                "Mark Evans est le joueur : le placer comme PNJ te téléporte à sa position.\n\n"
                "Continuer quand même ? (Pour un PNJ qui lui ressemble, coche « Créer un NOUVEAU personnage ».)",
            ):
                return
            if use_dlg:
                for k, b in enumerate(bubbles, 1):
                    text = b["text"].strip()
                    if not text:
                        raise ValueError(f"La bulle {k} est vide.")
                    for line in text.split("\n"):
                        if len(line) > 44:
                            raise ValueError(f"Bulle {k} : ligne trop longue ({len(line)} > 44 caractères) :\n{line}")
                    if text.count("\n") > 2:
                        raise ValueError(f"La bulle {k} ne doit pas dépasser 3 lignes.")
                    add_map_npc.encode_game_text(text)
        except Exception as e:
            messagebox.showerror("Validation du PNJ", str(e))
            return

        queued_on_map = sum(
            1 for i, queued in enumerate(self.pending_queue)
            if queued.get("kind") == "npc" and queued.get("target_map") == target_map
            and i != self.editing_queue_index
        )
        if queued_on_map >= add_map_npc.MAX_NPCS:
            messagebox.showerror(
                "Limite de PNJ",
                f"Le moteur ne charge que {add_map_npc.MAX_NPCS} PNJ par map.\n\n"
                f"La map {target_map} en contient déjà {queued_on_map} dans la file d'attente.",
            )
            return

        item = {
            "kind": "npc",
            "title": (f"{npc_name} (tête {char_name}, tenue {self.db.wear_label(outfit_row)})" if create_new
                      else f"{char_name} (ID {char_id})"),
            "create_new": create_new,
            "npc_name": npc_name,
            "head_pid": char_id,
            "outfit_row": outfit_row,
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
            "bubbles": [{"who": b["who"], "text": b["text"].strip()} for b in bubbles],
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
        idx = self._selected_queue_index()
        if idx is None:
            messagebox.showinfo("Modifier un élément", "Sélectionnez d'abord une ligne dans la file d'attente à droite.")
            return
        item = self.pending_queue[idx]
        self._set_editing_mode(idx)

        if item["kind"] == "player":
            self.notebook.select(self.tab_player_outer)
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
            self.notebook.select(self.tab_map_outer)
            self.var_custom_map_slot.set(self._slot_label(item["dest_map"], item["map_title"]))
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
            self.var_entry_map.set(item.get("entry_map", "mr10b05"))
            self.var_entry_door.set(item.get("entry_door", 8))
            r = item.get("return_xyz", [15.0, 0.0, -29.5])
            self.var_ret_x.set(r[0])
            self.var_ret_y.set(r[1])
            self.var_ret_z.set(r[2])
            self.var_map_spawn_x.set(item.get("spawn_x", -0.03))
            self.var_map_spawn_y.set(item.get("spawn_y", 0.0))
            self.var_map_spawn_z.set(item.get("spawn_z", 19.15))
            self.var_map_door_x.set(item.get("door_x", 0.0))
            self.var_map_door_y.set(item.get("door_y", 0.0))
            self.var_map_door_z.set(item.get("door_z", 22.5))
            self.var_map_door_lx.set(item.get("door_lx", 24.0))
            self.var_map_door_ly.set(item.get("door_ly", 4.0))
            self.var_map_door_lz.set(item.get("door_lz", 3.0))
            if "enable_encounters" in item:
                self.var_enable_encounters.set(item["enable_encounters"])
            self.var_minimap_mode.set(item.get("minimap_mode", minimap_ds.DEFAULT_MODE))
            self.extra_doors = [dict(d) for d in item.get("extra_doors", [])]
            self._refresh_extra_tree()

        elif item["kind"] == "npc":
            self.notebook.select(self.tab_npc_outer)
            ch = next((c for c in self.db.characters if c.pid == item.get("head_pid", item["char_id"])),
                      self.selected_npc_char)
            row = item.get("outfit_row")
            if row is None:                                   # ancien projet : tenue d'un personnage
                donor = next((c for c in self.db.characters if c.pid == item.get("outfit_pid", ch.pid)), ch)
                row = donor.outfit_row
            self._npc_outfit_custom = False
            self._set_npc_char(ch)
            self._set_npc_outfit(row)
            self.var_npc_create_new.set(item.get("create_new", False))
            self.var_npc_name.set(item.get("npc_name", "Passant"))
            self.var_npc_target_map.set(item["target_map"])
            self.var_npc_x.set(item["x"])
            self.var_npc_y.set(item["y"])
            self.var_npc_z.set(item["z"])
            self.var_npc_dir.set(item["direction"])
            self.var_npc_use_dlg.set(item["use_dlg"])
            self.npc_bubbles = [dict(b) for b in item.get("bubbles")] if item.get("bubbles") else [
                {"who": "npc", "text": item["dlg_text"]}]
            self._refresh_bubbles(select=0)
            self._on_bubble_select()
            self.var_npc_replace_all.set(item["replace_all"])
            self._refresh_existing_npcs()

    def _on_queue_delete(self):
        idx = self._selected_queue_index()
        if idx is None:
            return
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
        payload = {
            "kind": PROJECT_KIND,
            "format": PROJECT_FORMAT,
            "settings": {
                "output_rom": self.var_target_rom.get().strip(),
                "base_rom": self.var_base_rom.get().strip(),
                "save_file": self.var_player_save_out.get().strip(),
                "ui_mode": self.var_ui_mode.get(),
            },
            "items": self.pending_queue,
        }
        Path(p).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log(f"💾 Projet complet sauvegardé dans : {p}")

    def _on_queue_load_json(self):
        p = filedialog.askopenfilename(
            initialdir=str(ROOT), filetypes=[("Projet IE2 Mod Studio", "*.json")]
        )
        if not p:
            return
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
            # Compatibilite avec les anciens fichiers qui contenaient seulement la liste.
            if isinstance(data, list):
                items, settings = data, {}
            elif isinstance(data, dict) and data.get("kind") == PROJECT_KIND:
                if data.get("format") != PROJECT_FORMAT:
                    raise ValueError(f"Version de projet non prise en charge : {data.get('format')}")
                items, settings = data.get("items"), data.get("settings", {})
            else:
                raise ValueError("Ce fichier n'est pas un projet IE2 Mod Studio valide.")
            if not isinstance(items, list):
                raise ValueError("La liste des éléments du projet est invalide.")
        except Exception as e:
            messagebox.showerror("Erreur de chargement", str(e))
            return
        ImportProjectDialog(
            self, [x for x in items if isinstance(x, dict)], bool(self.pending_queue), Path(p).name,
            lambda chosen, mode, everything: self._apply_project_import(chosen, mode, everything, settings, p),
        )

    def _apply_project_import(self, chosen: list[dict], mode: str, everything: bool, settings: dict, path: str):
        try:
            if mode == "replace":
                self.pending_queue = chosen
                if settings.get("output_rom"):
                    self.var_target_rom.set(settings["output_rom"])
                self.var_base_rom.set(settings.get("base_rom", ""))
                if settings.get("save_file"):
                    self.var_player_save_out.set(settings["save_file"])
                if settings.get("ui_mode") in ("simple", "advanced"):
                    self.var_ui_mode.set(settings["ui_mode"])
                    self._apply_ui_mode()
                added, skipped = len(chosen), []
            else:
                have_maps = {x["dest_map"] for x in self.pending_queue if x["kind"] == "map"}
                have_areas = {x.get("dest_a") for x in self.pending_queue if x["kind"] == "map"}
                added, skipped = 0, []
                for it in chosen:
                    if it.get("kind") == "map" and (it.get("dest_map") in have_maps or it.get("dest_a") in have_areas):
                        skipped.append(it.get("title", it.get("dest_map", "?")))
                        continue
                    self.pending_queue.append(it)
                    if it.get("kind") == "map":
                        have_maps.add(it["dest_map"])
                        have_areas.add(it.get("dest_a"))
                    added += 1
            self._validate_project()
            self._set_editing_mode(None)
            self._refresh_queue_ui()
            self.log(f"📂 {added} élément(s) importé(s) depuis {path} ({'projet remplacé' if mode == 'replace' else 'ajoutés au projet'}).")
            if skipped:
                messagebox.showwarning(
                    "Éléments ignorés",
                    "Ces maps existent déjà dans ton projet (même nom ou même zone) et n'ont pas été importées :\n\n"
                    + "\n".join(f"• {t}" for t in skipped))
        except Exception as e:
            messagebox.showerror("Erreur de chargement", str(e))

    def _validate_project(self) -> list[str]:
        """Valide les dependances avant toute modification de fichier."""
        errors: list[str] = []
        map_names: set[str] = set()
        npc_counts: dict[str, int] = {}
        valid_kinds = {"map", "player", "npc", "npc_remove"}
        for index, item in enumerate(self.pending_queue, 1):
            if not isinstance(item, dict) or item.get("kind") not in valid_kinds:
                errors.append(f"Élément {index} : type absent ou inconnu.")
                continue
            if not item.get("title"):
                errors.append(f"Élément {index} : titre absent.")
            if item["kind"] == "map":
                name = item.get("dest_map", "")
                if name in map_names:
                    errors.append(f"Map {name} présente plusieurs fois.")
                map_names.add(name)
                scene = Path(item.get("blend_file") if item.get("use_blend") else item.get("scene_dir", ""))
                if not scene.is_absolute():
                    scene = ROOT / scene
                expected = scene if item.get("use_blend") else scene / "scene.json"
                if not expected.exists():
                    errors.append(f"Map {name} : fichier introuvable — {expected}")
                for k, xd in enumerate(item.get("extra_doors", []), 1):
                    if not re.fullmatch(r"mr\d\d[a-z]\d\d", str(xd.get("dest", ""))):
                        errors.append(f"Map {name} : porte supplémentaire {k} : destination invalide.")
                    if (xd.get("dest") == item.get("entry_map") and xd.get("back_door") is not None
                            and xd.get("back_door") == item.get("entry_door")):
                        errors.append(f"Map {name} : porte supplémentaire {k} redirige la même porte que la connexion principale.")
                if len(item.get("extra_doors", [])) > 6:
                    errors.append(f"Map {name} : 6 portes supplémentaires maximum.")
                mini = Path(item.get("minimap_png", ""))
                if not mini.is_absolute():
                    mini = ROOT / mini
                if not mini.is_file():
                    errors.append(f"Map {name} : minimap introuvable — {mini}")
            elif item["kind"] == "npc":
                target_map = item.get("target_map")
                if not target_map:
                    errors.append(f"PNJ {item.get('title', index)} : map cible absente.")
                else:
                    npc_counts[target_map] = npc_counts.get(target_map, 0) + 1
            elif item["kind"] == "player" and item.get("use_custom_map") and not item.get("custom_map"):
                errors.append(f"Joueur {item.get('title', index)} : map de recrutement absente.")
        if not self.var_target_rom.get().strip().lower().endswith(".nds"):
            errors.append("La ROM de sortie doit avoir l'extension .nds.")
        base = self.var_base_rom.get().strip()
        if base:
            if not (ROOT / base).is_file():
                errors.append(f"ROM de départ introuvable : {base}")
            if any(x.get("kind") == "player" for x in self.pending_queue if isinstance(x, dict)):
                errors.append("Les joueurs ne se construisent qu'à partir de la base du projet : "
                              "vide « ROM de départ » ou retire les joueurs du projet.")
        for target_map, count in sorted(npc_counts.items()):
            if count > add_map_npc.MAX_NPCS:
                errors.append(
                    f"Map {target_map} : {count} PNJ demandés, "
                    f"mais le moteur n'en charge que {add_map_npc.MAX_NPCS}."
                )
        return errors

    def _on_validate_project(self):
        errors = self._validate_project()
        if errors:
            messagebox.showerror("Projet incomplet", "Corrigez ces points :\n\n" + "\n".join(f"• {e}" for e in errors))
            return
        messagebox.showinfo(
            "Projet valide",
            f"Le projet est cohérent : {len(self.pending_queue)} élément(s), prêt à compiler.",
        )

    # -----------------------------------------------------------------------
    # COMPILATION GLOBALE DE LA FILE D'ATTENTE EN 1 CLIC
    # -----------------------------------------------------------------------
    def _on_compile_queue(self):
        if self.compiling:
            messagebox.showinfo("Compilation", "Une compilation est déjà en cours.")
            return
        if not self.pending_queue:
            messagebox.showinfo(
                "File d'attente vide",
                "Votre file d'attente est vide !\n"
                "Ajoutez d'abord des Joueurs, des Maps 3D ou des PNJ avec les boutons « ➕ Ajouter à la File d'attente ».",
            )
            return

        validation_errors = self._validate_project()
        if validation_errors:
            messagebox.showerror(
                "Compilation impossible",
                "Corrigez ces points avant de compiler :\n\n"
                + "\n".join(f"• {e}" for e in validation_errors),
            )
            return

        rom_out = ROOT / self.var_target_rom.get().strip()
        save_out = ROOT / self.var_player_save_out.get().strip()
        items_snapshot = json.loads(json.dumps(self.pending_queue))
        self.compiling = True
        self.btn_compile_all.configure(state="disabled", text="⏳ COMPILATION EN COURS...")
        n_players = sum(1 for x in items_snapshot if x["kind"] == "player")
        total_steps = n_players + 1                                # +1 : remplacement final de la ROM
        total_steps += sum(1 for x in items_snapshot if x["kind"] == "npc")
        total_steps += sum(1 for x in items_snapshot if x["kind"] == "player"
                           and x.get("use_custom_map") and x.get("custom_map"))
        if not any(x["kind"] == "map" for x in items_snapshot):
            total_steps += 1
        for x in items_snapshot:
            if x["kind"] == "map":
                total_steps += 4 + (1 if x.get("use_blend") else 0) + (1 if x.get("extra_doors") else 0) \
                    + (1 if x.get("enable_encounters", True) else 0)
        self._progress_start(total_steps)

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

                rom_out.parent.mkdir(parents=True, exist_ok=True)
                work_rom = ROOT / "rom/build/_tmp_mod_studio_project.nds"
                work_rom.unlink(missing_ok=True)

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
                    self._progress_tick()

                # Sans map, on reconstruit quand meme une ROM de travail propre.
                # La ROM finale n'est remplacee qu'apres le succes de toutes les etapes.
                base_rom = self.var_base_rom.get().strip()
                if base_rom:
                    shutil.copyfile(ROOT / base_rom, work_rom)
                    self.log(f"📀 [Base] Départ de la ROM choisie : {base_rom}")
                elif not maps_q:
                    self._run_cmd([
                        sys.executable, str(ROOT / "tools/build_rom.py"),
                        str(EXTRACTED.parent), str(work_rom),
                    ])

                # 2. Construire et separer chacune des Maps 3D en attente
                tmp_rom1 = ROOT / "rom/build/_tmp_q_scene1.nds"
                tmp_rom2 = ROOT / "rom/build/_tmp_q_scene2.nds"
                for map_index, m_item in enumerate(maps_q):
                    dest_map = m_item["dest_map"]
                    dest_a = m_item["dest_a"]
                    scene_dir = ROOT / m_item["scene_dir"] if not Path(m_item["scene_dir"]).is_absolute() else Path(m_item["scene_dir"])
                    minimap_png = ROOT / m_item["minimap_png"] if not Path(m_item["minimap_png"]).is_absolute() else Path(m_item["minimap_png"])
                    if minimap_png.exists():
                        mode = m_item.get("minimap_mode", minimap_ds.DEFAULT_MODE)
                        ds_png = ROOT / f"rom/build/_tmp_minimap_{dest_map}.png"
                        ds_png.parent.mkdir(parents=True, exist_ok=True)
                        minimap_ds.to_ds(Image.open(minimap_png), mode).save(ds_png)
                        self.log(f"🎨 [Minimap] Conversion DS ({mode}) -> 15 couleurs (image d'origine intacte).")
                        minimap_png = ds_png

                    if m_item["use_blend"]:
                        blend_path = Path(m_item["blend_file"])
                        blender_exe = Path(m_item["blender_exe"])
                        self.log(f"🗺️ [Blender] Extraction de {blend_path.name} -> {scene_dir} ...")
                        expr = (
                            f"OUT={str(scene_dir)!r}; "
                            f"exec(open({str(ROOT / 'tools/blender_extract.py')!r}, encoding='utf-8').read())"
                        )
                        # --factory-startup : sans les add-ons de l'utilisateur (certains font planter Blender a la fermeture)
                        (scene_dir / "scene.json").unlink(missing_ok=True)
                        try:
                            self._run_cmd([str(blender_exe), "--factory-startup", "-b", str(blend_path), "--python-expr", expr])
                        except RuntimeError:
                            if not (scene_dir / "scene.json").exists():
                                raise
                            self.log("⚠️ Blender s'est fermé avec une erreur, mais la scène a bien été extraite : on continue.")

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
                    spawn_y = m_item.get("spawn_y", 0.0)
                    spawn_z = m_item.get("spawn_z", 19.15)
                    door_x = m_item.get("door_x", 0.0)
                    door_y = m_item.get("door_y", 0.0)
                    door_z = m_item.get("door_z", 22.5)
                    door_lx = m_item.get("door_lx", 24.0)
                    door_ly = m_item.get("door_ly", 4.0)
                    door_lz = m_item.get("door_lz", 3.0)

                    separate_cmd = [
                        sys.executable,
                        str(ROOT / "tools/separate_custom_map.py"),
                        "--input", str(tmp_rom2),
                        "--output", str(work_rom),
                        "--dest-map", dest_map,
                        "--dest-a", str(dest_a),
                        "--title", m_item["map_title"],
                        "--entry-map", entry_map,
                        "--entry-door", str(entry_door),
                        "--spawn-x", str(spawn_x),
                        "--spawn-y", str(spawn_y),
                        "--spawn-z", str(spawn_z),
                        "--door-x", str(door_x),
                        "--door-y", str(door_y),
                        "--door-z", str(door_z),
                        "--door-lx", str(door_lx),
                        "--door-ly", str(door_ly),
                        "--door-lz", str(door_lz),
                        "--return-x", str(ret_xyz[0]),
                        "--return-y", str(ret_xyz[1]),
                        "--return-z", str(ret_xyz[2]),
                    ]
                    if map_index or base_rom:
                        # Conserve toutes les maps deja transferees dans la ROM projet (ou la ROM de depart).
                        separate_cmd += ["--merge-base", str(work_rom)]
                    self._run_cmd(separate_cmd)

                    if m_item.get("extra_doors"):
                        self.log(f"🚪 [Portes] {len(m_item['extra_doors'])} porte(s) supplémentaire(s) sur {dest_map}...")
                        doors_json = work_rom.with_suffix(".doors.json")
                        doors_json.write_text(json.dumps(m_item["extra_doors"]), encoding="utf-8")
                        try:
                            self._run_cmd([
                                sys.executable, str(ROOT / "tools/add_map_door.py"),
                                str(work_rom), str(work_rom), dest_map, "--doors-json", str(doors_json),
                            ])
                        finally:
                            doors_json.unlink(missing_ok=True)

                    if m_item.get("enable_encounters", True):
                        self.log(f"⚽ [Défis] Activation des défis aléatoires de foot sur {dest_map} (A={dest_a})...")
                        self._run_cmd([
                            sys.executable,
                            str(ROOT / "tools/enable_map_encounters.py"),
                            "--input", str(work_rom),
                            "--output", str(work_rom),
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
                            "--input", str(work_rom),
                            "--output", str(work_rom),
                            "--player-id", str(new_id),
                            "--new-map", cmap,
                            "--hint", p_item["rhint"],
                            "--x", str(p_item["rx"]),
                            "--y", "0.0",
                            "--z", str(p_item["rz"]),
                            "--direction", "180.0",
                        ])

                # 3b. Retirer les PNJ de la ROM que le projet supprime (avant les placements)
                removals: dict[str, list[dict]] = {}
                for r_item in (x for x in items_snapshot if x["kind"] == "npc_remove"):
                    removals.setdefault(r_item["target_map"], []).append(
                        {k: r_item[k] for k in ("char_id", "instance", "x", "z")})
                for rmap, specs in removals.items():
                    specs_file = work_rom.with_suffix(".retraits.json")
                    specs_file.write_text(json.dumps(specs), encoding="utf-8")
                    try:
                        self.log(f"🗑️ [PNJ] Retrait de {len(specs)} PNJ de {rmap}...")
                        self._run_cmd([sys.executable, str(ROOT / "tools/remove_map_npcs.py"),
                                       "--input", str(work_rom), "--output", str(work_rom),
                                       "--map", rmap, "--specs-json", str(specs_file)])
                    finally:
                        specs_file.unlink(missing_ok=True)

                # 4. Placer tous les PNJ en attente avec attribution automatique de variante unique (1..99)
                used_variants_per_char: dict[int, int] = {}
                npc_slots = free_npc_slots.load() if any(
                    x.get("create_new") and x.get("use_dlg") for x in npcs_q) else []
                npc_slot_i = 0
                slot_by_look: dict[tuple, int] = {}            # meme tete + meme tenue = meme figurant (instances differentes)
                for n_item in npcs_q:
                    cid = n_item["char_id"]
                    tmap = n_item["target_map"]
                    if n_item.get("create_new"):
                        # Nouveau personnage : tete de head_pid + tenue de outfit_pid, dans un emplacement libre.
                        # Le jeu ne declenche les dialogues de PNJ que pour les identifiants 1280-1791 : on reecrit la
                        # fiche d'un figurant inutilise de cette plage (voir tools/free_npc_slots.py).
                        look = (n_item["head_pid"], n_item.get("outfit_row"), n_item.get("outfit_pid"),
                                bool(n_item.get("use_dlg")))
                        if not n_item.get("use_dlg") and look not in slot_by_look:
                            # PNJ muet : pas besoin de la plage 1280-1791, on cree une vraie fiche en fin de table.
                            rom_tmp = ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                            cid = create_npc_character.create_npc(
                                rom_tmp, n_item["head_pid"], n_item.get("outfit_row"), n_item.get("npc_name", "Passant"),
                                outfit_pid=n_item.get("outfit_pid"))
                            rom_tmp.saveToFile(str(work_rom))
                            slot_by_look[look] = cid
                            self.log(f"🆕 [PNJ] PNJ sans dialogue : nouvelle fiche {cid} (aucune limite de 51).")
                        elif look in slot_by_look:
                            cid = slot_by_look[look]
                            self.log(f"♻️ [PNJ] Même apparence que le PNJ précédent : réutilise le personnage {cid}.")
                        else:
                            if npc_slot_i >= len(npc_slots):
                                raise RuntimeError(
                                    f"Plus de figurant libre : {len(npc_slots)} apparences différentes au maximum.")
                            slot = npc_slots[npc_slot_i]
                            npc_slot_i += 1
                            self.log(f"♻️ [PNJ] Réutilise le figurant inutilisé « {slot['name']} » (ID {slot['pid']}).")
                            rom_tmp = ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                            cid = create_npc_character.create_npc(
                                rom_tmp, n_item["head_pid"], n_item.get("outfit_row"), n_item.get("npc_name", "Passant"),
                                outfit_pid=n_item.get("outfit_pid"), slot_id=slot["pid"])
                            rom_tmp.saveToFile(str(work_rom))
                            slot_by_look[look] = cid
                        n_item = {**n_item, "char_name": f"{n_item.get('npc_name', 'Passant')} (nouveau, ID {cid})"}
                        self.log(f"🆕 [PNJ] Nouveau personnage {cid} : tête de {n_item['head_pid']}, "
                                 f"tenue (ligne {n_item.get('outfit_row', '?')}).")
                    variant = used_variants_per_char.get(cid, 0) + 1
                    used_variants_per_char[cid] = variant
                    self.log(
                        f"🚶 [PNJ] Placement de '{n_item['char_name']}' (ID {cid}, instance auto #{variant}) "
                        f"sur {tmap} en (X={n_item['x']}, Z={n_item['z']})..."
                    )
                    cmd_npc = [
                        sys.executable,
                        str(ROOT / "tools/add_map_npc.py"),
                        "--input", str(work_rom),
                        "--output", str(work_rom),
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
                    bubbles_json = None
                    if n_item["use_dlg"]:
                        bubs = n_item.get("bubbles") or [{"who": "npc", "text": n_item["dlg_text"]}]
                        if len(bubs) > 1 or any(b["who"] != "npc" for b in bubs):
                            bubbles_json = work_rom.with_suffix(".dialogue.json")
                            bubbles_json.write_text(json.dumps(bubs, ensure_ascii=False), encoding="utf-8")
                            cmd_npc += ["--dialogue-json", str(bubbles_json)]
                        else:
                            cmd_npc += ["--dialogue", n_item["dlg_text"].replace("\n", r"\n")]
                    try:
                        self._run_cmd(cmd_npc)
                    finally:
                        if bubbles_json is not None:
                            bubbles_json.unlink(missing_ok=True)

                # Synchroniser eve/evet dans rom/extracted
                if work_rom.exists():
                    rom = ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                    for rel_p in ("data_iz/script/fr/eve.pkh", "data_iz/script/fr/eve.pkb",
                                  "data_iz/script/fr/evet.pkh", "data_iz/script/fr/evet.pkb"):
                        (EXTRACTED / rel_p).write_bytes(rom.getFileByName(rel_p))

                # Publication atomique : une erreur ne detruit jamais la derniere ROM valide.
                os.replace(work_rom, rom_out)

                self.after(0, self._refresh_existing_npcs)
                self._progress_tick()
                self.log(f"🎉 COMPILATION TERMINÉE AVEC SUCCÈS ! ROM prête : {rom_out}")
                self._set_status("Prêt — Compilation terminée !")
                self._progress_end(True, "✅ Terminé : la ROM est prête.")
                self.after(0, lambda: messagebox.showinfo(
                    "Compilation terminée", f"✅ La ROM est prête :\n\n{rom_out}"))
            except Exception as e:
                self.log(f"❌ Erreur pendant la compilation : {e}")
                self._set_status("Erreur lors de la compilation.")
                self._progress_end(False, "❌ Échec de la compilation (voir la console).")
                msg = (f"La compilation a échoué : aucune ROM n'a été écrite "
                       f"(l'ancienne reste intacte).\n\n{e}\n\nDétails dans la console en bas de la fenêtre.")
                self.after(0, lambda m=msg: messagebox.showerror("Compilation échouée", m))
            finally:
                for temp in (
                    ROOT / "rom/build/_tmp_q_scene1.nds",
                    ROOT / "rom/build/_tmp_q_scene2.nds",
                    ROOT / "rom/build/_tmp_mod_studio_project.nds",
                    *(ROOT / "rom/build").glob("_tmp_minimap_*.png"),
                ):
                    temp.unlink(missing_ok=True)
                self.compiling = False
                self.after(0, self._refresh_queue_ui)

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

    def _bubble_label(self, code: str) -> str:
        return next((lbl for c, lbl in BUBBLE_SPEAKERS if c == code), code)

    def _refresh_bubbles(self, select: int | None = None):
        for iid in self.tree_bubbles.get_children():
            self.tree_bubbles.delete(iid)
        for i, b in enumerate(self.npc_bubbles):
            self.tree_bubbles.insert("", "end", iid=str(i), values=(
                i + 1, self._bubble_label(b["who"]).split(" (")[0], b["text"].replace("\n", " ⏎ ")))
        if select is not None and self.npc_bubbles:
            select = min(select, len(self.npc_bubbles) - 1)
            self.tree_bubbles.selection_set(str(select))

    def _bubble_index(self) -> int:
        sel = self.tree_bubbles.selection()
        return int(sel[0]) if sel else 0

    def _on_bubble_select(self):
        if not self.npc_bubbles:
            return
        b = self.npc_bubbles[self._bubble_index()]
        self.var_bubble_who.set(self._bubble_label(b["who"]))
        self.txt_npc_dlg.delete("1.0", "end")
        self.txt_npc_dlg.insert("1.0", b["text"])

    def _on_bubble_edit(self):
        if not self.npc_bubbles:
            return
        i = self._bubble_index()
        who = next((c for c, lbl in BUBBLE_SPEAKERS if lbl == self.var_bubble_who.get()), "npc")
        self.npc_bubbles[i] = {"who": who, "text": self.txt_npc_dlg.get("1.0", "end-1c")}
        vals = self.tree_bubbles.item(str(i), "values")
        self.tree_bubbles.item(str(i), values=(
            i + 1, self._bubble_label(who).split(" (")[0], self.npc_bubbles[i]["text"].replace("\n", " ⏎ ")))

    def _on_bubble_add(self):
        if len(self.npc_bubbles) >= 12:
            messagebox.showerror("Dialogue", "12 bulles maximum.")
            return
        last = self.npc_bubbles[-1]["who"] if self.npc_bubbles else "npc"
        self.npc_bubbles.append({"who": "mark" if last == "npc" else "npc", "text": "..."})
        self._refresh_bubbles(select=len(self.npc_bubbles) - 1)

    def _on_bubble_del(self):
        if len(self.npc_bubbles) <= 1:
            return
        del self.npc_bubbles[self._bubble_index()]
        self._refresh_bubbles(select=0)

    def _on_bubble_move(self, delta: int):
        i = self._bubble_index()
        j = i + delta
        if 0 <= j < len(self.npc_bubbles):
            self.npc_bubbles[i], self.npc_bubbles[j] = self.npc_bubbles[j], self.npc_bubbles[i]
            self._refresh_bubbles(select=j)

    def _set_npc_outfit(self, row: int):
        self.npc_outfit_row = row
        self._npc_outfit_custom = True
        self._refresh_npc_composite()

    def _open_npc_outfit_grid(self):
        if not self.db.loaded:
            return
        if self.db.is_full_sprite(self.selected_npc_char):
            messagebox.showinfo(
                "Sprite complet",
                f"« {self.selected_npc_char.full_name} » a un sprite complet (tête et corps ensemble) : sa tenue ne peut "
                "pas être changée. Choisis une autre TÊTE (par exemple un joueur) pour pouvoir choisir la tenue.")
            return
        OutfitPicker(self, self.db, self.selected_npc_char, self.npc_outfit_row, self._set_npc_outfit)

    def _on_npc_mode(self):
        """Bascule « personnage existant » / « apparence composée » : adapte boutons, nom et aperçu."""
        compose = bool(self.var_npc_create_new.get())
        if compose:
            self.btn_npc_head.configure(text="🙂 Choisir la TÊTE (visage, cheveux, peau)...")
            self.lbl_npc_name.configure(text=self.lbl_npc_name.cget("text").replace("Personnage :", "Tête :", 1))
            self.btn_npc_outfit.configure(state="normal")
            self.row_npc_name.pack(anchor="w", pady=(3, 0))
            self.lbl_npc_mode_note.configure(
                text="Tête et tenue se choisissent séparément. Les têtes à sprite complet (Agent, Papy, Harry, Sharon…) "
                     "ne sont pas utilisables ici : prends alors « Personnage existant ».")
        else:
            self.btn_npc_head.configure(text="🧍 Choisir le PERSONNAGE...")
            self.lbl_npc_name.configure(text=self.lbl_npc_name.cget("text").replace("Tête :", "Personnage :", 1))
            self.btn_npc_outfit.configure(state="disabled")
            self.row_npc_name.pack_forget()
            self._npc_outfit_custom = False
            self.npc_outfit_row = self.selected_npc_char.outfit_row
            self.lbl_npc_mode_note.configure(
                text="Le personnage est placé avec son apparence et son nom d'origine, rien n'est composé. "
                     "Un dialogue personnalisé n'est possible que pour les PNJ du jeu (identifiants 1280 à 1791) ; "
                     "Mark téléporte le joueur.")
        if self.db.loaded:
            self._refresh_npc_composite()

    def _refresh_npc_composite(self):
        head, row = self.selected_npc_char, self.npc_outfit_row
        if not self.db.loaded:
            return
        if not self.var_npc_create_new.get():
            photo = self.db.get_composite_preview(head, head.outfit_row, 64)
            self.lbl_npc_outfit_img.configure(image=photo)
            self.lbl_npc_outfit_img.image = photo
            shown = head.full_name if head.short_name in ("", head.full_name) else (
                f"{head.full_name} (nom court : {head.short_name})")
            self.lbl_npc_outfit.configure(text=f"Nom en jeu : {shown}")
            self.lbl_npc_outfit_note.configure(text=f"ID {head.pid}, apparence et nom d'origine, non modifiables.\n"
                                                    + self.db.portrait_note(head))
            return
        photo = self.db.get_composite_preview(head, row, 64)
        self.lbl_npc_outfit_img.configure(image=photo)
        self.lbl_npc_outfit_img.image = photo
        self.lbl_npc_outfit.configure(text=f"Tête de {head.full_name} • Tenue : {self.db.wear_label(row)}")
        if self.db.is_full_sprite(head):
            note = ("Sprite complet : ce PNJ garde son apparence d'origine (la tête et la tenue sont inséparables). "
                    "Pour choisir une tenue, prends une autre tête.")
        elif not self.db.has_body(row, 1 if head.body_var == 1 else 0, head):
            note = "❌ Cette tenue n'a pas de corps dans le jeu : seule la tête s'afficherait. Choisis une autre tenue."
        else:
            note = "Aperçu exact (même assemblage que le jeu hors match)."
        self.lbl_npc_outfit_note.configure(text=note + "\n" + self.db.portrait_note(head).replace(
            "Portrait :", "Portrait de la tête :", 1))

    def _set_npc_char(self, ch: CharacterInfo):
        self.selected_npc_char = ch
        if not self._npc_outfit_custom or self.db.is_full_sprite(ch) or not self.var_npc_create_new.get():
            self.npc_outfit_row = ch.outfit_row
            self._npc_outfit_custom = False
        p_body = self.db.get_char_preview(ch, mode="body", size=64)
        p_face = self.db.get_char_preview(ch, mode="face", size=64)
        self.lbl_npc_body.configure(image=p_body)
        self.lbl_npc_body.image = p_body
        self.lbl_npc_portrait.configure(image=p_face)
        self.lbl_npc_portrait.image = p_face
        self.lbl_npc_name.configure(text=(
            f"{'Tête' if self.var_npc_create_new.get() else 'Personnage'} : {ch.full_name} (ID {ch.pid} • Sprite {ch.spr_id})"))
        self._refresh_npc_composite()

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

    def _filter_connections(self, event=None):
        if event is not None and event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        words = self.var_entry_connection.get().lower().split()
        vals = [c[3] for c in self.connections if all(w in c[3].lower() for w in words)]
        self.cb_conn.configure(values=vals or [c[3] for c in self.connections])
        if len(vals) == 1 and vals[0] == self.var_entry_connection.get():
            self._apply_connection_preset()

    # --- portes supplementaires ------------------------------------------------
    def _xd_filter_connections(self, event=None):
        if event is not None and event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        words = self.var_xd_conn.get().lower().split()
        vals = [c[3] for c in self.connections if all(w in c[3].lower() for w in words)]
        self.cb_xd_conn.configure(values=vals or [c[3] for c in self.connections])

    def _xd_apply_connection(self):
        label = self.var_xd_conn.get()
        for em, ed, rxyz, lbl in self.connections:
            if lbl == label:
                self.var_xd_dest.set(em)
                self.var_xd_back.set(ed)
                self.var_xd_ax.set(rxyz[0])
                self.var_xd_ay.set(rxyz[1])
                self.var_xd_az.set(rxyz[2])
                self.var_xd_bx.set(float(self.var_map_spawn_x.get()))
                self.var_xd_by.set(float(self.var_map_spawn_y.get()))
                self.var_xd_bz.set(float(self.var_map_spawn_z.get()))
                return

    def _xd_collect(self) -> dict[str, Any] | None:
        dest = self.var_xd_dest.get().strip()
        if not re.fullmatch(r"mr\d\d[a-z]\d\d", dest):
            messagebox.showerror("Porte supplémentaire", f"Nom de map invalide : '{dest}' (format mr07b01).")
            return None
        try:
            d = {
                "dest": dest,
                "x": float(self.var_xd_x.get()), "y": float(self.var_xd_y.get()), "z": float(self.var_xd_z.get()),
                "lx": float(self.var_xd_lx.get()), "ly": float(self.var_xd_ly.get()), "lz": float(self.var_xd_lz.get()),
                "ax": float(self.var_xd_ax.get()), "ay": float(self.var_xd_ay.get()), "az": float(self.var_xd_az.get()),
                "bx": float(self.var_xd_bx.get()), "by": float(self.var_xd_by.get()), "bz": float(self.var_xd_bz.get()),
            }
            back = int(self.var_xd_back.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Porte supplémentaire", "Une valeur numérique est invalide.")
            return None
        d["back_door"] = back if back >= 0 else None
        return d

    def _on_extra_door_add(self):
        d = self._xd_collect()
        if d is None:
            return
        sel = self.tree_doors.selection()
        if sel:
            self.extra_doors[int(sel[0])] = d
        elif len(self.extra_doors) >= 6:
            messagebox.showerror("Portes", "6 portes supplémentaires maximum par map.")
            return
        else:
            self.extra_doors.append(d)
        self._refresh_extra_tree()
        self._refresh_all_map_canvases()

    def _on_extra_door_del(self):
        sel = self.tree_doors.selection()
        if sel:
            del self.extra_doors[int(sel[0])]
            self._refresh_extra_tree()
            self._refresh_all_map_canvases()

    def _xd_clear_selection(self):
        self.tree_doors.selection_set(())

    def _on_extra_door_select(self, _event=None):
        sel = self.tree_doors.selection()
        if not sel:
            return
        d = self.extra_doors[int(sel[0])]
        self.var_xd_dest.set(d["dest"])
        self.var_xd_back.set(-1 if d.get("back_door") is None else d["back_door"])
        for k in ("x", "y", "z", "lx", "ly", "lz", "ax", "ay", "az", "bx", "by", "bz"):
            getattr(self, f"var_xd_{k}").set(d.get(k, 0.0))

    def _refresh_extra_tree(self):
        for row in self.tree_doors.get_children():
            self.tree_doors.delete(row)
        for i, d in enumerate(self.extra_doors):
            back = f"porte {d['back_door']}" if d.get("back_door") is not None else "—"
            self.tree_doors.insert("", "end", iid=str(i), values=(
                i + 1, d["dest"], f"{d['x']:.1f} / {d['z']:.1f}", f"{d['lx']:.0f}×{d['lz']:.0f}",
                f"{d['ax']:.1f} / {d['az']:.1f}", back))

    def _apply_connection_preset(self):
        label = self.var_entry_connection.get()
        for em, ed, rxyz, lbl in self.connections:
            if lbl == label:
                self.var_entry_map.set(em)
                self.var_entry_door.set(ed)
                self.var_ret_x.set(rxyz[0])
                self.var_ret_y.set(rxyz[1])
                self.var_ret_z.set(rxyz[2])
                return

    def _auto_spawn_before_door(self):
        """Place le spawn juste devant la porte, du cote du centre de la map."""
        try:
            dz = float(self.var_map_door_z.get())
            step = float(self.var_map_door_lz.get()) / 2 + 2.5
            self.var_map_spawn_x.set(round(float(self.var_map_door_x.get()), 2))
            self.var_map_spawn_y.set(float(self.var_map_door_y.get()))
            self.var_map_spawn_z.set(round(dz - step if dz > 0 else dz + step, 2))
        except (tk.TclError, ValueError):
            pass

    def _door_full_width(self):
        """Etend la porte sur toute la largeur de la minimap (256 px)."""
        try:
            sx = float(self.var_scale_x.get()) or 4.0
            self.var_map_door_lx.set(round(256 / sx, 1))
            self.var_map_door_x.set(round((128 - float(self.var_orig_x.get())) / sx, 2))
        except (tk.TclError, ValueError):
            pass

    def _reset_doors_defaults(self):
        for v, val in (
            (self.var_map_spawn_x, -0.03), (self.var_map_spawn_y, 0.0), (self.var_map_spawn_z, 19.15),
            (self.var_map_door_x, 0.0), (self.var_map_door_y, 0.0), (self.var_map_door_z, 22.5),
            (self.var_map_door_lx, 24.0), (self.var_map_door_ly, 4.0), (self.var_map_door_lz, 3.0),
        ):
            v.set(val)
        self._apply_connection_preset()

    def _update_ds_info(self, path: Path):
        """Texte d'information sous le choix du rendu DS."""
        try:
            if not (path.exists() and path.is_file()):
                self.lbl_ds_info.configure(text="")
                return
            src = Image.open(path)
            cols = minimap_ds.prepare(src).getcolors(maxcolors=1 << 20)
            n = len(cols) if cols else 99999
            if minimap_ds.is_ds_ready(src):
                txt = f"✅ Image déjà compatible DS ({n} couleurs) : utilisée telle quelle, aucun réglage nécessaire."
            else:
                txt = (f"Image source : {src.size[0]}×{src.size[1]}, {n} couleurs → réduite à 15 couleurs visibles "
                       f"(la 16e est transparente). Ton fichier d'origine n'est jamais modifié.")
            self.lbl_ds_info.configure(text=txt)
        except Exception:
            pass

    def _ds_mode_for(self, map_name: str | None = None) -> str | None:
        """Rendu DS a afficher (None = image brute) : celui de la map en file d'attente, sinon celui du formulaire."""
        if not self.var_minimap_preview.get():
            return None
        q = self._get_queued_map_item(map_name) if map_name else None
        return (q or {}).get("minimap_mode") or self.var_minimap_mode.get()

    @staticmethod
    def _load_minimap_image(path: Path, mode: str | None = None):
        try:
            if mode and path.exists() and path.is_file():
                return minimap_ds.to_ds_cached(path, mode).convert("RGBA")
        except Exception:
            pass
        try:
            if path.exists() and path.is_file():
                img = Image.open(path).convert("RGBA")
                if img.size == (256, 192):                     # complete vers le bas comme map2d.encode
                    full = Image.new("RGBA", (256, 256))
                    full.paste(img, (0, 0))
                    full.paste(img.crop((0, 191, 256, 192)).resize((256, 64), Image.Resampling.NEAREST), (0, 192))
                    return full
                if img.size != (256, 256):                     # le jeu n'accepte que 256x256
                    img = img.resize((256, 256), Image.Resampling.NEAREST)
                return img
        except Exception:
            pass
        return None

    def _entry_map_view(self, name: str):
        """(image 256 px de large, (origX, origY, scaleX, scaleZ), doors) de la map reliee."""
        q = self._get_queued_map_item(name)
        if q is not None:
            p, ox, oy, sx, sz = self._get_active_map_calibration(name)
            return self._load_minimap_image(p, self._ds_mode_for(name)), (ox, oy, sx, sz), []
        info = self.conn_db.get(name)
        if not info:
            return None, None, []
        img = None
        png = ROOT / "rom/export/minimaps" / f"{name}.png"
        if png.exists():
            try:
                img = Image.open(png).convert("RGBA")
            except Exception:
                img = None
        return img, (tuple(info["calib"]) if info.get("calib") else None), info["doors"]

    def _refresh_entry_preview(self):
        cv = getattr(self, "canvas_entry", None)
        if cv is None:
            return
        cv.delete("all")
        extra_mode = self.var_prev_mode.get() == "extra"
        name = (self.var_xd_dest if extra_mode else self.var_entry_map).get().strip()
        img, calib, doors = self._entry_map_view(name)
        info = self.conn_db.get(name, {})
        self._entry_calib = calib
        if img is not None:
            self._entry_photo = ImageTk.PhotoImage(img)
            cv.create_image(0, 0, anchor="nw", image=self._entry_photo)
        else:
            cv.create_text(128, 128, text="Pas de minimap pour cette map", fill="#aaaaaa")
        try:
            sel = int((self.var_xd_back if extra_mode else self.var_entry_door).get())
        except (tk.TclError, ValueError):
            sel = -1
        lines = []
        for d in doors:
            dest = d.get("dest") or "?"
            lines.append(f"Porte {d['rec']} → {dest}")
            if calib is None:
                continue
            ox, oy, sx, sz = calib
            px, py = ox + d["pos"][0] * sx, oy + d["pos"][2] * sz
            hw, hh = max(4.0, d["taille"][0] * sx / 2), max(3.0, d["taille"][2] * sz / 2)
            is_sel = d["rec"] == sel
            cv.create_rectangle(px - hw, py - hh, px + hw, py + hh,
                                outline="#ff8800" if is_sel else "#dddddd", width=2 if is_sel else 1,
                                fill="#ff8800" if is_sel else "", stipple="gray50" if is_sel else "")
            cv.create_text(px, py - hh - 6, text=str(d["rec"]), fill="#ffcc66" if is_sel else "white",
                           font=("Segoe UI", 8, "bold"))
        if calib is not None:
            try:
                ox, oy, sx, sz = calib
                if extra_mode:
                    rx, rz = float(self.var_xd_ax.get()), float(self.var_xd_az.get())
                else:
                    rx, rz = float(self.var_ret_x.get()), float(self.var_ret_z.get())
                px, py = ox + rx * sx, oy + rz * sz
                cv.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#00e676", outline="#004d26", width=2)
            except (tk.TclError, ValueError):
                pass
        head = f"{name} — {info.get('label') or ('ta map custom' if name.startswith('mr99i') else 'map inconnue')}"
        sel_door = next((d for d in doors if d["rec"] == sel), None)
        extra = ""
        if sel_door:
            extra = f"\nPorte {sel} d'origine → {sel_door.get('dest')} (sera remplacée par ta map)"
        if extra_mode:
            head = "PORTE SUPPLÉMENTAIRE — " + head
            if sel < 0:
                extra = "\nPas de porte de retour (arrivée seulement)."
        self.lbl_entry_info.configure(
            text=head + "\nSorties : " + (" | ".join(lines) if lines else "aucune") + extra
            + ("" if calib else "\n(aperçu non calibré : saisis le spawn de retour à la main)")
        )

    def _on_click_entry_preview(self, event):
        if not self._entry_calib:
            return
        ox, oy, sx, sz = self._entry_calib
        x, z = round((event.x - ox) / sx, 2), round((event.y - oy) / sz, 2)
        if self.var_prev_mode.get() == "extra":
            self.var_xd_ax.set(x)
            self.var_xd_az.set(z)
        else:
            self.var_ret_x.set(x)
            self.var_ret_z.set(z)

    def _on_click_tab2_minimap(self, event):
        try:
            mode = self.var_map_click_mode.get()
            ix, iy = self.canvas_minimap.img_xy(event)
            if mode == "origin":
                self.var_orig_x.set(int(round(ix)))
                self.var_orig_y.set(int(round(iy)))
                return
            ox = float(self.var_orig_x.get())
            oy = float(self.var_orig_y.get())
            sx = float(self.var_scale_x.get()) or 4.0
            sz = float(self.var_scale_z.get()) or (16.0 / 3.0)
            x_3d = round((ix - ox) / sx, 2)
            z_3d = round((iy - oy) / sz, 2)
            if mode == "spawn":
                self.var_map_spawn_x.set(x_3d)
                self.var_map_spawn_z.set(z_3d)
            elif mode == "door":
                self.var_map_door_x.set(x_3d)
                self.var_map_door_z.set(z_3d)
            elif mode == "xdoor":
                self.var_xd_x.set(x_3d)
                self.var_xd_z.set(z_3d)
        except Exception:
            pass

    def _open_player_minimap_picker(self):
        self.var_recruit_custom_map.set(True)
        tmap = self.var_recruit_map_name.get().strip() or "mr99i04"
        p_img, ox, oy, sx, sz = self._get_active_map_calibration(tmap)

        dlg = tk.Toplevel(self)
        dlg.title(f"Choisir la position du joueur sur {tmap}")
        dlg.geometry("430x580")
        dlg.transient(self)
        dlg.grab_set()

        ttk.Label(
            dlg,
            text=f"🖱️ Cliquez sur la minimap de {tmap}\npour placer « {self.var_short_name.get()} » :",
            font=("Segoe UI", 9, "bold"),
            justify="center",
        ).pack(pady=(8, 4))

        bg_img = self._load_minimap_image(p_img, self._ds_mode_for(tmap))
        lbl_coords = ttk.Label(dlg, text="", font=("Segoe UI", 9, "bold"))

        def redraw():
            cv.clear(bg_img)
            px = ox + float(self.var_recruit_x.get()) * sx
            py = oy + float(self.var_recruit_z.get()) * sz
            cv.create_oval(px - 6, py - 6, px + 6, py + 6, fill="#9b59b6", outline="white", width=2)
            lbl_coords.configure(text=f"X = {self.var_recruit_x.get()}   |   Z = {self.var_recruit_z.get()}")

        cv = ZoomCanvas(dlg, redraw)
        cv.toolbar(dlg).pack(fill="x", padx=6)
        cv.pack(pady=4)
        lbl_coords.pack(pady=4)

        def on_click(ev):
            ix, iy = cv.img_xy(ev)
            self.var_recruit_x.set(round((ix - ox) / sx, 2))
            self.var_recruit_z.set(round((iy - oy) / sz, 2))
            redraw()

        cv.bind("<Button-1>", on_click)
        cv.bind("<B1-Motion>", on_click)
        redraw()

        ttk.Button(dlg, text="✅ Valider cette position", style="Accent.TButton", command=dlg.destroy).pack(pady=6)

    def _on_click_npc_minimap(self, event):
        try:
            tmap = self.var_npc_target_map.get().strip()
            _, ox, oy, sx, sz = self._get_active_map_calibration(tmap)
            ix, iy = self.canvas_npc_map.img_xy(event)
            x_3d = round((ix - ox) / sx, 2)
            z_3d = round((iy - oy) / sz, 2)
            self.var_npc_x.set(x_3d)
            self.var_npc_z.set(z_3d)
            self.var_recruit_x.set(x_3d)
            self.var_recruit_z.set(z_3d)
        except Exception:
            pass

    def _start_source(self):
        """Source des occupants de map : la ROM de départ choisie, sinon l'arbre `rom/extracted` (la base du projet,
        point de départ réel de la compilation) lu directement, sans reconstruire de ROM."""
        base = self.var_base_rom.get().strip() if hasattr(self, "var_base_rom") else ""
        if base:
            path = ROOT / base
            return ndspy.rom.NintendoDSRom.fromFile(str(path)) if path.is_file() else None

        class _Tree:
            def getFileByName(self, name):
                return (EXTRACTED / name).read_bytes()
        return _Tree()

    def _read_rom_npcs(self, map_name: str) -> list[tuple[int, int, tuple[float, float, float], float]]:
        try:
            rom = self._start_source()
            if rom is None:
                return []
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
        self._occupant_refs = []
        for cid, inst, (x, y, z), angle in rom_npcs:
            count += 1
            cname = by_id.get(cid, f"ID {cid}")
            gone = self._removal_index(tmap, cid, inst, x, z) is not None
            self.lst_existing_npcs.insert(
                "end", f"[ROM{' ✗ RETIRÉ' if gone else '   '}] #{count} | {cname} (ID {cid}) -> X={x:.1f}, Z={z:.1f} "
                       f"({angle:.0f}°)"
            )
            if gone:
                self.lst_existing_npcs.itemconfig("end", foreground="#999999")
            self._occupant_refs.append(("rom", cid, inst, x, z, cname))

        # Ajouter aussi les PNJ et Joueurs en attente dans la Queue sur cette map !
        for q_item in self.pending_queue:
            if q_item["kind"] == "npc" and q_item["target_map"] == tmap:
                count += 1
                self.lst_existing_npcs.insert(
                    "end",
                    f"[QUEUE] #{count} | PNJ {q_item['char_name']} -> X={q_item['x']:.1f}, Z={q_item['z']:.1f} ({q_item['direction']:.0f}°)",
                )
                self._occupant_refs.append(("queue", self.pending_queue.index(q_item)))
            elif q_item["kind"] == "player" and q_item.get("use_custom_map") and q_item.get("custom_map") == tmap:
                self.lst_existing_npcs.insert(
                    "end",
                    f"[QUEUE] ⚽ Joueur {q_item['full_name']} -> X={q_item['rx']:.1f}, Z={q_item['rz']:.1f}",
                )
                self._occupant_refs.append(None)

        if count == 0 and not any(
            q["kind"] == "player" and q.get("use_custom_map") and q.get("custom_map") == tmap
            for q in self.pending_queue
        ):
            self.lst_existing_npcs.insert("end", f"(Aucun PNJ sur {tmap} pour l'instant)")
            self._occupant_refs.append(None)
        self._refresh_all_map_canvases()

    def _removal_index(self, tmap: str, cid: int, inst: int, x: float, z: float) -> int | None:
        """Indice dans la file d'un retrait qui vise ce PNJ de la ROM, ou None."""
        for i, q in enumerate(self.pending_queue):
            if (q["kind"] == "npc_remove" and q["target_map"] == tmap and q["char_id"] == cid
                    and q["instance"] == inst and abs(q["x"] - x) < 0.05 and abs(q["z"] - z) < 0.05):
                return i
        return None

    def _on_remove_occupant(self):
        """Retire (ou rétablit) l'occupant sélectionné : un PNJ de la ROM devient un « retrait » du projet,
        un PNJ de la file est simplement supprimé de la file."""
        sel = self.lst_existing_npcs.curselection()
        if not sel or sel[0] >= len(self._occupant_refs) or self._occupant_refs[sel[0]] is None:
            messagebox.showinfo("Occupants", "Sélectionne d'abord un PNJ dans la liste.")
            return
        ref = self._occupant_refs[sel[0]]
        tmap = self.var_npc_target_map.get().strip()
        if ref[0] == "queue":
            item = self.pending_queue.pop(ref[1])
            self._set_editing_mode(None)
            self.log(f"🗑️ PNJ '{item['title']}' retiré de la file d'attente.")
        else:
            _, cid, inst, x, z, cname = ref
            idx = self._removal_index(tmap, cid, inst, x, z)
            if idx is not None:
                self.pending_queue.pop(idx)
                self.log(f"↩️ {cname} (ID {cid}) rétabli sur {tmap}.")
            else:
                self.pending_queue.append({
                    "kind": "npc_remove", "target_map": tmap, "char_id": cid, "instance": inst, "x": x, "z": z,
                    "char_name": cname, "title": f"Retrait de {cname} (ID {cid})",
                    "target_desc": f"{tmap} (X={x:.1f}, Z={z:.1f})",
                })
                self.log(f"🗑️ {cname} (ID {cid}) sera retiré de {tmap} à la compilation.")
        self._refresh_queue_ui()

    def _refresh_all_map_canvases(self):
        # 1. Canvas de l'onglet 2 (Minimap en cours d'edition avec Origine + Porte + Spawn)
        if hasattr(self, "canvas_minimap"):
            p = ROOT / self.var_minimap_png.get().strip()
            self.config(cursor="watch")
            self.update_idletasks()
            img = self._load_minimap_image(p, self._ds_mode_for())
            self.config(cursor="")
            self._update_ds_info(p)
            self.canvas_minimap.clear(img)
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
                half_h = max(4.0, (float(self.var_map_door_lz.get()) * sz) / 2.0)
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

                # Portes supplementaires : cyan numerotees ; la porte du formulaire en jaune
                def draw_door(x, z, lx, lz, color, label):
                    cx, cy = ox + x * sx, oy + z * sz
                    hw, hh = max(5.0, lx * sx / 2.0), max(4.0, lz * sz / 2.0)
                    self.canvas_minimap.create_rectangle(
                        cx - hw, cy - hh, cx + hw, cy + hh, outline=color, width=2, fill=color, stipple="gray25")
                    self.canvas_minimap.create_text(cx, cy, text=label, fill="white", font=("Segoe UI", 8, "bold"))
                for i, xd in enumerate(self.extra_doors, 1):
                    draw_door(xd["x"], xd["z"], xd["lx"], xd["lz"], "#00bcd4", str(i))
                if self.var_map_click_mode.get() == "xdoor":
                    draw_door(float(self.var_xd_x.get()), float(self.var_xd_z.get()),
                              float(self.var_xd_lx.get()), float(self.var_xd_lz.get()), "#ffd600", "+")
            except Exception:
                pass

        self._refresh_entry_preview()

        # 2. Canvas interactif de l'onglet 3 (utilise la minimap de la map cible, meme si elle est en Queue !)
        if hasattr(self, "canvas_npc_map"):
            tmap = self.var_npc_target_map.get().strip()
            self.canvas_npc_map.clear(None)
            try:
                p_npc, ox, oy, sx, sz = self._get_active_map_calibration(tmap)
                self.canvas_npc_map.clear(self._load_minimap_image(p_npc, self._ds_mode_for(tmap)))

                self.canvas_npc_map.create_line(ox - 6, oy, ox + 6, oy, fill="#aaaaaa", width=1)
                self.canvas_npc_map.create_line(ox, oy - 6, ox, oy + 6, fill="#aaaaaa", width=1)

                # PNJ deja dans la ROM en bleu
                for cid, inst, (ex, ey, ez), _ in self._read_rom_npcs(tmap):
                    px = ox + ex * sx
                    py = oy + ez * sz
                    gone = self._removal_index(tmap, cid, inst, ex, ez) is not None
                    self.canvas_npc_map.create_oval(px - 4, py - 4, px + 4, py + 4,
                                                    fill="#777777" if gone else "#00a2ff", outline="white")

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
    STAGE_LABELS = (
        ("blender", "Extraction de la scène depuis Blender"),
        ("make_test_rom_scene", "Import de la scène 3D (modèle, textures, collisions)"),
        ("build_rom", "Construction de la ROM"),
        ("fix_test_minimap", "Minimap et nettoyage de la caravane"),
        ("separate_custom_map", "Création de la map et de sa porte principale"),
        ("add_map_door", "Portes supplémentaires"),
        ("enable_map_encounters", "Défis de foot aléatoires"),
        ("move_luca_recruitment", "Placement du joueur recruté"),
        ("add_map_npc", "Placement du PNJ"),
    )

    def _stage_label(self, cmd: list[str]) -> str:
        joined = " ".join(str(c) for c in cmd).lower()
        return next((txt for key, txt in self.STAGE_LABELS if key in joined), "Traitement")

    def _progress_start(self, total: int):
        self._prog_total, self._prog_done = max(1, total), 0
        self.after(0, lambda: (self.progress.configure(value=0),
                               self.simple_progress.configure(value=0),
                               self.lbl_progress.configure(text="Démarrage…", foreground=""),
                               self.simple_progress_label.configure(text="Démarrage…", foreground="")))

    def _progress_stage(self, label: str):
        done, total = self._prog_done, self._prog_total
        text = f"Étape {min(done + 1, total)}/{total} — {label}…"
        self.after(0, lambda: (self.lbl_progress.configure(text=text, foreground=""),
                               self.simple_progress_label.configure(text=text, foreground="")))

    def _progress_tick(self):
        self._prog_done += 1
        pct = min(100.0, 100.0 * self._prog_done / self._prog_total)
        self.after(0, lambda: (self.progress.configure(value=pct), self.simple_progress.configure(value=pct)))

    def _progress_end(self, ok: bool, text: str):
        self.after(0, lambda: (self.progress.configure(value=100 if ok else self.progress["value"]),
                               self.simple_progress.configure(value=100 if ok else self.simple_progress["value"]),
                               self.lbl_progress.configure(text=text, foreground="#1b7f3b" if ok else "#c0392b"),
                               self.simple_progress_label.configure(
                                   text=text, foreground="#1b7f3b" if ok else "#c0392b")))

    def _run_cmd(self, cmd: list[str]):
        self._progress_stage(self._stage_label(cmd))
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        )
        assert proc.stdout is not None
        tail: list[str] = []
        for line in proc.stdout:
            self.log(line.rstrip())
            if line.strip():
                tail = (tail + [line.rstrip()])[-3:]
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(
                f"La commande s'est terminée avec le code d'erreur {rc}.\n" + "\n".join(tail))
        self._progress_tick()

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

    def _browse_save_file(self, var: tk.StringVar):
        p = filedialog.askopenfilename(
            initialdir=str(ROOT / "saves"), filetypes=[("Sauvegarde Nintendo DS", "*.sav"), ("Tous", "*.*")]
        )
        if p:
            var.set(p)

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
    try:
        app = ModStudioApp()
        app.mainloop()
    except Exception:
        crash = ROOT / "state/mod_studio_crash.log"
        crash.parent.mkdir(parents=True, exist_ok=True)
        crash.write_text(traceback.format_exc(), encoding="utf-8")
        try:
            messagebox.showerror(
                "IE2 Mod Studio — erreur de démarrage",
                f"Le Studio n'a pas pu démarrer.\n\nLe diagnostic est enregistré dans :\n{crash}",
            )
        except Exception:
            pass
        raise
