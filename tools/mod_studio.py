"""
IE2 Mod Studio v7.1 — Projets validés, compilation transactionnelle et multi-maps.

Le Studio regroupe la création de joueurs, l'import de maps 3D, les minimaps,
les connexions, les défis et les PNJ dans une file de projet enregistrable.
Le Studio valide les fichiers avant compilation, conserve plusieurs maps dans une
même ROM et ne remplace la dernière ROM valide qu'après un succès complet.
"""
from __future__ import annotations

import json
import base64
import binascii
import io
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import traceback
import zipfile
import tkinter as tk
import customtkinter as ctk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, scrolledtext, ttk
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
import worldmap_destination
import player_profile
import player_package
import player_start_state
import player_random_encounter
import recruitment_challenges
import stat_generator
from restore_hokkaido_exit import restore_stale_hokkaido_exit
from studio_map_preview import MapPreview, calculate_calibration, draw_facing
from player_preview_card import PlayerPreviewCard
import equipment_tab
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
    f0_off = 0x20 + struct.unpack_from("<I", d, tbl_off + 4)[0]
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
        self.location_details={}
        self.team_levels={}
        self.encounter_maps=set()
        self.school_choices=[('Comme le modèle de recrutement',None)]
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
        team_header=bytes(rom.getFileByName('data_iz/logic/fr/team.pkh'))
        team_body=bytes(rom.getFileByName('data_iz/logic/fr/team.pkb'))
        team_count=struct.unpack_from('<H',team_header,0x16)[0]
        self.team_levels={struct.unpack_from('<I',team_header,0x30+4*i)[0]:
                          tuple(team_body[i*add_character.TEAM_RECORD+0x36:i*add_character.TEAM_RECORD+0x3a])
                          for i in range(team_count)}
        ub = bytes(rom.getFileByName("data_iz/logic/fr/unitbase.dat"))
        self.unitbase=ub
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
        self.location_details.clear()
        from separate_custom_map import raw_entries,plain
        from add_map_travel_exit import fields_offset
        scene_entries=raw_entries(rom,fix_test_minimap.EVE)
        map_index=bytes(rom.getFileByName('data_iz/logic/mapidx.dat'))
        self.encounter_maps.clear()
        for offset in range(0,len(map_index),12):
            name=map_index[offset:offset+8].split(b'\0')[0]
            area=struct.unpack_from('<H',map_index,offset+8)[0]
            key=25040000+area
            if not name.startswith(b'mr') or key not in scene_entries:
                continue
            try:
                player_random_encounter.current_profile(plain(scene_entries[key]))
                self.encounter_maps.add(name.decode('ascii'))
            except (ValueError,struct.error,UnicodeDecodeError):
                pass
        school_file=bytes(rom.getFileByName('data_iz/logic/fr/schinfo.dat'))
        school_names=[(decode_ie2_text(school_file[i:i+40]),i//48) for i in range(0,min(len(school_file),256*48),48)]
        empty_school=next((index for name,index in school_names if not name),0)
        self.school_choices=[('Comme le modèle de recrutement',None),('Aucune école',empty_school)]+[(f'{name} ({index})',index) for name,index in school_names if name]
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
                    map_name=next((value for _,_,value in recs if re.fullmatch(r'mr\d\d[a-z]\d\d',value)),None)
                    if map_name:
                        geographic={1:'Tokyo',2:'Tokyo',3:'Tokyo',7:'Tokyo',8:'Tokyo',9:'Nara',10:'Hokkaïdo',11:'Kyoto',12:'Ehime',13:'Osaka',14:'Fukuoka',15:'Okinawa',16:'Mont Fuji'}
                        zone_name=geographic.get(int(map_name[2:4]),zone_name)
                    position=None
                    if key in scene_entries:
                        data=plain(scene_entries[key])
                        for rid,off,size,op in fix_test_minimap.records(data):
                            if op==0x305A and data[off+6]>=5:
                                start=fields_offset(data[off:off+size])
                                if struct.unpack_from('<I',data,off+start)[0]==65551:
                                    position=tuple(value/4096 for value in struct.unpack_from('<3i',data,off+start+8))
                    self.location_details[pid]=dict(map=map_name,position=position,region=zone_name,hint=place_desc)
                    self.locations.append((pid,f"📍 {zone_name} — {place_desc} (modèle : {short_n}, ID {pid})"))

        self.locations.sort(key=lambda value:value[1].casefold())
        # Some recruitment scripts refer to special generated teams (495-498),
        # absent from team.dat. Keep their exact encounter location while using
        # a real challenge team from the nearest compatible location.
        native=[]
        for pid,_ in self.locations:
            key=add_character.SEARCH_KEY_BASE+pid
            if key not in scene_entries:
                continue
            data=plain(scene_entries[key])
            teams={struct.unpack_from('<I',data,i+8)[0] for i in range(len(data)-12)
                   if data[i:i+8]==add_character.MATCH_PATTERN}
            if len(teams)!=1:
                continue
            team=next(iter(teams))
            info=self.location_details[pid]
            info['script_team']=team
            if team in add_character.CHALLENGE_TEAM_KEYS:
                info['challenge_team_template']=team
                info['search_model_id']=pid
                native.append((pid,info))
        for pid,info in self.location_details.items():
            if 'challenge_team_template' in info or not native:
                continue
            x=info.get('position')
            def distance(candidate):
                y=candidate[1].get('position')
                return (x[0]-y[0])**2+(x[2]-y[2])**2 if x and y else float('inf')
            closest_id,closest=min(native,key=lambda c:(c[1].get('map')!=info.get('map'),
                                               c[1].get('region')!=info.get('region'),
                                               distance(c),c[0]))
            info['challenge_team_template']=closest['challenge_team_template']
            info['search_model_id']=closest_id
        self.loaded = True

    # ---- Tenues : table data_iz/logic/wearset.dat (484 lignes de 12 octets) -------------------------------------
    # Le champ +0x50 de la fiche (2 octets) = numero de ligne. Une ligne donne l'equipe (octet 0), le groupe de corps
    # (octet 4 : sprite pcb `groupe*100`, +10000 pour la corpulence 1) et la palette de couleurs (octets 6-7 : cle ppb).
    # Constate en jeu : ligne 403 = survetement, 467 = manteau sombre, 396 = veste olive ; un groupe sans sprite pcb
    # n'affiche que la tete.
    def _load_wear(self, rom):
        ws = bytes(rom.getFileByName("data_iz/logic/wearset.dat"))
        sch = bytes(rom.getFileByName("data_iz/logic/fr/schinfo.dat"))
        names = [decode_ie2_text(sch[i * 48:i * 48 + 40]) for i in range(len(sch) // 48)]

        def school(team: int) -> str:
            a = team
            if a >= len(names) or not names[a]:
                return f"Équipe {team}"
            return names[a]

        self.wear_rows = [
            {"row": i, "team": ws[i * 12], "school": school(ws[i * 12]), "group": ws[i * 12 + 4],
             "pal": struct.unpack_from("<H", ws, i * 12 + 6)[0], "model_group": ws[i * 12 + 8]}
            for i in range(len(ws) // 12)
        ]
        self.body_model_keys={}
        for bank in ('pbb','psb'):
            header=bytes(rom.getFileByName(f'data_iz/model/char/{bank}.pkh'))
            count=struct.unpack_from('<H',header,0x16)[0]
            self.body_model_keys[bank]={struct.unpack_from('<I',header,0x30+12*i)[0] for i in range(count)}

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

    KIND_LABEL = {"worldmap": "🌍 Destination", "map": "🗺️ Map", "npc": "🚶 PNJ", "npc_remove": "🗑 Retrait PNJ", "player": "⚽ Joueur", "equipment": "🥾 Équipement"}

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

    def __init__(self, parent: tk.Widget, db: GameDatabase, title: str, default_mode: str, on_select, unique_shapes=False):
        super().__init__(parent)
        self.title(title)
        self.geometry("900x650")
        self.minsize(800, 540)
        self.db = db
        self.on_select = on_select
        self.unique_shapes=unique_shapes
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
        seen_shapes=set()
        for ch in self.db.characters:
            if el != "Tous" and ch.elem_label != el:
                continue
            if self.unique_shapes and self.db.is_full_sprite(ch):
                continue
            if q and (
                q not in ch.full_name.lower()
                and q not in ch.short_name.lower()
                and q not in str(ch.pid)
                and q not in str(ch.index)
            ):
                continue
            if self.unique_shapes:
                if ch.spr_id in seen_shapes:continue
                seen_shapes.add(ch.spr_id)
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

        noun='coiffures' if self.unique_shapes else 'personnages'
        self.lbl_count.config(text=f"{total} {noun} affichés")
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


class HeadPaletteEditor(tk.Toplevel):
    """Reuse a native animated sprite shape and edit its 15 visible colors."""
    def __init__(self,parent,db,source,on_select,shape=None,palette=None,colors=None):
        super().__init__(parent)
        self.title('Coiffure et couleurs 2D')
        self.geometry('780x640')
        self.minsize(660,540)
        self.transient(parent.winfo_toplevel())
        self.db=db
        self.on_select=on_select
        self.source=source
        self.shape=shape if shape is not None else source.spr_id
        self.palette_source=palette if palette is not None else source.pal_id
        self.custom_colors=list(colors) if colors else None
        self.palette_labels={}
        top=ttk.Frame(self,padding=10)
        top.pack(fill='x')
        self.lbl_shape=ttk.Label(top,text='')
        self.lbl_shape.pack(side='left',fill='x',expand=True)
        ttk.Button(top,text='Choisir une coiffure…',command=self._pick_shape).pack(side='right')
        preset=ttk.Frame(self,padding=(10,0,10,6))
        preset.pack(fill='x')
        ttk.Label(preset,text='Couleurs existantes pour cette coiffure :').pack(anchor='w')
        self.var_preset=tk.StringVar()
        self.cb_preset=ttk.Combobox(preset,textvariable=self.var_preset,state='readonly')
        self.cb_preset.pack(fill='x')
        self.cb_preset.bind('<<ComboboxSelected>>',self._select_preset)
        body=ttk.Frame(self,padding=10)
        body.pack(fill='both',expand=True)
        self.lbl_atlas=tk.Label(body,bg='#202838',relief='solid',bd=1,cursor='hand2')
        self.lbl_atlas.pack(side='left',padx=(0,14),anchor='n')
        self.lbl_atlas.bind('<Button-1>',self._click_pixel)
        right=ttk.Frame(body)
        right.pack(side='left',fill='both',expand=True)
        ttk.Label(right,text='Palette de la tête',font=('Segoe UI',10,'bold')).pack(anchor='w')
        ttk.Label(right,text='Clique directement sur les cheveux ou la peau dans l’aperçu, ou choisis une case de couleur. Le changement s’applique à toutes les directions et animations.',wraplength=290).pack(anchor='w',pady=(3,8))
        self.swatches=ttk.Frame(right)
        self.swatches.pack(anchor='w')
        self.buttons=[]
        for index in range(15):
            button=tk.Button(self.swatches,text=f'{index+1:02d}',width=6,command=lambda i=index:self._choose_color(i))
            button.grid(row=index//3,column=index%3,padx=3,pady=3)
            self.buttons.append(button)
        ttk.Button(right,text='Reprendre les couleurs d’origine',command=self._reset_colors).pack(anchor='w',pady=(10,0))
        footer=ttk.Frame(self,padding=10)
        footer.pack(fill='x')
        ttk.Button(footer,text='Annuler',command=self.destroy).pack(side='right',padx=(5,0))
        ttk.Button(footer,text='Utiliser cette tête',command=self._save).pack(side='right')
        self._update_presets()
        self.grab_set()

    def _native_colors(self):
        raw=self.db.pph_map.get(self.palette_source) or self.db.pph_map.get(self.shape)
        if raw is None:raise ValueError('Palette de tête introuvable.')
        lut=bgr555_to_rgba_lut(raw)
        return ['#%02x%02x%02x'%tuple(int(v) for v in lut[i][:3]) for i in range(1,16)]

    def _update_presets(self):
        choices={}
        for ch in self.db.characters:
            if ch.spr_id==self.shape and ch.pal_id in self.db.pph_map:
                choices.setdefault(ch.pal_id,ch.full_name)
        if self.palette_source in self.db.pph_map:
            choices.setdefault(self.palette_source,'Palette actuelle')
        self.palette_labels={f'{name} — palette {key}':key for key,name in sorted(choices.items())}
        self.cb_preset.configure(values=list(self.palette_labels))
        self.var_preset.set(next((label for label,key in self.palette_labels.items() if key==self.palette_source),'') )
        self.lbl_shape.configure(text=f'Coiffure : {self.source.full_name} · forme {self.shape}')
        self._refresh()

    def _select_preset(self,event=None):
        self.palette_source=self.palette_labels[self.var_preset.get()]
        self.custom_colors=None
        self._refresh()

    def _pick_shape(self):
        CharacterGridPicker(self,self.db,'Choisir une coiffure 2D','body',self._set_shape,unique_shapes=True)

    def _set_shape(self,ch):
        self.source=ch
        self.shape=ch.spr_id
        self.palette_source=ch.pal_id
        self.custom_colors=None
        self._update_presets()
        self.grab_set()

    def _choose_color(self,index):
        colors=self.custom_colors or self._native_colors()
        _,value=colorchooser.askcolor(color=colors[index],parent=self,title=f'Couleur {index+1}')
        if value:
            self.custom_colors=list(colors)
            self.custom_colors[index]=value.lower()
            self._refresh()

    def _reset_colors(self):
        self.custom_colors=None
        self._refresh()

    def _click_pixel(self,event):
        if not hasattr(self,'_frame_data'):return
        x=event.x//self._preview_scale
        y=event.y//self._preview_scale
        column,row=x//self._cell,y//self._cell
        index=row*self._columns+column
        if index>=len(self._frames):return
        _,w,h,offset=self._frames[index]
        px,py=x%self._cell,y%self._cell
        if px>=w or py>=h:return
        n=py*w+px
        color_index=(self._frame_data[offset+n//2]>>(4*(n%2)))&15
        if color_index:self._choose_color(color_index-1)

    def _refresh(self):
        from character_sprite_import import _frames, _layout, render_block_atlas
        colors=self.custom_colors or self._native_colors()
        raw=self.db.pph_map.get(self.palette_source) or self.db.pph_map.get(self.shape)
        values=[]
        for value in colors:
            r,g,b=(int(value[i:i+2],16) for i in (1,3,5))
            values.append(((r*31+127)//255)|(((g*31+127)//255)<<5)|(((b*31+127)//255)<<10))
        palette=raw[:2]+struct.pack('<15H',*values)
        key=next((k for k in (self.shape*100,self.shape*100+50) if k in self.db.pch_entries),None)
        if key is None:raise ValueError('Sprite de tête introuvable.')
        offset,size=self.db.pch_entries[key]
        data=ndspy.lz10.decompress(self.db.pch_pkb[offset:offset+size])
        atlas,_=render_block_atlas(data,palette)
        self._frame_data=data
        self._frames=_frames(data)
        self._cell,self._columns,_=_layout(self._frames)
        self._preview_scale=max(1,min(2,384//atlas.width,384//atlas.height))
        if self._preview_scale>1:
            atlas=atlas.resize((atlas.width*self._preview_scale,atlas.height*self._preview_scale),Image.Resampling.NEAREST)
        photo=ImageTk.PhotoImage(atlas)
        self.lbl_atlas.configure(image=photo)
        self.lbl_atlas.image=photo
        for button,color in zip(self.buttons,colors):button.configure(bg=color,activebackground=color)

    def _save(self):
        self.on_select(self.shape,self.palette_source,self.custom_colors,self.source.full_name)
        self.destroy()


class ImagePreparationDialog(tk.Toplevel):
    """Preview the actual DS-sized, 15-color image before accepting it."""
    def __init__(self,parent,path,size,on_accept):
        super().__init__(parent)
        self.title(f'Préparer une image {size}×{size}')
        self.geometry('790x650')
        self.minsize(700,600)
        self.transient(parent.winfo_toplevel())
        self.source_path=Path(path)
        with Image.open(path) as opened:self.source=opened.convert('RGBA')
        self.size=size
        self.on_accept=on_accept
        self.prepared=None
        self.canvas_for_palette=None
        self.palette_candidates=[]
        self.selected_palette=[]
        self.palette_settings=None
        self.var_remove_white=tk.BooleanVar(value=all(min(self.source.getpixel(point)[:3])>=240
                                                 for point in ((0,0),(self.source.width-1,0),(0,self.source.height-1),(self.source.width-1,self.source.height-1))))
        self.var_method=tk.StringVar(value='details')
        self.var_margin=tk.IntVar(value=2)
        top=ttk.Frame(self,padding=10)
        top.pack(fill='x')
        ttk.Label(top,text=f'Source : {self.source.width}×{self.source.height} → {size}×{size}',font=('Segoe UI',10,'bold')).pack(anchor='w')
        ttk.Checkbutton(top,text='Retirer le fond blanc connecté aux bords',variable=self.var_remove_white,command=self._refresh).pack(anchor='w',pady=(5,0))
        methods=ttk.Frame(top)
        methods.pack(anchor='w',pady=(5,0))
        ttk.Label(methods,text='Réduction :').pack(side='left',padx=(0,8))
        ttk.Radiobutton(methods,text='Détails',value='details',variable=self.var_method,command=self._refresh).pack(side='left')
        ttk.Radiobutton(methods,text='Pixels nets',value='pixels',variable=self.var_method,command=self._refresh).pack(side='left',padx=(10,0))
        margin_row=ttk.Frame(top)
        margin_row.pack(anchor='w',pady=(5,0))
        ttk.Label(margin_row,text='Marge :').pack(side='left')
        tk.Scale(margin_row,from_=0,to=10,orient='horizontal',variable=self.var_margin,command=lambda *_:self._refresh(),length=180).pack(side='left')
        preview=ttk.Frame(self,padding=10)
        preview.pack(fill='both',expand=True)
        left=ttk.Frame(preview)
        left.pack(side='left',anchor='n',padx=(0,15))
        ttk.Label(left,text='Image source').pack(anchor='w')
        self.lbl_source=tk.Label(left,bg='#e0e0e0')
        self.lbl_source.pack(anchor='w')
        right=ttk.Frame(preview)
        right.pack(side='left',anchor='n')
        ttk.Label(right,text='Résultat avec la palette du jeu').pack(anchor='w')
        self.lbl_result=tk.Label(right,bg='#e0e0e0')
        self.lbl_result.pack(anchor='w')
        self.lbl_actual=tk.Label(right,bg='#e0e0e0')
        self.lbl_actual.pack(anchor='w',pady=(8,0))
        ttk.Label(right,text='Couleurs à garder (15 maximum)').pack(anchor='w',pady=(10,2))
        self.palette_frame=ttk.Frame(right)
        self.palette_frame.pack(anchor='w')
        ttk.Button(right,text='Choix automatique',command=self._reset_palette).pack(anchor='w',pady=(5,0))
        self.var_status=tk.StringVar(value='')
        ttk.Label(self,textvariable=self.var_status,wraplength=690).pack(anchor='w',padx=10)
        footer=ttk.Frame(self,padding=10)
        footer.pack(fill='x')
        ttk.Button(footer,text='Exporter le PNG pour retouche…',command=self._export_png).pack(side='left')
        ttk.Button(footer,text='Annuler',command=self.destroy).pack(side='right',padx=(5,0))
        self.btn_accept=ttk.Button(footer,text='Utiliser ce résultat',command=self._accept)
        self.btn_accept.pack(side='right')
        self._show_source()
        self._refresh()
        self.grab_set()

    @staticmethod
    def _on_checker(image,size):
        width,height=image.size
        background=Image.new('RGBA',(width,height),(245,245,245,255))
        for y in range(0,height,8):
            for x in range(0,width,8):
                if (x//8+y//8)%2:background.paste((215,215,215,255),(x,y,min(x+8,width),min(y+8,height)))
        background.alpha_composite(image)
        return background.resize(size,Image.Resampling.NEAREST)

    def _show_source(self):
        image=self.source.copy()
        image.thumbnail((280,280),Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(self._on_checker(image,image.size))
        self.lbl_source.configure(image=photo)
        self.lbl_source.image=photo

    def _refresh(self):
        from character_image_prepare import apply_selected_colors, candidate_colors, resized_canvas
        try:
            settings=(self.var_margin.get(),self.var_remove_white.get(),self.var_method.get())
            if settings!=self.palette_settings:
                self.canvas_for_palette=resized_canvas(self.source,self.size,margin=settings[0],
                                                        remove_white=settings[1],method=settings[2])
                self.palette_candidates=candidate_colors(self.canvas_for_palette)
                self.selected_palette=self.palette_candidates[:15]
                self.palette_settings=settings
            self.prepared=apply_selected_colors(self.canvas_for_palette,self.selected_palette)
            for child in self.palette_frame.winfo_children():child.destroy()
            for index,color in enumerate(self.palette_candidates):
                kept=color in self.selected_palette
                button=tk.Button(self.palette_frame,text='✓' if kept else '×',width=3,height=1,
                                 bg='#%02x%02x%02x'%color,
                                 fg='white' if sum(color)<380 else 'black',
                                 relief='sunken' if kept else 'raised',
                                 command=lambda chosen=color:self._toggle_palette_color(chosen))
                button.grid(row=index//8,column=index%8,padx=2,pady=2)
            large=self._on_checker(self.prepared,(256,256))
            actual=self._on_checker(self.prepared,(self.size,self.size))
            photo=ImageTk.PhotoImage(large)
            small=ImageTk.PhotoImage(actual)
            self.lbl_result.configure(image=photo)
            self.lbl_result.image=photo
            self.lbl_actual.configure(image=small)
            self.lbl_actual.image=small
            self.var_status.set(f'{len(self.selected_palette)}/15 couleurs gardées parmi {len(self.palette_candidates)} proposées. Cliquez pour garder ou retirer une couleur ; les pixels utilisent la couleur gardée la plus proche.')
            self.btn_accept.configure(state='normal')
        except ValueError as exc:
            self.prepared=None
            self.var_status.set(str(exc))
            self.btn_accept.configure(state='disabled')

    def _toggle_palette_color(self,color):
        if color in self.selected_palette:
            if len(self.selected_palette)==1:
                self.var_status.set('Gardez au moins une couleur.')
                return
            self.selected_palette.remove(color)
        elif len(self.selected_palette)<15:
            self.selected_palette.append(color)
        else:
            self.var_status.set('Retirez d’abord une couleur pour en choisir une autre (15 maximum).')
            return
        self._refresh()

    def _reset_palette(self):
        self.selected_palette=self.palette_candidates[:15]
        self._refresh()

    def _accept(self):
        if self.prepared is None:return
        self.on_accept(self.prepared,self.source_path.name)
        self.destroy()

    def _export_png(self):
        if self.prepared is None:return
        suggested=f'{self.source_path.stem}_{self.size}x{self.size}_retouche.png'
        path=filedialog.asksaveasfilename(parent=self,title='Enregistrer l’image à retoucher',
                                          initialfile=suggested,defaultextension='.png',
                                          filetypes=[('Image PNG','*.png')])
        if not path:return
        try:
            self.prepared.save(path,format='PNG')
        except OSError as exc:
            messagebox.showerror('Export impossible',str(exc),parent=self)
            return
        self.var_status.set(f'PNG enregistré : {path}. Retouchez-le, puis utilisez « Choisir… » dans le créateur pour importer cette version.')


def find_next_free_character_slot(data_root=None) -> tuple[int, int, int]:
    data_root=EXTRACTED if data_root is None else data_root
    ub_path = data_root / "data_iz/logic/fr/unitbase.dat"
    sr_path = data_root / "data_iz/logic/fr/usearch.dat"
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
        self.title("IE2 Mod Studio v7.1 — Inazuma Eleven 2 : Tempête de Feu")
        self.geometry("1500x920")
        self.minsize(1200, 780)
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color="#f3f6fb")

        self.db = GameDatabase()
        self._body_preview_catalog=None
        self._body_viewer=None
        self._placeholder_photo=ImageTk.PhotoImage(Image.new('RGB',(1,1),'#eef3fb'))
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.minimap_preview_img = None
        self.npc_map_preview_img = None

        # File d'attente (Queue) des elements a compiler : dicts {"kind": "map"|"player"|"npc", ...}
        self.pending_queue: list[dict[str, Any]] = []
        self.editing_queue_index: int | None = None
        self.compiling = False
        self.var_ui_mode = tk.StringVar(value="simple")
        self.var_target_rom=tk.StringVar(value="rom/build/mod_complet.nds")
        self.var_player_save_out=tk.StringVar(value="saves/test_luca.sav")
        self.var_base_rom=tk.StringVar(value="")
        self.var_roster_112=tk.BooleanVar(value=False)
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
        hdr=ctk.CTkFrame(self,height=82,corner_radius=0,fg_color="#ffffff",border_width=0)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr,text="⚡ IE2 Mod Studio",anchor="w",
                     font=ctk.CTkFont(family="Segoe UI",size=20,weight="bold"),
                     text_color="#172033").pack(anchor="w",padx=22,pady=(11,0))
        ctk.CTkLabel(hdr,text="Créez et assemblez votre mod Inazuma Eleven 2",anchor="w",
                     font=ctk.CTkFont(family="Segoe UI",size=12),
                     text_color="#64748b").pack(anchor="w",padx=22)
        ttk.Separator(self,orient="horizontal").pack(fill="x")

    def _build_project_settings_tab(self):
        root=self.tab_project
        title=ttk.Label(root,text="Paramètres du projet",style="Header.TLabel")
        title.pack(anchor="w",pady=(5,12))
        files=ttk.LabelFrame(root,text="Fichiers du projet",style="Section.TLabelframe",padding=12)
        files.pack(fill="x",pady=(0,10))
        files.columnconfigure(1,weight=1)
        for row,(label,var,save) in enumerate((
            ("ROM de sortie",self.var_target_rom,True),
            ("Sauvegarde",self.var_player_save_out,False),
            ("ROM de départ",self.var_base_rom,False),
        )):
            ttk.Label(files,text=label).grid(row=row,column=0,sticky="w",padx=(0,12),pady=6)
            ttk.Entry(files,textvariable=var).grid(row=row,column=1,sticky="ew",pady=6)
            browse=(lambda v=var:self._browse_save_file(v)) if label=="Sauvegarde" else (
                lambda v=var,s=save:self._browse_rom_file(v,save=s))
            ttk.Button(files,text="Choisir…",command=browse).grid(row=row,column=2,padx=(8,0),pady=6)
        ttk.Button(files,text="Utiliser la ROM originale",command=lambda:self.var_base_rom.set(""))\
            .grid(row=3,column=1,sticky="w",pady=(2,4))
        ttk.Label(files,text="ROM de départ vide = rom/original/jeu.nds.",foreground="#64748b")\
            .grid(row=4,column=0,columnspan=3,sticky="w",pady=(0,2))
        self.var_base_rom.trace_add("write",lambda *_:self._refresh_existing_npcs())

        options=ttk.LabelFrame(root,text="Capacité de l’équipe",style="Section.TLabelframe",padding=12)
        options.pack(fill="x",pady=(0,10))
        self.roster_112_checkbox=ttk.Checkbutton(
            options,text="Autoriser jusqu’à 112 joueurs au lieu de 100",
            variable=self.var_roster_112)
        self.roster_112_checkbox.pack(anchor="w")
        ttk.Label(options,text="S’applique à la ROM compilée et à sa sauvegarde. "
                  "Une ROM de départ déjà étendue conserve sa capacité.",
                  wraplength=560,foreground="#64748b").pack(anchor="w",pady=(4,0))

        display=ttk.LabelFrame(root,text="Affichage",style="Section.TLabelframe",padding=12)
        display.pack(fill="x",pady=(0,10))
        self.ui_mode_segment=ctk.CTkSegmentedButton(
            display,values=["Simple","Avancé"],width=170,height=32,corner_radius=8,
            command=self._on_ui_mode_segment)
        self.ui_mode_segment.set("Simple")
        self.ui_mode_segment.pack(anchor="w")

        folders=ttk.Frame(root)
        folders.pack(anchor="w",pady=(6,0))
        ttk.Button(folders,text="Ouvrir le dossier des ROMs",
                   command=lambda:self._open_folder(ROOT/"rom/build")).pack(side="left",padx=(0,8))
        ttk.Button(folders,text="Ouvrir le dossier des sauvegardes",
                   command=lambda:self._open_folder(ROOT/"saves")).pack(side="left")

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

        self.sidebar = ctk.CTkFrame(paned_h, width=240, corner_radius=12, fg_color="#18243b")
        self.sidebar.pack_propagate(False)
        paned_h.add(self.sidebar, weight=0)
        ctk.CTkLabel(
            self.sidebar, text="MON PROJET", anchor="w",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color="#8fa4c8",
        ).pack(fill="x", padx=18, pady=(20, 10))
        self.nav_buttons: list[ctk.CTkButton] = []
        for index, (icon, title) in enumerate((("⚙️", "Paramètres du projet"), ("⚽", "Joueur"), ("🗺️", "Map 3D"), ("🚶", "PNJ & dialogues"), ("🥾", "Équipement"))):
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

        def editor_tab(title):
            outer=ttk.Frame(self.notebook,padding=10)
            self.notebook.add(outer,text=title)
            return outer,outer
        self.tab_project_outer,self.tab_project=scroll_tab("Paramètres du projet")
        self._build_project_settings_tab()
        self.tab_player_outer,self.tab_player=editor_tab("Joueur")
        self.tab_map_outer,self.tab_map=editor_tab("Maps")
        self.tab_npc_outer,self.tab_npc=editor_tab("PNJ")
        self.tab_equipment_outer,self.tab_equipment=editor_tab("Équipement")

        self._build_tab_player()
        self._build_tab_map()
        self._build_tab_npc()
        self.equipment_editor=equipment_tab.EquipmentEditor(self.tab_equipment,self,ROM_ORIG)
        self.equipment_editor.pack(fill="both",expand=True)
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
        if hasattr(self,'_source_mode_changed'):
            self._source_mode_changed()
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

        btn_player = ttk.Frame(self.queue_panel)
        btn_player.pack(fill="x", pady=2)
        ttk.Button(
            btn_player, text="📦 Exporter le joueur", style="Action.TButton", command=self._on_player_package_export
        ).pack(side="left", fill="x", expand=True, padx=(0, 2))
        ttk.Button(
            btn_player, text="📥 Importer un joueur", style="Action.TButton", command=self._on_player_package_import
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
    def _editor_pages(self,parent,labels):
        footer=ttk.Frame(parent,padding=(0,8,0,0))
        footer.pack(side="bottom",fill="x")
        tabs=ttk.Notebook(parent)
        tabs.pack(fill="both",expand=True)
        pages={}
        for key,label in labels:
            page=ttk.Frame(tabs,padding=8)
            page.columnconfigure(0,weight=3)
            page.columnconfigure(1,weight=2)
            page.rowconfigure(0,weight=1)
            tabs.add(page,text=label)
            pages[key]=page
        return tabs,pages,footer

    def _local_scroll(self,parent,column=0):
        area=ScrollFrame(parent,autohide=True)
        area.grid(row=0,column=column,sticky="nsew",padx=(0,8))
        return area.body

    def _build_tab_player(self):
        self.player_tabs,self.player_pages,player_footer=self._editor_pages(self.tab_player,[
            ('profile','Identité & apparence'),('stats','Statistiques'),('moves','Techniques'),('recruit','Recrutement')])
        cols=self.player_pages['profile']
        left=self._local_scroll(cols)
        appearance_right=self._local_scroll(cols,1)
        recruit_left=self._local_scroll(self.player_pages['recruit'])
        recruit_right=self._local_scroll(self.player_pages['recruit'],1)
        stats_left=self._local_scroll(self.player_pages['stats'])
        moves_left=self._local_scroll(self.player_pages['moves'])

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

        profile_layout={(0,0):(0,0),(0,1):(1,0),(0,2):(2,0),(0,3):(3,0),
                        (1,0):(4,0),(1,1):(5,0),(1,2):(6,0),(1,3):(7,0),(2,0):(8,0),(2,1):(9,0)}
        for widget in f_id.grid_slaves():
            info=widget.grid_info()
            row,column=profile_layout[(int(info['row']),int(info['column']))]
            widget.grid_configure(row=row,column=column,columnspan=2,sticky='ew',padx=2)

        self.var_gender=tk.StringVar(value='Comme le modèle')
        self.var_grade=tk.StringVar(value='Comme le modèle')
        self.var_school=tk.StringVar(value='Comme le modèle de recrutement')
        for row,(caption,var,choices) in enumerate([
            ('Sexe',self.var_gender,list(player_profile.GENDERS)),
            ('Classe',self.var_grade,list(player_profile.GRADES)),
            ('École / équipe de la fiche',self.var_school,[self.var_school.get()])],10):
            field=ttk.Frame(f_id)
            field.grid(row=row,column=0,columnspan=2,sticky='ew',pady=3)
            ttk.Label(field,text=caption).pack(anchor='w')
            combo=ttk.Combobox(field,textvariable=var,values=choices,state='readonly')
            combo.pack(fill='x')
            if var is self.var_school:self.cb_profile_school=combo

        start_card=ttk.LabelFrame(recruit_left,text="Disponibilité du joueur",style="Section.TLabelframe",padding=8)
        start_card.pack(fill="x",pady=(0,6))
        self.var_player_start_mode=tk.StringVar(value='hillman')
        for value,label in (
            ('hillman','À chercher chez Hillman dès le début'),
            ('owned','Déjà dans mon équipe au début'),
            ('encounter','À battre dans un défi aléatoire avant de le recruter'),
        ):
            ttk.Radiobutton(start_card,text=label,variable=self.var_player_start_mode,value=value).pack(anchor='w',pady=2)
        encounter_card=ttk.Frame(start_card)
        encounter_card.pack(fill='x',pady=(6,0))
        ttk.Label(encounter_card,text='Lieu des défis aléatoires :').grid(row=0,column=0,sticky='w')
        self.var_encounter_map=tk.StringVar(value='')
        self.cb_encounter_map=ttk.Combobox(encounter_card,textvariable=self.var_encounter_map,state='readonly')
        self.cb_encounter_map.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(2,5))
        ttk.Label(encounter_card,text='Chance de rencontrer son équipe :').grid(row=2,column=0,sticky='w')
        self.var_encounter_chance=tk.StringVar(value='10 %')
        ttk.Combobox(encounter_card,textvariable=self.var_encounter_chance,
                     values=('5 %','10 %','20 %','30 %','50 %'),state='readonly',width=9).grid(row=2,column=1,sticky='w',padx=6)
        encounter_card.columnconfigure(0,weight=1)
        self._encounter_card=encounter_card
        def update_start_mode(*_):
            encounter_card.pack(fill='x',pady=(6,0)) if self.var_player_start_mode.get()=='encounter' else encounter_card.pack_forget()
        self.var_player_start_mode.trace_add('write',update_start_mode)
        update_start_mode()

        f_mod = ttk.LabelFrame(
            recruit_left, text="Lieu de rencontre", style="Section.TLabelframe", padding=8
        )
        f_mod.pack(fill="x", pady=(0, 6))
        f_mod.columnconfigure(1, weight=1)

        self._player_preview_job=None
        self.player_preview=PlayerPreviewCard(appearance_right)
        self.player_preview.pack(fill="x",pady=(0,6))
        appearance_card=ttk.LabelFrame(appearance_right,text="Apparence",style="Section.TLabelframe",padding=8)
        appearance_card.pack(fill="x")
        appearance_card.columnconfigure(0,weight=1)
        app_row = ttk.Frame(appearance_card)
        app_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))

        self.lbl_app_portrait = tk.Label(app_row, image=self._placeholder_photo, width=56, height=56, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_app_portrait.pack(side="left", padx=(0, 6))
        self.lbl_app_body = tk.Label(app_row, image=self._placeholder_photo, width=56, height=56, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_app_body.pack(side="left", padx=(0, 10))

        app_info = ttk.Frame(app_row)
        app_info.pack(side="left", fill="x", expand=True)
        self.lbl_app_name = ttk.Label(
            app_info, text="Olly Gammy (ID 979 • Slot 912 • Terre)", font=("Segoe UI", 9, "bold")
        )
        self.lbl_app_name.pack(anchor="w", pady=(0, 4))
        ttk.Button(
            app_info,
            text="Choisir l’apparence",
            style="Action.TButton",
            command=self._open_appearance_grid,
        ).pack(anchor="w")

        self.var_body_shape=tk.StringVar(value='Comme le modèle')
        ttk.Label(appearance_card,text='Gabarit du corps 3D et du sprite 2D').grid(row=1,column=0,columnspan=2,sticky='w',pady=(6,2))
        self.cb_body_shape=ttk.Combobox(appearance_card,textvariable=self.var_body_shape,
                                         values=list(player_profile.BODY_SHAPES),state='readonly')
        self.cb_body_shape.grid(row=2,column=0,sticky='ew')
        self.cb_body_shape.bind('<<ComboboxSelected>>',lambda _event:self._refresh_player_body_preview())
        ttk.Button(appearance_card,text='Voir en 3D…',command=self._open_body_shape_preview).grid(row=2,column=1,sticky='e',padx=(6,0))
        self.lbl_body_shape_note=ttk.Label(appearance_card,text='',wraplength=400)
        self.lbl_body_shape_note.grid(row=3,column=0,columnspan=2,sticky='w',pady=(3,4))

        self.var_custom_head_blend=tk.StringVar(value='')
        self.var_custom_head_blend.trace_add('write',lambda *_:(self._update_body_shape_preview_3d(),self._schedule_player_preview()))
        custom_head=ttk.LabelFrame(appearance_card,text='Tête 3D personnalisée (facultatif)',padding=6)
        custom_head.grid(row=4,column=0,columnspan=2,sticky='ew',pady=8)
        custom_head.columnconfigure(0,weight=1)
        ttk.Entry(custom_head,textvariable=self.var_custom_head_blend).grid(row=0,column=0,sticky='ew')
        def choose_custom_head():
            path=filedialog.askopenfilename(parent=self,title='Personnage Blender avec collections visage, coiffure et gabarit',filetypes=[('Blender','*.blend')])
            if path:self.var_custom_head_blend.set(path)
        ttk.Button(custom_head,text='Choisir…',command=choose_custom_head).grid(row=0,column=1,padx=4)
        ttk.Label(custom_head,text='Collections : visage, coiffure, gabarit. Os : head. Versions B/S automatiques.',wraplength=220).grid(row=1,column=0,columnspan=2,sticky='w',pady=(5,0))
        def show_custom_head_format():
            messagebox.showinfo(
                'Préparer la tête 3D dans Blender',
                'Noms exacts des collections (en minuscules) :\n'
                '• visage : un seul objet maillage pour le visage, avec les éventuels accessoires de tête.\n'
                '• coiffure : un seul objet maillage pour les cheveux.\n'
                '• gabarit : l’armature de référence, contenant un os nommé head.\n\n'
                'Chaque maillage doit avoir des UV et des faces triangulaires ou quadrangulaires non dégénérées. '
                'Chaque matériau utilisé doit avoir un nœud Image Texture avec une image ; plusieurs matériaux et images par maillage sont acceptés. '
                'Les images doivent être disponibles à l’ouverture du .blend et mesurer 8 à 1024 pixels par côté, avec des dimensions 8, 16, 32, 64, etc.\n\n'
                'Le nom des objets, matériaux, images et armatures est libre. '
                'Appliquez les modificateurs géométriques avant l’import ; le modificateur Armature est accepté. '
                'Enregistrez le .blend avant de compiler.\n\n'
                'Le Studio importe le visage et les cheveux comme une tête rigide liée à l’os head, '
                'en versions B et S. Le corps et les images 2D viennent du gabarit choisi dans le Studio ; '
                'les animations restent celles du jeu.',
                parent=self,
            )
        ttk.Button(custom_head,text='Voir le format Blender requis…',command=show_custom_head_format).grid(row=2,column=0,columnspan=2,sticky='w',pady=(5,0))

        custom_2d=ttk.LabelFrame(appearance_card,text='Images 2D personnalisées (facultatif)',padding=6)
        custom_2d.grid(row=5,column=0,columnspan=2,sticky='ew',pady=(0,8))
        custom_2d.columnconfigure(1,weight=1)
        self.var_custom_portrait=tk.StringVar(value='')
        self.var_custom_icon=tk.StringVar(value='')
        self.var_custom_sprite=tk.StringVar(value='')
        self.custom_portrait_png=None
        self.custom_icon_png=None
        self.custom_portrait_source=''
        self.custom_icon_source=''
        self.var_prepared_note=tk.StringVar(value='')
        for row,(label,variable,kind) in enumerate((('Portrait PNG 64×64',self.var_custom_portrait,'portrait'),('Icône de fiche PNG 32×32',self.var_custom_icon,'icon'))):
            ttk.Label(custom_2d,text=label).grid(row=row,column=0,sticky='w',padx=(0,5),pady=2)
            ttk.Entry(custom_2d,textvariable=variable).grid(row=row,column=1,sticky='ew',pady=2)
            def choose_image(var=variable,image_kind=kind):
                path=filedialog.askopenfilename(parent=self,title='Choisir une image PNG',filetypes=[('Image PNG','*.png')])
                if path:
                    setattr(self,f'custom_{image_kind}_png',None)
                    setattr(self,f'custom_{image_kind}_source','')
                    var.set(path)
                    self._refresh_prepared_note()
            ttk.Button(custom_2d,text='Choisir…',command=choose_image).grid(row=row,column=2,padx=(5,0),pady=2)
            ttk.Button(custom_2d,text='Depuis grande image…',command=lambda image_kind=kind:self._open_image_preparation(image_kind)).grid(row=row,column=3,padx=(5,0),pady=2)
        ttk.Label(custom_2d,text='Fond transparent conseillé ; 15 couleurs visibles maximum. Sans icône PNG explicite, le Studio crée la miniature du recrutement et de l’index depuis la tête animée choisie ci-dessous.',wraplength=520).grid(row=2,column=0,columnspan=3,sticky='w',pady=(5,0))
        previews=ttk.Frame(custom_2d)
        previews.grid(row=3,column=0,columnspan=3,sticky='w',pady=(6,0))
        for kind,title in (('portrait','Portrait'),('icon','Icône')):
            box=ttk.Frame(previews)
            box.pack(side='left',padx=(0,10),anchor='n')
            ttk.Label(box,text=title).pack(anchor='center')
            holder=tk.Frame(box,width=72,height=72,bg='#2d2d30',relief='solid',bd=1)
            holder.pack()
            holder.pack_propagate(False)
            label=tk.Label(holder,text='Aucun aperçu',wraplength=65,bg='#2d2d30',fg='white')
            label.pack(fill='both',expand=True)
            setattr(self,f'lbl_custom_{kind}',label)
        ttk.Label(previews,textvariable=self.var_prepared_note,wraplength=350).pack(side='left',padx=(10,0))
        self.var_custom_portrait.trace_add('write',lambda *_:self._refresh_custom_2d_previews())
        self.var_custom_icon.trace_add('write',lambda *_:self._refresh_custom_2d_previews())
        self._refresh_custom_2d_previews()
        head_choice=ttk.Frame(custom_2d)
        head_choice.grid(row=4,column=0,columnspan=3,sticky='ew',pady=(8,0))
        self.sprite_head_shape=None
        self.sprite_palette_source=None
        self.sprite_palette_colors=None
        self.lbl_sprite_head_choice=ttk.Label(head_choice,text='Coiffure 2D : comme le modèle d’apparence')
        self.lbl_sprite_head_choice.pack(side='left',fill='x',expand=True)
        ttk.Button(head_choice,text='Réinitialiser',command=self._clear_head_palette_choice).pack(side='right',padx=(4,0))
        ttk.Button(head_choice,text='Choisir coiffure et couleurs…',command=self._open_head_palette_editor).pack(side='right')
        sprite_row=ttk.Frame(custom_2d)
        sprite_row.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(8,0))
        sprite_row.columnconfigure(1,weight=1)
        ttk.Label(sprite_row,text='Option avancée : atlas dessiné à la main').grid(row=0,column=0,sticky='w',padx=(0,5))
        ttk.Entry(sprite_row,textvariable=self.var_custom_sprite).grid(row=0,column=1,sticky='ew')
        def export_sprite_template():
            if not hasattr(self,'selected_app_char'):
                messagebox.showerror('Sprites de carte','Choisis d’abord un modèle d’apparence.',parent=self)
                return
            path=filedialog.asksaveasfilename(parent=self,title='Exporter toutes les images du modèle',defaultextension='.png',filetypes=[('Image PNG','*.png')])
            if path:
                try:
                    from character_assets import CharacterAssets
                    from character_sprite_import import export_atlas
                    result=export_atlas(CharacterAssets(ROM_ORIG),self.selected_app_char.pid,Path(path))
                    messagebox.showinfo('Sprites exportés',f"{result['frames']} images dans {path} : cases {result['cell']}×{result['cell']}, 8 colonnes. Modifie chaque case puis charge ce PNG ci-dessous.",parent=self)
                except Exception as exc:messagebox.showerror('Export des sprites',str(exc),parent=self)
        ttk.Button(sprite_row,text='Exporter le modèle…',command=export_sprite_template).grid(row=0,column=2,padx=(5,0))
        def choose_sprite_atlas():
            path=filedialog.askopenfilename(parent=self,title='Choisir l’atlas modifié',filetypes=[('Image PNG','*.png')])
            if path:self.var_custom_sprite.set(path)
        ttk.Button(sprite_row,text='Charger les sprites modifiés…',command=choose_sprite_atlas).grid(row=1,column=0,columnspan=3,sticky='w',pady=(5,0))
        ttk.Button(sprite_row,text='Vérifier les images…',command=self._open_sprite_frames_viewer).grid(row=1,column=3,sticky='e',padx=(6,0),pady=(5,0))
        ttk.Label(sprite_row,text='Conserve la grille et les dimensions. Toutes les directions et animations de la tête sont incluses ; la tenue reste définie par le jeu.',wraplength=520).grid(row=2,column=0,columnspan=3,sticky='w',pady=(5,0))
        self.lbl_custom_sprite=tk.Label(sprite_row,bg='#2d2d30',relief='solid',bd=1)
        self.lbl_custom_sprite.grid(row=3,column=0,columnspan=3,sticky='w',pady=(5,0))
        self.var_custom_sprite.trace_add('write',lambda *_:self._refresh_custom_sprite_preview())
        self._refresh_custom_sprite_preview()

        region_bar=ttk.Frame(f_mod)
        region_bar.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,8))
        ttk.Label(region_bar,text='Filtrer par lieu :').pack(side='left')
        self.var_recruit_region=tk.StringVar(value='Tous les lieux')
        self.cb_recruit_region=ttk.Combobox(region_bar,textvariable=self.var_recruit_region,values=['Tous les lieux'],state='readonly')
        self.cb_recruit_region.pack(side='left',fill='x',expand=True,padx=5)
        self.var_recruit_region.trace_add('write',self._filter_recruit_locations)

        ttk.Label(f_mod, text="Lieu de rencontre de base (modèle de défi & région) :").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 1)
        )
        self.var_location = tk.StringVar(
            value="📍 Hokkaïdo — dans la vallée enneigée. (modèle : Glen, ID 898)"
        )
        self.cb_location = ttk.Combobox(f_mod, textvariable=self.var_location, state="readonly", height=25)
        self.cb_location.grid(row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=2)

        wins_bar=ttk.Frame(f_mod)
        wins_bar.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(5,3))
        ttk.Label(wins_bar,text='Défis à gagner avant recrutement :').pack(side='left')
        self.var_recruit_wins=tk.StringVar(value='1')
        ttk.Combobox(wins_bar,textvariable=self.var_recruit_wins,values=('1','2','3'),
                     state='readonly',width=4).pack(side='left',padx=8)

        rule_bar=ttk.Frame(f_mod)
        rule_bar.grid(row=4,column=0,columnspan=2,sticky='ew',pady=(2,4))
        rule_bar.columnconfigure(1,weight=1)
        ttk.Label(rule_bar,text='Niveau moyen adverse :').grid(row=0,column=0,sticky='w')
        self.var_recruit_level=tk.StringVar(value='Comme le modèle')
        ttk.Combobox(rule_bar,textvariable=self.var_recruit_level,
                     values=('Comme le modèle',)+tuple(str(i) for i in range(1,100)),
                     width=17).grid(row=0,column=1,sticky='w',padx=5,pady=2)
        self.var_recruit_rules=[tk.StringVar(value='Comme le modèle') for _ in range(3)]
        self.recruit_rule_rows=[]
        for idx,var in enumerate(self.var_recruit_rules,1):
            label=ttk.Label(rule_bar,text=f'Objectif du défi {idx} :')
            combo=ttk.Combobox(rule_bar,textvariable=var,
                               values=recruitment_challenges.RULE_CHOICES,
                               state='readonly',width=37)
            label.grid(row=idx,column=0,sticky='w',pady=2)
            combo.grid(row=idx,column=1,sticky='ew',padx=5,pady=2)
            self.recruit_rule_rows.append((label,combo))
            if idx>1:
                label.grid_remove();combo.grid_remove()
        self.var_recruit_level_note=tk.StringVar(value='')
        ttk.Label(rule_bar,textvariable=self.var_recruit_level_note,wraplength=460,
                  foreground='#64748b').grid(row=4,column=0,columnspan=2,sticky='w',pady=(3,0))
        self.var_recruit_level.trace_add('write',self._refresh_recruit_level_note)
        self.var_location.trace_add('write',self._refresh_recruit_level_note)
        ttk.Label(rule_bar,text='Orientation sur la map (°) :').grid(row=5,column=0,sticky='w',pady=2)
        self.var_recruit_direction=tk.DoubleVar(value=180.0)
        ttk.Combobox(rule_bar,textvariable=self.var_recruit_direction,
                     values=(0,45,90,135,180,225,270,315),width=10).grid(
                         row=5,column=1,sticky='w',padx=5,pady=2)
        ttk.Label(rule_bar,text='0° est · 90° sud · 180° ouest · 270° nord',
                  foreground='#64748b').grid(row=6,column=0,columnspan=2,sticky='w')

        self.var_recruit_custom_map = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            f_mod,
            text="Choisir une map personnalisée pour la rencontre",
            variable=self.var_recruit_custom_map,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 2))

        cm_bar=ttk.Frame(f_mod)
        cm_bar.grid(row=6,column=0,columnspan=2,sticky='ew')
        cm_bar.columnconfigure(0,weight=1)
        ttk.Label(cm_bar,text='Map où le rencontrer').grid(row=0,column=0,sticky='w')
        self.var_recruit_map_name=tk.StringVar(value='mr99i04')
        self.cb_recruit_map=ttk.Combobox(cm_bar,textvariable=self.var_recruit_map_name,values=[m for m,_,_ in CUSTOM_MAP_SLOTS])
        self.cb_recruit_map.grid(row=1,column=0,sticky='ew',pady=4)
        positions=ttk.Frame(cm_bar)
        positions.grid(row=2,column=0,sticky='w',pady=4)
        self.var_recruit_x=tk.DoubleVar(value=-3.5)
        self.var_recruit_z=tk.DoubleVar(value=10)
        for caption,var in [('X',self.var_recruit_x),('Z',self.var_recruit_z)]:
            ttk.Label(positions,text=caption).pack(side='left')
            ttk.Entry(positions,textvariable=var,width=8).pack(side='left',padx=5)
        self.lbl_hillman_prefix=ttk.Label(cm_bar,text='',wraplength=380)
        self.lbl_hillman_prefix.grid(row=3,column=0,sticky='w',pady=(8,3))
        self.var_recruit_hint=tk.StringVar(value='dans la nouvelle rue près du Pic du Nord.')
        self.recruit_hint_entry=ttk.Entry(cm_bar,textvariable=self.var_recruit_hint,width=38)
        self.recruit_hint_entry.grid(row=4,column=0,sticky='ew',pady=(0,8))
        self.lbl_recruit_hint_full=ttk.Label(f_mod,text='',wraplength=390,foreground='#64748b')
        self.lbl_recruit_hint_full.grid(row=7,column=0,columnspan=2,sticky='ew',pady=6)
        self._player_custom_placement=cm_bar
        def custom_placement_changed(*_):
            cm_bar.grid() if self.var_recruit_custom_map.get() else cm_bar.grid_remove()
            self._refresh_hillman_hint()
        self.var_recruit_custom_map.trace_add('write',custom_placement_changed)
        self.var_recruit_hint.trace_add('write',self._refresh_hillman_hint)
        self.var_short_name.trace_add('write',self._refresh_hillman_hint)
        self.var_location.trace_add('write',self._refresh_hillman_hint)
        custom_placement_changed()

        generator=ttk.LabelFrame(stats_left,text="Générateur de statistiques",style="Section.TLabelframe",padding=8)
        generator.pack(fill="x",pady=(0,8))
        self.var_gen_role=tk.StringVar(value='MF - Milieu')
        self.var_gen_level=tk.StringVar(value='Bon')
        row=ttk.Frame(generator)
        row.pack(fill='x')
        ttk.Label(row,text='Poste').pack(side='left')
        ttk.Combobox(row,textvariable=self.var_gen_role,values=['GK - Gardien','DF - Défenseur','MF - Milieu','FW - Attaquant'],state='readonly',width=18).pack(side='left',padx=6)
        ttk.Label(row,text='Niveau général').pack(side='left',padx=(8,0))
        ttk.Combobox(row,textvariable=self.var_gen_level,values=list(stat_generator.LEVELS),state='readonly',width=15).pack(side='left',padx=6)
        ttk.Label(generator,text='Atouts : choisis ses points forts (facultatif).').pack(anchor='w',pady=(8,2))
        assets=ttk.Frame(generator)
        assets.pack(fill='x')
        self.gen_assets={}
        for index,name in enumerate(stat_generator.ASSETS):
            variable=tk.BooleanVar(value=False)
            self.gen_assets[name]=variable
            ttk.Checkbutton(assets,text=name,variable=variable).grid(row=index//4,column=index%4,sticky='w',padx=(0,12),pady=2)
        ttk.Label(generator,text='Dribble favorise Précision et Puissance. Le niveau fixe le potentiel ; les atouts le répartissent.\nGénère les valeurs de départ et de niveau 99, puis ajuste-les librement.',wraplength=650).pack(anchor='w',pady=6)
        self.gen_status=tk.StringVar(value='Aucune génération appliquée.')
        actions=ttk.Frame(generator)
        actions.pack(fill='x')
        ttk.Button(actions,text='Générer / Relancer',style='Accent.TButton',command=self._generate_player_stats).pack(side='left')
        ttk.Label(actions,textvariable=self.gen_status,wraplength=450).pack(side='left',padx=10)

        f_stats = ttk.LabelFrame(stats_left, text="Statistiques (Départ / Niveau 99)", style="Section.TLabelframe", padding=6)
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
            moves_left, text="4 Techniques Spéciales & Niveau d'apprentissage", style="Section.TLabelframe", padding=6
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

        right=recruit_right

        f_dlg = ttk.LabelFrame(
            right,
            text="Répliques du Recrutement (max 44 caract./ligne, max 3 lignes, accents OK)",
            style="Section.TLabelframe",
            padding=8,
        )
        f_dlg.pack(fill="both", expand=True, pady=(0, 8))
        f_dlg.columnconfigure(1, weight=1)

        labels_dlg = dict(recruitment_challenges.LABELS[1])
        self.dlg_widgets: dict[int, tk.Text] = {}
        for row_idx, msg_num in enumerate(range(4,13)):
            lbl_text=labels_dlg.get(msg_num,'')
            ttk.Label(f_dlg, text=lbl_text).grid(row=row_idx, column=0, sticky="nw", pady=2)
            t = tk.Text(f_dlg, height=2, width=38, font=("Consolas", 9))
            t.grid(row=row_idx, column=1, sticky="ew", padx=4, pady=2)
            t.insert("1.0", add_character.NEW_TEXTS.get(msg_num,''))
            self.dlg_widgets[msg_num] = t

        for widget in f_dlg.grid_slaves():
            widget.grid_remove()
        self.var_player_dialog_step=tk.StringVar(value=list(labels_dlg.values())[0])
        dialog_step=ttk.Combobox(f_dlg,textvariable=self.var_player_dialog_step,values=list(labels_dlg.values()),state='readonly',width=25)
        dialog_step.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,8))
        def select_dialog_step(*_):
            for widget in self.dlg_widgets.values():
                widget.grid_remove()
            number=next(key for key,value in labels_dlg.items() if value==self.var_player_dialog_step.get())
            widget=self.dlg_widgets[number]
            widget.configure(height=5,width=28,wrap='word')
            widget.grid(row=1,column=0,columnspan=2,sticky='ew')
        self.var_player_dialog_step.trace_add('write',select_dialog_step)
        select_dialog_step()
        dialog_cache={1:{num:widget.get('1.0','end-1c') for num,widget in self.dlg_widgets.items() if num in labels_dlg}}
        active_count=[1]
        def change_dialog_count(*_):
            count=int(self.var_recruit_wins.get())
            if count==active_count[0]:return
            dialog_cache[active_count[0]]={num:self.dlg_widgets[num].get('1.0','end-1c')
                                           for num in labels_dlg}
            previous=dialog_cache[active_count[0]]
            values=dialog_cache.get(count)
            if values is None:
                values={num:previous.get(num,add_character.NEW_TEXTS.get(num,'')) for num in range(4,9)}
                values.update(recruitment_challenges.DEFAULT_EXTRA_TEXTS[count])
                dialog_cache[count]=values
            labels_dlg.clear();labels_dlg.update(recruitment_challenges.LABELS[count])
            for num in labels_dlg:
                widget=self.dlg_widgets[num]
                widget.delete('1.0','end');widget.insert('1.0',values.get(num,''))
            active_count[0]=count
            dialog_step.configure(values=list(labels_dlg.values()))
            self.var_player_dialog_step.set(next(iter(labels_dlg.values())))
        self.var_recruit_wins.trace_add('write',change_dialog_count)
        def show_recruit_rule_rows(*_):
            try: count=int(self.var_recruit_wins.get())
            except ValueError: count=1
            for idx,(label,combo) in enumerate(self.recruit_rule_rows,1):
                (label.grid if idx<=count else label.grid_remove)()
                (combo.grid if idx<=count else combo.grid_remove)()
        self.var_recruit_wins.trace_add('write',show_recruit_rule_rows)
        show_recruit_rule_rows()

        self.recruit_preview=MapPreview(recruit_right,self,self._recruit_preview_state,self._place_recruit_preview,
                                        title='Lieu de rencontre',size=320,get_direction=lambda:self.var_recruit_direction.get())
        self.recruit_preview.pack(fill='x',pady=8)
        self.recruit_preview.watch(self.var_location,self.var_recruit_custom_map,self.var_recruit_map_name,
                                   self.var_recruit_x,self.var_recruit_z,self.var_recruit_direction,self.var_base_rom)

        f_act = ttk.LabelFrame(player_footer, text="", style="Section.TLabelframe", padding=8)
        f_act.pack(fill="x")

        self.btn_queue_player = ttk.Button(
            f_act,
            text="Ajouter le joueur au projet",
            style="Accent.TButton",
            command=self._on_queue_add_player,
        )
        self.btn_queue_player.pack(side="right")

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

    def _filter_recruit_locations(self,*_):
        region=self.var_recruit_region.get()
        values=[label for pid,label in self.db.locations if region=='Tous les lieux' or self.db.location_details.get(pid,{}).get('region')==region]
        self.cb_location.configure(values=values)
        if values and self.var_location.get() not in values:self.var_location.set(values[0])

    def _recruit_preview_state(self):
        if self.var_recruit_custom_map.get():
            return self.var_recruit_map_name.get().strip(),(self.var_recruit_x.get(),0,self.var_recruit_z.get()),None,True
        try:pid=int(self.var_location.get().rsplit('ID ',1)[-1].rstrip(')'))
        except ValueError:pid=-1
        info=self.db.location_details.get(pid,{})
        return info.get('map') or '',info.get('position'),None,False

    def _place_recruit_preview(self,x,z):
        self.var_recruit_x.set(x)
        self.var_recruit_z.set(z)

    def _refresh_hillman_hint(self,*_):
        name=self.var_short_name.get().strip() or 'ce joueur'
        prefix=f"D'après ce qu'on m'a dit, {name} serait"
        self.lbl_hillman_prefix.configure(text='Hillman : '+prefix)
        if self.var_recruit_custom_map.get():
            text=prefix+' '+self.var_recruit_hint.get()
        else:
            try:pid=int(self.var_location.get().rsplit('ID ',1)[-1].rstrip(')'))
            except ValueError:pid=-1
            text='Indice du lieu : '+self.db.location_details.get(pid,{}).get('hint','Choisis un lieu de rencontre.')
        self.lbl_recruit_hint_full.configure(text=text)

    def _refresh_recruit_level_note(self,*_):
        if not hasattr(self,'var_recruit_level_note'):
            return
        value=self.var_recruit_level.get().strip()
        if value!='Comme le modèle':
            try:
                level=int(value)
                text=f'Équipe de défi : 4 adversaires au niveau {level}. Ce niveau n’est pas affiché pendant le mini-défi.'
            except ValueError:
                text='Entre un niveau de 1 à 99.'
        else:
            try: pid=int(self.var_location.get().rsplit('ID ',1)[-1].rstrip(')'))
            except ValueError: pid=-1
            info=self.db.location_details.get(pid,{})
            levels=self.db.team_levels.get(info.get('challenge_team_template'))
            text=('Niveaux du modèle dans la ROM originale : '+', '.join(str(v) for v in levels)
                  + f' · moyenne {sum(levels)/4:g}. Le mini-défi ne les affiche pas.'
                  if levels else 'Niveaux du modèle : disponibles après chargement de la base du jeu.')
        self.var_recruit_level_note.set(text)

    def _build_tab_map(self):
        identity=ttk.Frame(self.tab_map,padding=(0,0,0,8))
        self.map_identity_bar=identity
        identity.pack(fill="x")
        ttk.Label(identity,text="Nom de la zone",font=("Segoe UI Semibold",11)).pack(side="left")
        self.var_map_title=tk.StringVar(value="Nouvelle rue")
        ttk.Entry(identity,textvariable=self.var_map_title,width=30).pack(side="left",padx=8)
        ttk.Label(identity,text="Emplacement attribué automatiquement",foreground="#64748b").pack(side="right")
        self.map_tabs,self.map_pages,map_footer=self._editor_pages(self.tab_map,[
            ('visual','Visuel'),('doors','Portes'),('worldmap','Carte de ville'),('options','Défis')])
        self.map_footer=map_footer
        cols=self.map_pages['visual']
        left=self._local_scroll(cols)
        door_space=ttk.Frame(self.map_pages['doors'])
        door_space.grid(row=0,column=0,sticky='nsew',padx=(0,8))
        self.unified_door_tree=ttk.Treeview(door_space,columns=('destination','position'),show='headings',height=4,selectmode='browse')
        self.unified_door_tree.heading('destination',text='Destination')
        self.unified_door_tree.heading('position',text='Position X / Z')
        self.unified_door_tree.column('destination',width=155)
        self.unified_door_tree.column('position',width=120)
        self.unified_door_tree.pack(fill='x',pady=(0,4))
        self.unified_door_tree.bind('<<TreeviewSelect>>',self._select_unified_door)
        door_actions=ttk.Frame(door_space)
        door_actions.pack(fill='x',pady=(0,8))
        ttk.Button(door_actions,text='Ajouter une porte',command=self._new_unified_door).pack(side='left')
        ttk.Button(door_actions,text='Retirer',command=self._remove_unified_door).pack(side='left',padx=5)
        door_tabs=ttk.Notebook(door_space,style='Modern.TNotebook')
        door_tabs.pack(fill='both',expand=True)
        primary_scroll=ScrollFrame(door_tabs,autohide=True)
        extra_scroll=ScrollFrame(door_tabs,autohide=True)
        door_tabs.add(primary_scroll,text="Liaison principale")
        door_tabs.add(extra_scroll,text="Autres portes")
        self.map_door_tabs=door_tabs
        doors_primary=primary_scroll.body
        doors_extra=extra_scroll.body
        options_left=self._local_scroll(self.map_pages['options'])
        worldmap_left=self._local_scroll(self.map_pages['worldmap'])
        self.worldmap_preview_host=ttk.Frame(self.map_pages['worldmap'])
        self.worldmap_preview_host.grid(row=0,column=1,sticky="nw",padx=8)

        f_src = ttk.LabelFrame(left, text="Modèle 3D", style="Section.TLabelframe", padding=6)
        f_src.pack(fill="x", pady=(0, 4))
        f_src.columnconfigure(1, weight=1)

        self.var_use_blend = tk.BooleanVar(value=True)
        source_modes=ttk.Frame(f_src)
        source_modes.grid(row=0,column=0,columnspan=3,sticky="w",pady=(0,8))
        ttk.Radiobutton(source_modes,text="Fichier Blender",variable=self.var_use_blend,value=True).pack(side="left")
        ttk.Radiobutton(source_modes,text="Dossier déjà préparé (avancé)",variable=self.var_use_blend,value=False).pack(side="left",padx=8)
        ttk.Label(f_src, text="Fichier .blend :").grid(row=1, column=0, sticky="w", pady=1)
        self.var_blend_file = tk.StringVar(value=str(ROOT / "rom/export/ma_map.blend"))
        ttk.Entry(f_src, textvariable=self.var_blend_file).grid(row=1, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_blend).grid(row=1, column=2, pady=1)

        ttk.Label(f_src, text="Blender :").grid(row=2, column=0, sticky="w", pady=1)
        self.var_blender_exe = tk.StringVar(value=str(BLENDER_DEFAULT))
        ttk.Entry(f_src, textvariable=self.var_blender_exe).grid(row=2, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_blender_exe).grid(row=2, column=2, pady=1)

        ttk.Label(f_src, text="Scène :").grid(row=3, column=0, sticky="w", pady=1)
        self.var_scene_dir = tk.StringVar(value="rom/export/ma_map_blender")
        ttk.Entry(f_src, textvariable=self.var_scene_dir).grid(row=3, column=1, sticky="ew", padx=4, pady=1)
        ttk.Button(f_src, text="Parcourir...", command=self._browse_scene_dir).grid(row=3, column=2, pady=1)

        ttk.Label(f_src,text="Utilise normalement ton fichier .blend. Le dossier préparé contient déjà le modèle exporté (scene.json, textures et géométrie).",wraplength=340,foreground='#64748b').grid(row=4,column=0,columnspan=3,sticky='w',pady=5)

        f_cal = ttk.LabelFrame(left, text="Minimap", style="Section.TLabelframe", padding=6)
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

        ttk.Label(grid_cal, text="Origine Y (px) :").grid(row=1, column=0, sticky="w", padx=12, pady=1)
        self.var_orig_y = tk.IntVar(value=136)
        ttk.Spinbox(grid_cal, from_=-512, to=512, textvariable=self.var_orig_y, width=7).grid(row=1, column=1, padx=4, pady=1)

        ttk.Label(grid_cal, text="Échelle X (px/u) :").grid(row=2, column=0, sticky="w", padx=4, pady=1)
        self.var_scale_x = tk.DoubleVar(value=4.0)
        ttk.Entry(grid_cal, textvariable=self.var_scale_x, width=9).grid(row=2, column=1, padx=4, pady=1)

        ttk.Label(grid_cal, text="Échelle Z (px/u) :").grid(row=3, column=0, sticky="w", padx=12, pady=1)
        self.var_scale_z = tk.DoubleVar(value=5.333333)
        ttk.Entry(grid_cal, textvariable=self.var_scale_z, width=9).grid(row=3, column=1, padx=4, pady=1)

        ttk.Button(f_cal,text="Calculer l’échelle depuis Blender…",command=self._open_scale_calculator).grid(row=5,column=0,columnspan=3,sticky='ew',pady=6)

        row_ds = ttk.Frame(f_cal)
        row_ds.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Label(row_ds, text="Rendu des couleurs", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        modes_row=ttk.Frame(row_ds)
        modes_row.pack(anchor="w")
        self.var_minimap_mode = tk.StringVar(value=minimap_ds.DEFAULT_MODE)
        for val, txt in minimap_ds.MODES:
            ttk.Radiobutton(modes_row, text=txt.split(" (")[0], value=val,
                            variable=self.var_minimap_mode).pack(side="left", padx=4)
        self.var_minimap_preview = tk.BooleanVar(value=True)
        ttk.Checkbutton(row_ds, text="Aperçu du rendu en jeu", variable=self.var_minimap_preview).pack(anchor="w",pady=4)
        self.lbl_ds_info = ttk.Label(f_cal, text="", font=("Segoe UI", 8), foreground="#555555", wraplength=310,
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
            doors_primary,
            text="Porte sélectionnée",
            style="Section.TLabelframe",
            padding=6,
        )
        f_doors.pack(fill="x", pady=(0, 4))
        f_doors.columnconfigure(1, weight=1)

        self.connections = load_connections()
        ttk.Label(f_doors, text="Destination :").grid(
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
            field=ttk.Frame(parent)
            field.grid(row=row,column=0,columnspan=2,sticky="ew",pady=3)
            ttk.Label(field,text=title,font=("Segoe UI",8,"bold")).pack(anchor="w")
            bar=ttk.Frame(field)
            bar.pack(anchor="w")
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
        ttk.Label(row_em, text="", font=("Segoe UI", 8)).pack(side="left", padx=6)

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
        ttk.Button(row_btn, text="Placer l’arrivée", command=self._auto_spawn_before_door).pack(side="left", padx=2)
        ttk.Button(row_btn, text="Porte large", command=self._door_full_width).pack(side="left", padx=2)
        ttk.Button(row_btn, text="Réinitialiser", command=self._reset_doors_defaults).pack(side="left", padx=2)

        self.var_direct_link=tk.BooleanVar(value=False)
        direct_check=ttk.Checkbutton(f_doors,text="Activer la liaison directe avec une autre map",variable=self.var_direct_link)
        for child in f_doors.grid_slaves():
            child.grid_configure(row=int(child.grid_info()['row'])+1)
        direct_check.grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,8))
        def toggle_direct_link(*_):
            def visit(widget):
                for child in widget.winfo_children():
                    if child is direct_check:
                        continue
                    if isinstance(child,(ttk.Entry,ttk.Combobox,ttk.Spinbox,ttk.Button)):
                        child.configure(state="normal" if self.var_direct_link.get() else "disabled")
                    visit(child)
            visit(f_doors)
        self.var_direct_link.trace_add('write',toggle_direct_link)
        direct_check.grid_remove()

        self._build_worldmap_controls(worldmap_left)

        # Section 3b : portes supplementaires
        f_extra = ttk.LabelFrame(
            doors_extra, text="Paramètres de la porte",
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
        self.tree_doors.configure(displaycolumns=('dest','pos'))
        # Internal selection model, not a second user-facing list.

        self.tree_doors.bind("<<TreeviewSelect>>", self._on_extra_door_select)

        ttk.Label(f_extra, text="Destination :").grid(row=1, column=0, sticky="w", pady=2)
        self.var_xd_conn = tk.StringVar(value="")
        self.cb_xd_conn = ttk.Combobox(f_extra, textvariable=self.var_xd_conn,
                                       values=[c[3] for c in self.connections], height=18)
        self.cb_xd_conn.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        self.cb_xd_conn.bind("<<ComboboxSelected>>", lambda _e: self._xd_apply_connection())
        self.cb_xd_conn.bind("<KeyRelease>", self._xd_filter_connections)

        ttk.Label(f_extra, text="Map / porte :", font=("Segoe UI", 8, "bold")).grid(
            row=2, column=0, sticky="w", pady=1)
        row_xd = ttk.Frame(f_extra)
        row_xd.grid(row=2, column=1, sticky="w", padx=4, pady=1)
        self.var_xd_dest = tk.StringVar(value="mr07b01")
        ttk.Entry(row_xd, textvariable=self.var_xd_dest, width=10).pack(side="left")
        ttk.Label(row_xd, text=" Retour (-1 : aucun) :").pack(side="left")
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
        ttk.Button(row_xb, text="Enregistrer cette porte", command=self._on_extra_door_add).pack(side="left", padx=2)
        ttk.Button(row_xb, text="📍 Placer sur la minimap",
                   command=lambda: self.var_map_click_mode.set("xdoor")).pack(side="left", padx=2)

        # Section 4 : Slot, Nom et Defis aleatoires
        f_out = ttk.LabelFrame(
            options_left,
            text="Rencontres dans cette zone",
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

        self.var_enable_encounters = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            row_title_enc,
            text="⚽ Activer les défis de foot aléatoires dans cette map",
            variable=self.var_enable_encounters,
        ).pack(side="left", padx=8)

        self.btn_queue_map = ttk.Button(
            map_footer,
            text="Ajouter la map au projet",
            style="Accent.TButton",
            command=self._on_queue_add_map,
        )
        self.btn_queue_map.pack(side="right")

        self._source_rows={row:list(f_src.grid_slaves(row=row)) for row in (1,2,3)}
        def source_mode_changed(*_):
            for row,widgets in self._source_rows.items():
                visible=(row==1 and self.var_use_blend.get()) or (row==3 and not self.var_use_blend.get()) or (row==2 and self.var_use_blend.get() and self.var_ui_mode.get()=='advanced')
                for widget in widgets:
                    widget.grid() if visible else widget.grid_remove()
        self._source_mode_changed=source_mode_changed
        self.var_use_blend.trace_add('write',source_mode_changed)
        source_mode_changed()

        # Le mode simple conserve les choix utiles et les cartes interactives.
        # Les chemins internes, calibrations et coordonnees numeriques restent disponibles en mode avance.
        for row in (2,):
            self._advanced_grid_widgets.extend(f_src.grid_slaves(row=row))
        # La calibration reste visible : tant qu'elle n'est pas automatique, elle est necessaire meme en mode simple.
        self._advanced_grid_widgets.append(info_box)
        for row in range(2, 7):
            self._advanced_grid_widgets.extend(f_doors.grid_slaves(row=row))
        for row in range(2, 7):
            self._advanced_grid_widgets.extend(f_extra.grid_slaves(row=row))
        self._advanced_grid_widgets.extend(f_out.grid_slaves(row=0))

        self.map_preview_host=ttk.Frame(self.map_tabs)
        right=ttk.Notebook(self.map_preview_host)
        right.pack(fill="both",expand=True)
        self.map_preview_tabs=right

        f_prev = ttk.LabelFrame(
            right, text="Minimap de cette zone", style="Section.TLabelframe", padding=8
        )
        right.add(f_prev,text="Cette map")

        mode_frame = ttk.Frame(f_prev)
        mode_frame.pack(fill="x", pady=(0, 4))
        ttk.Label(mode_frame, text="🖱️ Clic sur la carte déplace :", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.var_map_click_mode = tk.StringVar(value="spawn")
        rb_row = ttk.Frame(mode_frame)
        rb_row.pack(fill="x", pady=2)
        ttk.Radiobutton(
            rb_row, text="Arrivée", value="spawn", variable=self.var_map_click_mode
        ).pack(side="left", padx=(0, 6))
        ttk.Radiobutton(
            rb_row, text="Sortie", value="door", variable=self.var_map_click_mode
        ).pack(side="left", padx=(0, 6))



        self.canvas_minimap = ZoomCanvas(f_prev, self._refresh_all_map_canvases,view_w=336,view_h=336)
        self.canvas_minimap.toolbar(f_prev).pack(fill="x")
        self.canvas_minimap.pack(pady=6)
        self.canvas_minimap.bind("<Button-1>", self._on_click_tab2_minimap)
        self.canvas_minimap.bind("<B1-Motion>", self._on_click_tab2_minimap)

        preview_legend=ttk.Label(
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
        )
        preview_legend.pack(anchor="w",padx=4,pady=4)
        self._advanced_pack_widgets.append((preview_legend,dict(anchor="w",padx=4,pady=4)))
        self.map_mode_frame=mode_frame

        f_entry = ttk.LabelFrame(
            right, text="Aperçu de la map reliée (clic = placer le point d'arrivée)",
            style="Section.TLabelframe", padding=6,
        )
        right.add(f_entry,text="Map reliée")
        self.var_prev_mode = tk.StringVar(value="main")
        row_pm = ttk.Frame(f_entry)

        ttk.Label(row_pm, text="Aperçu de :", font=("Segoe UI", 8, "bold")).pack(side="left")
        ttk.Radiobutton(row_pm, text="Connexion principale", value="main",
                        variable=self.var_prev_mode).pack(side="left", padx=4)
        ttk.Radiobutton(row_pm, text="Autre porte", value="extra",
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
        for variable in (self.var_direct_link,self.var_entry_map,self.var_map_door_x,self.var_map_door_z):
            variable.trace_add('write',lambda *_:self._refresh_unified_doors())
        self._refresh_unified_doors()
        self._new_unified_door()
        self.map_tabs.bind('<<NotebookTabChanged>>',self._on_map_page_changed)
        self._on_map_page_changed()

    def _on_map_page_changed(self,*_):
        selected=self.map_tabs.select()
        page=next((key for key,value in self.map_pages.items() if str(value)==selected),'visual')
        if page=='worldmap':
            self.map_identity_bar.pack_forget()
        else:
            self.map_identity_bar.pack(fill='x',before=self.map_tabs)
        self.map_preview_host.grid_forget()
        if page in ('visual','doors'):
            self.map_preview_host.grid(in_=self.map_pages[page],row=0,column=1,sticky="n",padx=6)
            if page=='visual':
                self.map_preview_tabs.hide(1)
                self.map_mode_frame.pack_forget()
            else:
                self.map_preview_tabs.add(self.map_preview_tabs.winfo_children()[1],text="Map reliée")
                self.map_mode_frame.pack(fill="x",before=self.canvas_minimap.master.winfo_children()[1])
        self.btn_queue_map.pack_forget()
        self.btn_queue_worldmap.pack_forget()
        if page=='worldmap':
            self.btn_queue_worldmap.pack(side="right")
            self._schedule_worldmap_preview()
        else:
            self.btn_queue_map.pack(side="right")

    def _build_tab_npc(self):
        self.npc_tabs,self.npc_pages,npc_footer=self._editor_pages(self.tab_npc,[
            ('appearance','Personnage'),('placement','Placement'),('dialogue','Dialogue')])
        for page in self.npc_pages.values():
            page.columnconfigure(1,weight=0)
        frame=self.npc_pages['placement']
        placement_body=self._local_scroll(frame)
        appearance_body=self._local_scroll(self.npc_pages['appearance'])
        dialogue_body=self._local_scroll(self.npc_pages['dialogue'])

        left = ttk.LabelFrame(
            placement_body,
            text="Placement sur la map",
            style="Section.TLabelframe",
            padding=10,
        )
        left.pack(fill="both",expand=True)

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
            dialogue_body, text="Dialogue du personnage", style="Section.TLabelframe", padding=10
        )
        right.pack(fill="both",expand=True)
        right.columnconfigure(0, weight=1)

        npc_block = ttk.Frame(appearance_body)
        npc_block.pack(fill="x")
        npc_pick_row = ttk.Frame(npc_block)
        npc_pick_row.pack(fill="x", pady=(0, 8))

        self.lbl_npc_body = tk.Label(npc_pick_row, image=self._placeholder_photo, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
        self.lbl_npc_body.pack(side="left", padx=(0, 6))
        self.lbl_npc_portrait = tk.Label(npc_pick_row, image=self._placeholder_photo, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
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
        self.lbl_npc_outfit_img = tk.Label(outfit_row, image=self._placeholder_photo, width=64, height=64, bg="#2d2d30", relief="solid", bd=1)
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
        row_new.pack(fill="x",before=npc_pick_row,pady=(0,12))
        ttk.Label(row_new, text="Type de PNJ (ce choix change les options) :", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        ttk.Radiobutton(
            row_new, variable=self.var_npc_create_new, value=False,
            text="Utiliser un personnage existant",
        ).pack(anchor="w")
        ttk.Radiobutton(
            row_new, variable=self.var_npc_create_new, value=True,
            text="Composer une tête et une tenue",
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
            text="Personnaliser le dialogue",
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
        self._npc_dialog_widgets=list(right.grid_slaves(row=2))+[dlg_box]
        def dialogue_enabled(*_):
            for widget in self._npc_dialog_widgets:
                widget.grid() if self.var_npc_use_dlg.get() else widget.grid_remove()
        self.var_npc_use_dlg.trace_add('write',dialogue_enabled)
        dialogue_enabled()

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
        self._advanced_grid_widgets.extend(right.grid_slaves(row=4))

        self.var_npc_replace_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            placement_body,
            text="Remplacer les PNJ déjà présents sur cette map",
            variable=self.var_npc_replace_all,
        ).pack(anchor="w",pady=8)

        self.btn_queue_npc = ttk.Button(
            npc_footer,
            text="Ajouter le PNJ au projet",
            style="Accent.TButton",
            command=self._on_queue_add_npc,
        )
        self.btn_queue_npc.pack(side="right")

        self._refresh_all_map_canvases()

    # -----------------------------------------------------------------------
    # GESTION DE LA FILE D'ATTENTE (AJOUT, EDITION, SUPPRESSION, DEPENDANCES)
    # -----------------------------------------------------------------------
    def _set_editing_mode(self, idx: int | None):
        self.editing_queue_index = idx
        if idx is None:
            self.lbl_edit_banner.pack_forget()
            self.btn_queue_player.configure(text="Ajouter le joueur au projet")
            self.btn_queue_map.configure(text="Ajouter la map au projet")
            self.btn_queue_npc.configure(text="Ajouter le PNJ au projet")
        else:
            item = self.pending_queue[idx]
            self.lbl_edit_banner.configure(text=f"✏️ Mode Édition : modification de #{idx + 1} ({item['title']})")
            self.lbl_edit_banner.pack(fill="x", pady=(0, 4), before=self.tree_queue.master)
            self.btn_queue_player.configure(text=f"Enregistrer le joueur")
            self.btn_queue_map.configure(text=f"Enregistrer la map")
            self.btn_queue_npc.configure(text=f"Enregistrer le PNJ")

    def _asset_catalog(self):
        if self._body_preview_catalog is None:
            from character_assets import CharacterAssets
            self._body_preview_catalog = CharacterAssets(ROM_ORIG)
        return self._body_preview_catalog

    def _add_equipment_item(self, item: dict):
        """Ajoute un élément d'équipement ; remplace celui en cours d'édition ou celui qui vise la même cible."""
        def target(x):
            return (x.get("action"), x.get("prefix"), x.get("model"), x.get("index")) if x.get("action") != "shoe_new" else None
        editing = self.editing_queue_index
        if editing is not None and self.pending_queue[editing].get("kind") == "equipment":
            self.pending_queue[editing] = item
        else:
            same = next((i for i, x in enumerate(self.pending_queue)
                         if x.get("kind") == "equipment" and target(x) is not None and target(x) == target(item)), None)
            if same is None:
                self.pending_queue.append(item)
            else:
                self.pending_queue[same] = item
        self._set_editing_mode(None)
        self._refresh_queue_ui()

    def _slot_label(self, map_name: str, title: str | None = None) -> str:
        _, a, default = next(x for x in CUSTOM_MAP_SLOTS if x[0] == map_name)
        if title is None:
            q = self._get_queued_map_item(map_name)
            title = q["map_title"] if q else None
        return f"{map_name} (A={a}) — {title}" if title else default

    def _refresh_encounter_maps(self):
        if not hasattr(self,'cb_encounter_map'):
            return
        locations={name:'Lieu du jeu' for name in self.db.encounter_maps}
        if self.db.loaded:
            for detail in self.db.location_details.values():
                if detail.get('map') in self.db.encounter_maps:
                    locations[detail['map']]=detail.get('region') or 'Lieu du jeu'
        for item in self.pending_queue:
            if item.get('kind')=='map' and item.get('enable_encounters',True):
                locations[item['dest_map']]=item.get('map_title') or 'Map personnalisée'
        labels=[f"{title} — {name}" for name,title in sorted(locations.items(),key=lambda pair:pair[1].casefold())]
        current=self.var_encounter_map.get().rsplit(' — ',1)[-1]
        self.cb_encounter_map.configure(values=labels)
        if current and any(label.endswith(' — '+current) for label in labels):
            self.var_encounter_map.set(next(label for label in labels if label.endswith(' — '+current)))
        elif labels and not self.var_encounter_map.get():
            self.var_encounter_map.set(labels[0])

    def _refresh_slot_labels(self):
        """Les libelles des slots et des connexions affichent le nom donne a chaque map en file."""
        if not hasattr(self, "cb_slot"):
            return
        cur_raw = self.var_custom_map_slot.get()
        self.cb_slot.configure(values=[AUTO_SLOT] + [self._slot_label(m) for m, _, _ in CUSTOM_MAP_SLOTS])
        if cur_raw != AUTO_SLOT:
            self.var_custom_map_slot.set(self._slot_label(cur_raw.split()[0]))
        queued = [x["dest_map"] for x in self.pending_queue if x["kind"] == "map"]
        self._refresh_encounter_maps()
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
            "worldmap": ("group:worldmap", "🌍 Destinations sur les cartes des villes"),
            "npc_remove": ("group:npcrm", "🗑 Retraits de PNJ sans map du projet"),
            "equipment": ("group:equipment", "🥾 Chaussures et gants"),
        }
        for idx, item in enumerate(self.pending_queue):
            kind = item["kind"]
            if kind == "map":
                continue
            target = item.get("target_map") if kind in ("npc", "npc_remove", "worldmap") else item.get("custom_map")
            parent = map_nodes.get(target)
            if parent is None:
                group_iid, group_text = loose_groups[kind]
                if not self.tree_queue.exists(group_iid):
                    self.tree_queue.insert("project", "end", iid=group_iid, text=group_text, open=True)
                parent = group_iid
            icon = {"npc": "🚶", "npc_remove": "🗑", "worldmap": "🌍", "equipment": "🥾"}.get(kind, "⚽")
            label = {"npc": "PNJ", "npc_remove": "Retrait PNJ", "worldmap": "Destination", "equipment": "Équipement"}.get(kind, "Joueur")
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
        destinations = sum(x.get("kind") == "worldmap" for x in self.pending_queue)
        gear = sum(x.get("kind") == "equipment" for x in self.pending_queue)
        doors = sum(int(x.get("direct_link",True)) + len(x.get("extra_doors", [])) for x in maps)
        errors = self._validate_project() if self.pending_queue else []
        summary = (
            f"{len(maps)} map(s) • {doors} porte(s) • "
            f"{len(npcs)} PNJ • {len(players)} joueur(s) • {destinations} destination(s)"
            + (f" • {gear} équipement(s)" if gear else "")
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
        add_character.enc(full_name,32)
        add_character.enc(short_name,16)
        add_character.enc(desc,128)
        if len(full_name) >= 32:
            raise ValueError("Nom complet trop long (max 31 caractères).")
        if len(short_name) >= 16:
            raise ValueError("Nom court trop long (max 15 caractères).")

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

        challenge_count=int(self.var_recruit_wins.get())
        level_text=self.var_recruit_level.get().strip()
        challenge_level=None if level_text=='Comme le modèle' else int(level_text)
        if challenge_level is not None and not 1<=challenge_level<=99:
            raise ValueError('Niveau de l’équipe adverse : choisis de 1 à 99.')
        challenge_rules=[recruitment_challenges.rule_from_choice(var.get())
                         for var in self.var_recruit_rules[:challenge_count]]
        direction=float(self.var_recruit_direction.get())
        if not math.isfinite(direction) or not 0<=direction<360:
            raise ValueError('Orientation du joueur : choisis un angle de 0° à 359°.')
        texts = {}
        for num in recruitment_challenges.LABELS[challenge_count]:
            w=self.dlg_widgets[num]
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
            "start_mode": self.var_player_start_mode.get(),
            "encounter_map": self.var_encounter_map.get().rsplit(' — ',1)[-1] if self.var_player_start_mode.get()=='encounter' else None,
            "encounter_chance": int(self.var_encounter_chance.get().split()[0]),
            "title": f"{full_name} ({short_name})",
            "target_desc": target_desc,
            "full_name": full_name,
            "short_name": short_name,
            "desc": desc,
            "elem": elem,
            "elem_str": self.var_element.get(),
            "pos_str": pos_str,
            "pos_byte": pos_byte,
            "gender": player_profile.GENDERS[self.var_gender.get()],
            "age": player_profile.GRADES[self.var_grade.get()],
            "school": next((value for label,value in self.db.school_choices if label==self.var_school.get()),None),
            "app_idx": app_idx,
            "body_shape": player_profile.BODY_SHAPES[self.var_body_shape.get()],
            "custom_head_blend": self.var_custom_head_blend.get().strip(),
            "custom_portrait": self.var_custom_portrait.get().strip(),
            "custom_icon": self.var_custom_icon.get().strip(),
            "custom_portrait_png": self.custom_portrait_png if not self.var_custom_portrait.get().strip() else None,
            "custom_icon_png": self.custom_icon_png if not self.var_custom_icon.get().strip() else None,
            "custom_portrait_source": self.custom_portrait_source,
            "custom_icon_source": self.custom_icon_source,
            "custom_sprite": self.var_custom_sprite.get().strip(),
            "sprite_head_shape": self.sprite_head_shape,
            "sprite_palette_source": self.sprite_palette_source,
            "sprite_palette_colors": self.sprite_palette_colors,
            "native_challenge_team": bool(self.var_custom_head_blend.get().strip()) or self.db.location_details.get(scene_id,{}).get('script_team') not in add_character.CHALLENGE_TEAM_KEYS,
            "challenge_team_template": self.db.location_details.get(scene_id,{}).get('challenge_team_template'),
            "search_model_id": self.db.location_details.get(scene_id,{}).get('search_model_id'),
            "challenge_count": challenge_count,
            "challenge_level": challenge_level,
            "challenge_rules": challenge_rules,
            "recruit_direction": direction,
            "loc_str": loc_str,
            "scene_id": scene_id,
            "pe": pe,
            "pt": pt,
            "stats": stats,
            "stat_generator": dict(role=self.var_gen_role.get(),level=self.var_gen_level.get(),assets=[name for name,var in self.gen_assets.items() if var.get()]),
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
        direct_link=self.var_direct_link.get()
        if direct_link and not re.fullmatch(r"mr\d\d[a-z]\d\d", entry_map):
            messagebox.showerror("Map reliée", f"Nom de map invalide : '{entry_map}'\n(format attendu : mr10b05)")
            return
        if direct_link and entry_map == dest_map:
            messagebox.showerror("Map reliée", "Une map ne peut pas être reliée à elle-même.")
            return
        if direct_link:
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
            if direct_link and (abs(spawn_x - door_x) <= door_lx / 2 and abs(spawn_z - door_z) <= door_lz / 2
                    and abs(spawn_y - door_y) <= door_ly):
                if not messagebox.askyesno(
                    "Spawn dans la porte",
                    "Le point de spawn est à l'intérieur de la zone de la porte de sortie :\n"
                    "Mark ressortirait immédiatement.\n\nAjouter quand même ?",
                ):
                    return
        else:
            entry_door=8
            ret_xyz=(15.0,0.0,-29.5)
            spawn_x,spawn_y,spawn_z=-0.03,0.0,19.15
            door_x,door_y,door_z=0.0,0.0,22.5
            door_lx,door_ly,door_lz=24.0,4.0,3.0
        enable_enc = bool(self.var_enable_encounters.get())

        item = {
            "kind": "map",
            "title": f"{dest_map} ({map_title})",
            "target_desc": f"{int(direct_link)+len(self.extra_doors)} porte(s)"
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
            "direct_link": direct_link,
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
                    f"➕ Map '{dest_map}' ({map_title}) ajoutée : "
                    + (f"liaison avec {entry_map}." if direct_link else "sans liaison principale ; ajoute un accès par carte ou une autre porte.")
                )

        # Selectionner automatiquement cette map dans les onglets PNJ et Joueur !
        self.var_npc_target_map.set(dest_map)
        self.var_recruit_map_name.set(dest_map)
        self.var_custom_map_slot.set(AUTO_SLOT)
        self._refresh_queue_ui()

    def _build_worldmap_controls(self, parent):
        ttk.Label(parent,text="Facultatif : crée un lieu sur une carte de ville.\nUne map reliée à une autre map peut s’en passer.",wraplength=440,foreground="#64748b").pack(anchor="w",pady=(0,8))
        self.worldmap_detail_tabs=ttk.Notebook(parent)
        self.worldmap_detail_tabs.pack(fill="both",expand=True)
        place_page=ttk.Frame(self.worldmap_detail_tabs,padding=6)
        exits_page=ttk.Frame(self.worldmap_detail_tabs,padding=6)
        self.worldmap_detail_tabs.add(place_page,text="Lieu")
        self.worldmap_detail_tabs.add(exits_page,text="Entrée & sorties")
        frame = ttk.LabelFrame(place_page, text="Lieu sur la carte de ville", style="Section.TLabelframe", padding=8)
        frame.pack(fill="x", pady=(0, 6))
        frame.columnconfigure(1, weight=1)
        self.worldmap_vars = {}
        fields = [("city", "Ville", "Tokyo"), ("label", "Nom affiché", "College"),
                  ("target_map", "Map à rejoindre", "mr99i05")]
        for row,(key,label,value) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row,column=0,sticky="w",pady=2)
            var=tk.StringVar(value=value)
            self.worldmap_vars[key]=var
            if key=="city":
                ttk.Combobox(frame,textvariable=var,values=list(worldmap_destination.CITIES.values()),state="readonly",width=18).grid(row=row,column=1,sticky="w",padx=6)
            elif key=="label":
                for caption in frame.grid_slaves(row=row):
                    caption.grid_remove()
                label_holder=ttk.Frame(frame)
                label_holder.grid(row=row,column=0,columnspan=2,sticky="w",padx=6,pady=6)
                ttk.Label(label_holder,text="Nom affiché").pack(anchor="w")
                self.worldmap_label_text=tk.Text(label_holder,width=30,height=3,wrap="none",font=("Segoe UI",10),undo=True)
                self.worldmap_label_text.pack(anchor="w")
                self.worldmap_label_text.insert("1.0",value)
                ttk.Label(label_holder,text="Entrée : nouvelle ligne · 3 lignes maximum").pack(anchor="w")
                styles=ttk.Frame(label_holder)
                styles.pack(anchor="w",pady=3)
                for style_key,caption,default,low,high in [('label_scale','Taille %',100,50,200),('letter_spacing','Lettres px',1,-1,3),('line_gap','Lignes px',2,0,8)]:
                    ttk.Label(styles,text=caption).pack(side="left",padx=(0,3))
                    style_var=tk.IntVar(value=default)
                    self.worldmap_vars[style_key]=style_var
                    ttk.Spinbox(styles,textvariable=style_var,from_=low,to=high,width=4).pack(side="left",padx=(0,8))
                self.worldmap_vars['compact']=tk.BooleanVar(value=False)
                ttk.Checkbutton(label_holder,text="Cadre ajusté au texte",variable=self.worldmap_vars['compact']).pack(anchor="w")
                self._worldmap_label_sync=False
                def text_changed(event=None):
                    if self.worldmap_label_text.edit_modified():
                        if not self._worldmap_label_sync:
                            var_label=self.worldmap_vars['label']
                            var_label.set(self.worldmap_label_text.get("1.0","end-1c"))
                        self.worldmap_label_text.edit_modified(False)
                def value_changed(*_):
                    value=self.worldmap_vars['label'].get()
                    if self.worldmap_label_text.get("1.0","end-1c")!=value:
                        self._worldmap_label_sync=True
                        self.worldmap_label_text.delete("1.0","end")
                        self.worldmap_label_text.insert("1.0",value)
                        self.worldmap_label_text.edit_modified(False)
                        self._worldmap_label_sync=False
                self.worldmap_label_text.bind("<<Modified>>",text_changed)
                var.trace_add('write',value_changed)
            else:
                ttk.Entry(frame,textvariable=var,width=22).grid(row=row,column=1,sticky="w",padx=6)
        specifications = [("point","Position du libellé (pixels X / Y)",[160,136]),
                          ("arrival","Arrivée dans la map (X / Y / Z)",[-9.5,4.8,-26]),
                          ("exit_position","Sortie vers la carte (X / Y / Z)",[-9.5,4.8,-29]),
                          ("exit_size","Taille de la sortie (X / Y / Z)",[3,3,4])]
        arrival_frame=ttk.LabelFrame(exits_page,text="Apparition depuis la carte",style="Section.TLabelframe",padding=6)
        arrival_frame.pack(fill="x",pady=(0,8))
        exit_frame=ttk.Frame(exits_page)
        for row,(key,label,values) in enumerate(specifications,3):
            owner=exit_frame if key.startswith('exit_') else arrival_frame if key=='arrival' else frame
            field=ttk.Frame(owner)
            field.grid(row=row,column=0,columnspan=2,sticky="ew",pady=3)
            ttk.Label(field,text=label).pack(anchor="w")
            bar=ttk.Frame(field)
            bar.pack(anchor="w")
            self.worldmap_vars[key]=[]
            for value in values:
                var=tk.DoubleVar(value=value)
                self.worldmap_vars[key].append(var)
                ttk.Entry(bar,textvariable=var,width=7).pack(side="left",padx=(0,3))
        self._build_worldmap_exit_list(exits_page)
        ttk.Button(arrival_frame,text="Placer l’arrivée sur la minimap →",command=lambda:self.worldmap_views.select(self.worldmap_arrival_preview)).grid(row=6,column=0,columnspan=2,sticky='ew',pady=6)
        self.worldmap_vars['direction']=tk.DoubleVar(value=0)
        ttk.Label(arrival_frame,text="Orientation à l’arrivée (degrés)").grid(row=7,column=0,sticky="w")
        ttk.Entry(arrival_frame,textvariable=self.worldmap_vars['direction'],width=7).grid(row=7,column=1,sticky="w",padx=6)
        for row in (0,2):
            widgets=list(frame.grid_slaves(row=row))
            field=ttk.Frame(frame)
            field.grid(row=row,column=0,columnspan=2,sticky='ew',padx=6,pady=3)
            for widget in widgets:
                widget.grid_forget()
                widget.grid(in_=field,row=0 if isinstance(widget,ttk.Label) else 1,column=0,sticky='w')
        ttk.Label(frame,text="Un lieu ajouté par ville. Les sorties se règlent dans le sous-menu voisin.",wraplength=310,foreground="#64748b").grid(row=8,column=0,columnspan=2,sticky="w",pady=6)
        self.btn_queue_worldmap=ttk.Button(self.map_footer,text="Enregistrer le lieu sur la carte",style="Accent.TButton",command=self._on_queue_add_worldmap)
        self.btn_queue_worldmap.pack(side="right")
        self._worldmap_preview_cache = {}
        self._worldmap_preview_job = None
        self.worldmap_views=ttk.Notebook(self.worldmap_preview_host)
        self.worldmap_views.pack(fill='both',expand=True)
        city_preview=ttk.Frame(self.worldmap_views)
        self.worldmap_views.add(city_preview,text='Carte de ville')
        preview_parent=city_preview
        self.worldmap_canvas = ZoomCanvas(preview_parent, self._redraw_worldmap_preview,
                                          view_w=384, view_h=288, image_size=(256,192))
        self.worldmap_canvas.pack(anchor="nw",pady=(8,0))
        self.worldmap_canvas.bind("<Button-1>", self._place_worldmap_point)
        self.worldmap_canvas.toolbar(preview_parent).pack(anchor="w",pady=4)
        self.worldmap_preview_status = ttk.Label(preview_parent,text="Clique sur la carte pour placer le libellé.",wraplength=350)
        self.worldmap_preview_status.pack(anchor="w")
        for key in ('city','label','point','label_scale','letter_spacing','line_gap','compact'):
            variables=self.worldmap_vars[key]
            for variable in variables if isinstance(variables,list) else [variables]:
                variable.trace_add('write',self._schedule_worldmap_preview)
        self.worldmap_arrival_preview=MapPreview(self.worldmap_views,self,self._worldmap_arrival_state,self._place_worldmap_arrival,title='Arrivée dans la zone',size=320,get_direction=lambda:self.worldmap_vars['direction'].get())
        self.worldmap_exit_preview=MapPreview(self.worldmap_views,self,self._worldmap_exit_state,self._place_worldmap_exit,title='Sortie vers la carte',size=320)
        self.worldmap_views.add(self.worldmap_arrival_preview,text='Arrivée')
        self.worldmap_views.add(self.worldmap_exit_preview,text='Sortie vers la carte')
        watched=[self.worldmap_vars['target_map'],self.var_base_rom]
        self.worldmap_arrival_preview.watch(*watched,*self.worldmap_vars['arrival'],self.worldmap_vars['direction'])
        self.worldmap_exit_preview.watch(*watched,*self.worldmap_vars['exit_position'],*self.worldmap_vars['exit_size'])
        self.worldmap_exit_tree.bind('<<TreeviewSelect>>',lambda event:self.worldmap_exit_preview.schedule())
        self.worldmap_detail_tabs.bind('<<NotebookTabChanged>>',lambda event:self.worldmap_views.select(self.worldmap_arrival_preview if self.worldmap_detail_tabs.index('current')==1 else city_preview))
        self.var_base_rom.trace_add('write',self._schedule_worldmap_preview)
        self._schedule_worldmap_preview()

    def _worldmap_arrival_state(self):
        return self.worldmap_vars['target_map'].get().strip(),tuple(v.get() for v in self.worldmap_vars['arrival']),None,True

    def _place_worldmap_arrival(self,x,z):
        self.worldmap_vars['arrival'][0].set(x)
        self.worldmap_vars['arrival'][2].set(z)

    def _worldmap_exit_state(self):
        selection=self.worldmap_exit_tree.selection()
        if selection:
            item=self.worldmap_extra_exits[int(selection[0])]
            return item['target_map'],item['exit_position'],item['exit_size'],True
        return self.worldmap_vars['target_map'].get().strip(),None,None,False

    def _place_worldmap_exit(self,x,z):
        selection=self.worldmap_exit_tree.selection()
        if selection:
            index=int(selection[0])
            self.worldmap_extra_exits[index]['exit_position'][0]=x
            self.worldmap_extra_exits[index]['exit_position'][2]=z
            self._refresh_worldmap_exit_list()
            self.worldmap_exit_tree.selection_set(str(index))
        else:
            return

    def _open_scale_calculator(self):
        dialog=tk.Toplevel(self)
        dialog.title('Calculer la calibration depuis Blender')
        dialog.transient(self)
        dialog.grab_set()
        body=ttk.Frame(dialog,padding=16)
        body.pack(fill='both',expand=True)
        tabs=ttk.Notebook(body)
        tabs.pack(fill='both',expand=True)
        dimensions=ttk.Frame(tabs,padding=10)
        corners=ttk.Frame(tabs,padding=10)
        tabs.add(dimensions,text='Largeur & profondeur')
        tabs.add(corners,text='Coins exacts')
        ttk.Label(dimensions,text="Recopie les dimensions X et Y de la partie montrée sur la minimap.\nL’origine reste inchangée. Pour la recalculer aussi, utilise Coins exacts.",wraplength=430).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,10))
        sizes=[]
        for row,(caption,default) in enumerate([('Largeur Blender (X)',64),('Profondeur Blender (Y)',64),('Largeur utile de l’image (px)',256),('Hauteur utile de l’image (px)',256)],1):
            ttk.Label(dimensions,text=caption).grid(row=row,column=0,sticky='w',pady=4)
            variable=tk.DoubleVar(value=default)
            sizes.append(variable)
            ttk.Entry(dimensions,textvariable=variable,width=12).grid(row=row,column=1,padx=8)
        ttk.Label(corners,text="Limites de la partie visible. Blender Y devient -Z dans le Studio.\nLes bords en pixels permettent de tenir compte d’un recadrage.",wraplength=430).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,10))
        bounds=[]
        for row,(caption,default) in enumerate([('Blender : X minimum',-32),('Blender : X maximum',32),('Blender : Y minimum',-32),('Blender : Y maximum',32),('Image : bord gauche (px)',0),('Image : bord haut (px)',0),('Image : bord droit (px)',256),('Image : bord bas (px)',256)],1):
            ttk.Label(corners,text=caption).grid(row=row,column=0,sticky='w',pady=3)
            variable=tk.DoubleVar(value=default)
            bounds.append(variable)
            ttk.Entry(corners,textvariable=variable,width=12).grid(row=row,column=1,sticky='w',padx=8)
        result=ttk.Label(body,text='',wraplength=430)
        result.pack(anchor='w',pady=8)
        def apply():
            try:
                if tabs.index('current')==0:
                    width,depth,px,py=[v.get() for v in sizes]
                    _,_,sx,sz=calculate_calibration(0,width,0,depth,0,0,px,py)
                    self.var_scale_x.set(round(sx,8))
                    self.var_scale_z.set(round(sz,8))
                else:
                    calibration=calculate_calibration(*(v.get() for v in bounds))
                    for variable,value in zip((self.var_orig_x,self.var_orig_y,self.var_scale_x,self.var_scale_z),calibration):
                        variable.set(round(value) if variable in (self.var_orig_x,self.var_orig_y) else round(value,8))
                self._refresh_all_map_canvases()
                dialog.destroy()
            except (ValueError,tk.TclError) as exc:result.configure(text=str(exc))
        ttk.Button(body,text='Calculer et appliquer',style='Accent.TButton',command=apply).pack(fill='x')

    def _build_worldmap_exit_list(self,parent):
        self.worldmap_extra_exits=[dict(target_map=self.worldmap_vars['target_map'].get(),exit_position=[v.get() for v in self.worldmap_vars['exit_position']],exit_size=[v.get() for v in self.worldmap_vars['exit_size']])]
        card=ttk.LabelFrame(parent,text="Sorties vers la carte",style="Section.TLabelframe",padding=6)
        card.pack(fill="both",expand=True)
        ttk.Label(card,text="Ajoute des sorties sur cette map ou sur des maps liées.\nElles reviennent toutes au même point de la carte de ville.\nUne seule apparition est définie ci-dessus, quelle que soit la sortie utilisée.",wraplength=340,foreground="#64748b").pack(anchor="w",pady=(0,8))
        self.worldmap_exit_tree=ttk.Treeview(card,columns=('map','position'),show='headings',height=4,selectmode='browse')
        self.worldmap_exit_tree.heading('map',text='Map')
        self.worldmap_exit_tree.heading('position',text='Position X / Y / Z')
        self.worldmap_exit_tree.column('map',width=85,stretch=False)
        self.worldmap_exit_tree.column('position',width=190)
        self.worldmap_exit_tree.pack(fill="x")
        bar=ttk.Frame(card)
        bar.pack(fill="x",pady=6)
        ttk.Button(bar,text="Ajouter",command=self._worldmap_exit_dialog).pack(side="left")
        ttk.Button(bar,text="Modifier",command=lambda:self._worldmap_exit_dialog(True)).pack(side="left",padx=4)
        ttk.Button(bar,text="Retirer",command=self._remove_worldmap_exit).pack(side="left")
        self.worldmap_exit_tree.bind('<Double-1>',lambda event:self._worldmap_exit_dialog(True))
        self._refresh_worldmap_exit_list()

    def _refresh_worldmap_exit_list(self):
        self.worldmap_exit_tree.delete(*self.worldmap_exit_tree.get_children())
        for index,item in enumerate(self.worldmap_extra_exits):
            position=' / '.join(f'{float(v):g}' for v in item['exit_position'])
            self.worldmap_exit_tree.insert('','end',iid=str(index),values=(item['target_map'],position))
        if self.worldmap_extra_exits:
            self.worldmap_exit_tree.selection_set('0')

    def _remove_worldmap_exit(self):
        selected=self.worldmap_exit_tree.selection()
        if selected:
            del self.worldmap_extra_exits[int(selected[0])]
            self._refresh_worldmap_exit_list()

    def _worldmap_exit_dialog(self,editing=False):
        selected=self.worldmap_exit_tree.selection()
        if editing and not selected:
            return
        index=int(selected[0]) if editing else None
        item=self.worldmap_extra_exits[index] if editing else dict(target_map=self.worldmap_vars['target_map'].get(),exit_position=[0,0,0],exit_size=[3,3,4])
        dialog=tk.Toplevel(self)
        dialog.title('Sortie vers la carte de ville')
        dialog.transient(self)
        dialog.grab_set()
        body=ttk.Frame(dialog,padding=16)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text="Map depuis laquelle on sort").grid(row=0,column=0,sticky='w',pady=6)
        name=tk.StringVar(value=item['target_map'])
        ttk.Combobox(body,textvariable=name,values=[m for m,_,_ in CUSTOM_MAP_SLOTS],width=16).grid(row=0,column=1,sticky='w')
        variables={}
        for row,(key,title) in enumerate([('exit_position','Position X / Y / Z'),('exit_size','Taille X / Y / Z')],1):
            ttk.Label(body,text=title).grid(row=row,column=0,sticky='w',pady=6)
            values=ttk.Frame(body)
            values.grid(row=row,column=1,sticky='w')
            variables[key]=[]
            for value in item[key]:
                var=tk.DoubleVar(value=value)
                variables[key].append(var)
                ttk.Entry(values,textvariable=var,width=7).pack(side='left',padx=2)
        def preview_state():
            return name.get().strip(),tuple(v.get() for v in variables['exit_position']),tuple(v.get() for v in variables['exit_size']),True
        def preview_place(x,z):
            variables['exit_position'][0].set(x)
            variables['exit_position'][2].set(z)
        preview=MapPreview(body,self,preview_state,preview_place,title='Placer cette sortie',size=256)
        preview.grid(row=0,column=2,rowspan=4,sticky='n',padx=(12,0))
        preview.watch(name,*variables['exit_position'],*variables['exit_size'])
        def save():
            try:
                result=dict(target_map=name.get().strip(),**{key:[v.get() for v in values] for key,values in variables.items()})
                proposed=json.loads(json.dumps(self.worldmap_extra_exits))
                if index is None: proposed.append(result)
                else: proposed[index]=result
                config={key:([v.get() for v in var] if isinstance(var,list) else var.get()) for key,var in self.worldmap_vars.items()}
                config['city']=next(key for key,value in worldmap_destination.CITIES.items() if value==config['city'])
                config['exits']=proposed
                worldmap_destination.validate(config)
                self.worldmap_extra_exits=proposed
                self._refresh_worldmap_exit_list()
                self.worldmap_exit_tree.selection_set(str(index if index is not None else len(proposed)-1))
                dialog.destroy()
            except (ValueError,tk.TclError) as exc:
                messagebox.showerror('Sortie vers la carte',str(exc),parent=dialog)
        ttk.Button(body,text="Enregistrer la sortie",style="Accent.TButton",command=save).grid(row=3,column=0,columnspan=2,sticky='ew',pady=(12,0))

    def _schedule_worldmap_preview(self, *_):
        if self._worldmap_preview_job is not None:
            self.after_cancel(self._worldmap_preview_job)
        self._worldmap_preview_job=self.after(180,self._redraw_worldmap_preview)

    def _redraw_worldmap_preview(self):
        self._worldmap_preview_job=None
        try:
            city=next(k for k,v in worldmap_destination.CITIES.items() if v==self.worldmap_vars['city'].get())
            source=self.var_base_rom.get().strip()
            path=(ROOT/source) if source else ROM_ORIG
            stamp=path.stat()
            key=(str(path.resolve()),stamp.st_mtime_ns,stamp.st_size,city)
            if key not in self._worldmap_preview_cache:
                rom=ndspy.rom.NintendoDSRom.fromFile(str(path))
                assets=worldmap_destination.preview_assets(rom,city)
                # Une seule version de ROM en cache, sans conserver la ROM en mémoire.
                self._worldmap_preview_cache={k:v for k,v in self._worldmap_preview_cache.items() if k[:3]==key[:3]}
                self._worldmap_preview_cache[key]=assets
            background,font=self._worldmap_preview_cache[key]
            image=background.copy()
            from worldmap_label import label_canvas
            style={key:self.worldmap_vars[key].get() for key in ('label_scale','letter_spacing','line_gap','compact')}
            label=label_canvas(font,self.worldmap_vars['label'].get(),**worldmap_destination.label_style(style))
            self._worldmap_label_size=label.size
            x,y=[v.get() for v in self.worldmap_vars['point']]
            if not (0<=x<=256-label.width and 0<=y<=192-label.height and x%8==0 and y%8==0):
                raise ValueError("Le libellé dépasse la carte, ou la position n'est pas sur la grille de 8 pixels. Clique sur la carte pour le replacer.")
            image.alpha_composite(label,(int(x),int(y)))
            self.worldmap_canvas.clear(image)
            self.worldmap_canvas.create_rectangle(x,y,x+label.width,y+label.height,outline="#315efb",width=2,dash=(4,3))
            self.worldmap_preview_status.configure(text=f"{worldmap_destination.CITIES[city]} · X={int(x)}, Y={int(y)} · Clique pour placer le libellé. Le cadre bleu est un repère du Studio.")
        except Exception as exc:
            self.worldmap_canvas.clear(None)
            self.worldmap_preview_status.configure(text=f"Aperçu indisponible : {exc}")

    def _place_worldmap_point(self,event):
        x,y=self.worldmap_canvas.img_xy(event)
        width,height=getattr(self,'_worldmap_label_size',(64,24))
        self.worldmap_vars['point'][0].set(min(256-width,max(0,round((x-width/2)/8)*8)))
        self.worldmap_vars['point'][1].set(min(192-height,max(0,round((y-height/2)/8)*8)))

    def _on_queue_add_worldmap(self):
        try:
            item={key:([v.get() for v in var] if isinstance(var,list) else var.get())
                  for key,var in self.worldmap_vars.items()}
            item['city']=next(k for k,v in worldmap_destination.CITIES.items() if v==item['city'])
            item['label']=item['label'].strip()
            item['target_map']=item['target_map'].strip()
            item['exits']=json.loads(json.dumps(self.worldmap_extra_exits))
            worldmap_destination.validate(item)
            item.update(kind="worldmap",title=item['label'].replace("\n", " / "),target_desc=f"{worldmap_destination.CITIES[item['city']]} → {item['target_map']}")
            existing=next((i for i,x in enumerate(self.pending_queue) if x.get('kind')=='worldmap' and x.get('city',1)==item['city']),None)
            editing=self.editing_queue_index
            if editing is not None and self.pending_queue[editing]['kind']=='worldmap':
                if existing is not None and existing!=editing:
                    raise ValueError("Une destination existe déjà pour cette ville dans le projet.")
                self.pending_queue[editing]=item
            elif existing is not None:
                self.pending_queue[existing]=item
            else:
                self.pending_queue.append(item)
            self._set_editing_mode(None)
            self._refresh_queue_ui()
            self.log(f"🌍 Destination enregistrée : {item['target_desc']}")
        except (ValueError, StopIteration, tk.TclError) as exc:
            messagebox.showerror("Destination de la carte",str(exc))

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

        if item["kind"] == "equipment":
            self.notebook.select(self.tab_equipment_outer)
            self.equipment_editor.load_item(item)
        elif item["kind"] == "worldmap":
            self.notebook.select(self.tab_map_outer)
            self.map_tabs.select(self.map_pages['worldmap'])
            self.worldmap_extra_exits=json.loads(json.dumps(worldmap_destination.configured_exits(item)))
            self._refresh_worldmap_exit_list()
            for key,var in self.worldmap_vars.items():
                value=item.get(key,worldmap_destination.DEFAULT.get(key))
                if key=="city": value=worldmap_destination.CITIES[value]
                if isinstance(var,list):
                    for v,n in zip(var,value): v.set(n)
                else: var.set(value)
        elif item["kind"] == "player":
            self.notebook.select(self.tab_player_outer)
            self.player_tabs.select(self.player_pages['profile'])
            self.var_gender.set(next((label for label,value in player_profile.GENDERS.items() if value==item.get('gender')),'Comme le modèle'))
            self.var_grade.set(next((label for label,value in player_profile.GRADES.items() if value==item.get('age')),'Comme le modèle'))
            self.var_school.set(next((label for label,value in self.db.school_choices if value==item.get('school')),('Aucune école' if item.get('school') is not None else 'Comme le modèle de recrutement')))
            self.var_full_name.set(item["full_name"])
            self.var_custom_head_blend.set(item.get('custom_head_blend',''))
            self.var_custom_portrait.set(item.get('custom_portrait',''))
            self.var_custom_icon.set(item.get('custom_icon',''))
            self.custom_portrait_png=item.get('custom_portrait_png')
            self.custom_icon_png=item.get('custom_icon_png')
            self.custom_portrait_source=item.get('custom_portrait_source','')
            self.custom_icon_source=item.get('custom_icon_source','')
            self._refresh_prepared_note()
            self._refresh_custom_2d_previews()
            self.var_custom_sprite.set(item.get('custom_sprite',''))
            self.sprite_head_shape=item.get('sprite_head_shape')
            self.sprite_palette_source=item.get('sprite_palette_source')
            self.sprite_palette_colors=item.get('sprite_palette_colors')
            self._refresh_sprite_head_choice()
            self.var_short_name.set(item["short_name"])
            self.txt_desc.delete("1.0", "end")
            self.txt_desc.insert("1.0", item["desc"])
            self.var_element.set(item["elem_str"])
            self.var_position.set(item["pos_str"])
            generator=item.get('stat_generator',{})
            self.var_gen_role.set(generator.get('role',next((name for name in ['GK - Gardien','DF - Défenseur','MF - Milieu','FW - Attaquant'] if name[:2]==item['pos_str'][:2]),'MF - Milieu')))
            self.var_gen_level.set(generator.get('level','Bon'))
            for name,var in self.gen_assets.items():var.set(name in generator.get('assets',[]))
            self.gen_status.set('Choix restaurés. Les statistiques enregistrées sont conservées.')
            ch = next((c for c in self.db.characters if c.index == item["app_idx"]), self.selected_app_char)
            self._set_appearance_char(ch)
            saved_shape=item.get('body_shape')
            if saved_shape is not None:saved_shape=tuple(saved_shape)
            self.var_body_shape.set(next((label for label,value in player_profile.BODY_SHAPES.items()
                                          if value==saved_shape),'Comme le modèle'))
            self._refresh_player_body_preview()
            self.var_location.set(item["loc_str"])
            self.var_player_start_mode.set(item.get('start_mode','hillman'))
            encounter_map=item.get('encounter_map')
            self.var_encounter_map.set(next((label for label in self.cb_encounter_map['values']
                                             if label.endswith(' — '+str(encounter_map))),str(encounter_map or '')))
            self.var_encounter_chance.set(f"{item.get('encounter_chance',10)} %")
            self.var_recruit_wins.set(str(item.get('challenge_count',1)))
            self.var_recruit_level.set(str(item['challenge_level']) if item.get('challenge_level') is not None else 'Comme le modèle')
            saved_rules=recruitment_challenges.rules_for_item(item)
            for idx,var in enumerate(self.var_recruit_rules):
                var.set(recruitment_challenges.choice_from_rule(saved_rules[idx])
                        if idx<len(saved_rules) else 'Comme le modèle')
            self.var_recruit_direction.set(item.get('recruit_direction',180.0))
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
            self.map_tabs.select(self.map_pages['visual'])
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
            self.var_direct_link.set(item.get("direct_link",True))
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
            rows=self.unified_door_tree.get_children()
            if rows:
                self.unified_door_tree.selection_set(rows[0])
                self._select_unified_door()

        elif item["kind"] == "npc":
            self.notebook.select(self.tab_npc_outer)
            self.npc_tabs.select(self.npc_pages['appearance'])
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
                    (x["kind"] in ("npc", "worldmap") and x["target_map"] == mname)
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
                "roster_112": self.var_roster_112.get(),
            },
            "items": self.pending_queue,
        }
        Path(p).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log(f"💾 Projet complet sauvegardé dans : {p}")

    def _on_player_package_export(self):
        idx = self._selected_queue_index()
        if idx is None or self.pending_queue[idx].get("kind") != "player":
            messagebox.showinfo("Exporter un joueur", "Sélectionne un joueur dans le projet.")
            return
        item = self.pending_queue[idx]
        name = re.sub(r"[^a-zA-Z0-9_-]+", "_", item.get("full_name", "joueur")).strip("_") or "joueur"
        path = filedialog.asksaveasfilename(
            initialdir=str(ROOT / "rom/projets"), initialfile=f"{name}.ie2perso",
            defaultextension=".ie2perso", filetypes=[("Personnage IE2", "*.ie2perso")],
        )
        if not path:
            return
        try:
            player_package.export_player(item, Path(path), ROOT)
            self.log(f"📦 Joueur exporté avec ses fichiers : {path}")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Export du joueur", str(exc))

    def _on_player_package_import(self):
        path = filedialog.askopenfilename(
            initialdir=str(ROOT / "rom/projets"), filetypes=[("Personnage IE2", "*.ie2perso")],
        )
        if not path:
            return
        try:
            item = player_package.import_player(Path(path), ROOT)
            self.pending_queue.append(item)
            errors = self._validate_project()
            if errors:
                self.pending_queue.pop()
                raise ValueError("Le personnage ne peut pas être ajouté à ce projet :\n" + "\n".join(errors[:8]))
            self._set_editing_mode(None)
            self._refresh_queue_ui()
            self.log(f"📥 Joueur importé : {item.get('title', item.get('full_name', 'Joueur'))}")
        except (OSError, ValueError, zipfile.BadZipFile, KeyError) as exc:
            messagebox.showerror("Import du joueur", str(exc))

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
                self.var_roster_112.set(bool(settings.get('roster_112',False)))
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
                    if it.get("kind") == "worldmap" and any(x.get("kind")=="worldmap" and x.get("city",1)==it.get("city",1) for x in self.pending_queue):
                        skipped.append(it.get("title", "Destination"))
                        continue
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
        valid_kinds = {"map", "player", "npc", "npc_remove", "worldmap", "equipment"}
        for index, item in enumerate(self.pending_queue, 1):
            if not isinstance(item, dict) or item.get("kind") not in valid_kinds:
                errors.append(f"Élément {index} : type absent ou inconnu.")
                continue
            if not item.get("title"):
                errors.append(f"Élément {index} : titre absent.")
            if item["kind"] == "equipment":
                errors.extend(f"Équipement {index} : {message}." for message in equipment_tab.validate(item))
                continue
            if item["kind"] == "map":
                name = item.get("dest_map", "")
                entry=item.get('entry_map','mr10b05')
                if item.get('direct_link',True) and (entry==name or not re.fullmatch(r'mr\d\d[a-z]\d\d',entry)):
                    errors.append(f"Map {name} : la liaison directe doit mener à une autre map valide.")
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
                    if xd.get('dest')==name:
                        errors.append(f"Map {name} : la porte supplémentaire {k} doit mener à une autre map.")
                    if not re.fullmatch(r"mr\d\d[a-z]\d\d", str(xd.get("dest", ""))):
                        errors.append(f"Map {name} : porte supplémentaire {k} : destination invalide.")
                    if (item.get("direct_link",True) and xd.get("dest") == item.get("entry_map") and xd.get("back_door") is not None
                            and xd.get("back_door") == item.get("entry_door")):
                        errors.append(f"Map {name} : porte supplémentaire {k} redirige la même porte que la connexion principale.")
                if len(item.get("extra_doors", [])) > 6:
                    errors.append(f"Map {name} : 6 portes supplémentaires maximum.")
                mini = Path(item.get("minimap_png", ""))
                if not mini.is_absolute():
                    mini = ROOT / mini
                if not mini.is_file():
                    errors.append(f"Map {name} : minimap introuvable — {mini}")
            elif item["kind"] == "worldmap":
                try:
                    worldmap_destination.validate(item)
                except (ValueError, TypeError, KeyError) as exc:
                    errors.append(f"Destination {index} : {exc}")
            elif item["kind"] == "npc":
                target_map = item.get("target_map")
                if not target_map:
                    errors.append(f"PNJ {item.get('title', index)} : map cible absente.")
                else:
                    npc_counts[target_map] = npc_counts.get(target_map, 0) + 1
            elif item["kind"] == "player":
                mode=item.get('start_mode','hillman')
                if mode not in player_start_state.MODES:
                    errors.append(f"Joueur {item.get('title', index)} : disponibilité de départ invalide.")
                if mode=='encounter':
                    encounter_map=item.get('encounter_map')
                    allowed_maps=set(self.db.encounter_maps)
                    allowed_maps.update(x.get('dest_map') for x in self.pending_queue
                                        if x.get('kind')=='map' and x.get('enable_encounters',True))
                    if encounter_map not in allowed_maps:
                        errors.append(f"Joueur {item.get('title', index)} : choisis une map de défi présente dans le jeu ou le projet.")
                    if item.get('encounter_chance') not in (5,10,20,30,50):
                        errors.append(f"Joueur {item.get('title', index)} : chance de rencontre invalide.")
                location=self.db.location_details.get(item.get('scene_id'),{})
                try:
                    challenge_count=int(item.get('challenge_count',1))
                    recruitment_challenges.scene_for(challenge_count,item.get('scene_id'))
                except (TypeError,ValueError):
                    errors.append(f"Joueur {item.get('title', index)} : choisis 1, 2 ou 3 défis à gagner.")
                    challenge_count=1
                try:
                    level=item.get('challenge_level')
                    if level is not None and not 1<=int(level)<=99:
                        raise ValueError()
                except (TypeError,ValueError):
                    errors.append(f"Joueur {item.get('title', index)} : niveau adverse de 1 à 99 requis.")
                try:
                    recruitment_challenges.rules_for_item(item)
                except (TypeError,ValueError):
                    errors.append(f"Joueur {item.get('title', index)} : objectifs de défi invalides.")
                try:
                    direction=float(item.get('recruit_direction',180.0))
                    if not math.isfinite(direction) or not 0<=direction<360:raise ValueError()
                except (TypeError,ValueError):
                    errors.append(f"Joueur {item.get('title', index)} : orientation de 0° à 359° requise.")
                if challenge_count>1 and not item.get('use_custom_map') and (not location.get('map') or not location.get('position')):
                    errors.append(f"Joueur {item.get('title', index)} : placement introuvable pour les défis multiples.")
                if not location.get('script_team') or not (item.get('challenge_team_template') or location.get('challenge_team_template')) or not (item.get('search_model_id') or location.get('search_model_id')):
                    errors.append(f"Joueur {item.get('title', index)} : ce modèle de rencontre ne possède pas de défi compatible.")
                if item.get("use_custom_map") and not item.get("custom_map"):
                    errors.append(f"Joueur {item.get('title', index)} : map de recrutement absente.")
                if item.get('custom_head_blend'):
                    head_path=Path(item['custom_head_blend'])
                    if not head_path.is_absolute():head_path=ROOT/head_path
                    if not head_path.is_file():errors.append(f"Joueur {item.get('title', index)} : fichier Blender de tête introuvable — {head_path}")
                if item.get('sprite_head_shape') is not None and item.get('custom_sprite'):
                    errors.append(f"Joueur {item.get('title', index)} : choisis la coiffure/palette ou l’atlas dessiné, pas les deux.")
                for field,dimensions in (('custom_portrait',(64,64)),('custom_icon',(32,32)),('custom_sprite',None)):
                    if item.get(field):
                        image_path=Path(item[field])
                        if not image_path.is_absolute():image_path=ROOT/image_path
                        if not image_path.is_file():
                            errors.append(f"Joueur {item.get('title', index)} : image introuvable — {image_path}")
                        else:
                            try:
                                with Image.open(image_path) as source:
                                    if source.format!='PNG' or (dimensions and source.size!=dimensions):
                                        expected=f' {dimensions[0]}×{dimensions[1]}' if dimensions else ''
                                        errors.append(f"Joueur {item.get('title', index)} : {field} doit être un PNG{expected}.")
                            except OSError as exc:errors.append(f"Joueur {item.get('title', index)} : image illisible — {exc}")
                for field,dimensions in (('custom_portrait_png',(64,64)),('custom_icon_png',(32,32))):
                    if item.get(field) and not item.get(field.removesuffix('_png')):
                        try:
                            raw=base64.b64decode(item[field],validate=True)
                            if len(raw)>100_000:raise ValueError('image préparée trop volumineuse')
                            with Image.open(io.BytesIO(raw)) as source:
                                if source.format!='PNG' or source.size!=dimensions:
                                    raise ValueError(f'PNG {dimensions[0]}×{dimensions[1]} attendu')
                        except (OSError,ValueError,binascii.Error) as exc:
                            errors.append(f"Joueur {item.get('title', index)} : {field} invalide — {exc}")
                try:
                    player_profile.validate_values(item.get('gender'),item.get('age'),item.get('school'))
                except ValueError as exc:
                    errors.append(f"Joueur {item.get('title', index)} : {exc}")
        encounter_groups={}
        for player in self.pending_queue:
            if isinstance(player,dict) and player.get('kind')=='player' and player.get('start_mode')=='encounter':
                encounter_groups.setdefault(player.get('encounter_map'),[]).append(player)
        for map_name,players in encounter_groups.items():
            if len(players)>7 or sum(int(p.get('encounter_chance',0)) for p in players if str(p.get('encounter_chance','')).isdigit())>=100:
                errors.append(f"Défis aléatoires sur {map_name} : réduis le nombre de joueurs ou leur chance cumulée.")
        destinations={x.get('target_map') for x in self.pending_queue if x.get('kind')=='worldmap'}
        for destination in self.pending_queue:
            if destination.get('kind')=='worldmap':
                destinations.update(x.get('target_map') for x in worldmap_destination.configured_exits(destination))
        linked_maps=set()
        for mapping in self.pending_queue:
            if mapping.get('kind')!='map':
                continue
            name=mapping.get('dest_map')
            if mapping.get('direct_link',True):
                linked_maps.update([name,mapping.get('entry_map')])
            for door in mapping.get('extra_doors',[]):
                linked_maps.update([name,door.get('dest')])
        for mapping in self.pending_queue:
            if mapping.get('kind')=='map' and mapping.get('dest_map') not in linked_maps|destinations:
                errors.append(f"Map {mapping.get('dest_map')} : ajoute au moins une liaison avec une autre map ou une destination sur la carte de ville.")
        city_ids = [x.get("city",1) for x in self.pending_queue if isinstance(x,dict) and x.get("kind")=="worldmap"]
        if len(city_ids)!=len(set(city_ids)):
            errors.append("Une seule destination supplémentaire par ville est disponible pour le moment.")
        if not self.var_target_rom.get().strip().lower().endswith(".nds"):
            errors.append("La ROM de sortie doit avoir l'extension .nds.")
        base = self.var_base_rom.get().strip() or str(ROM_ORIG)
        if base:
            if not (ROOT / base).is_file():
                errors.append(f"ROM de départ introuvable : {base}")
            if (ROOT/base).resolve()==(ROOT/self.var_target_rom.get().strip()).resolve():
                errors.append("Choisis une ROM de sortie différente de la ROM de départ pour conserver ta source.")
        if any(x.get('kind')=='player' for x in self.pending_queue if isinstance(x,dict)):
            source_save=ROOT/add_character.SAVE_SRC
            selected_save=ROOT/self.var_player_save_out.get().strip()
            if not source_save.is_file() and not selected_save.is_file():
                errors.append("Sauvegarde source introuvable : sélectionne une sauvegarde existante dans les fichiers du projet.")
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
        if not self.pending_queue and not self.var_roster_112.get():
            messagebox.showinfo(
                "File d'attente vide",
                "Votre file d'attente est vide !\n"
                "Ajoutez un élément au projet ou activez la capacité de 112 joueurs.",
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
        roster_112_selected=self.var_roster_112.get() or any(
            x.get('kind')=='player' and x.get('start_mode')=='owned' for x in items_snapshot)
        self.compiling = True
        self.btn_compile_all.configure(state="disabled", text="⏳ COMPILATION EN COURS...")
        n_players = sum(1 for x in items_snapshot if x["kind"] == "player")
        total_steps = sum(x["kind"] == "worldmap" for x in items_snapshot) + n_players + 1                                # +1 : remplacement final de la ROM
        total_steps += sum(1 for x in items_snapshot if x["kind"] == "npc")
        total_steps += sum(1 for x in items_snapshot if x["kind"] == "player"
                           and ((x.get("use_custom_map") and x.get("custom_map"))
                                or int(x.get('challenge_count',1))>1))
        if not any(x["kind"] == "map" for x in items_snapshot):
            total_steps += 1
        if any(x["kind"] == "equipment" for x in items_snapshot):
            total_steps += 1
        for x in items_snapshot:
            if x["kind"] == "map":
                total_steps += 4 + (1 if x.get("use_blend") else 0) + (1 if x.get("extra_doors") else 0) \
                    + (1 if x.get("enable_encounters", True) else 0)
        self._progress_start(total_steps)

        def worker():
            build_data=EXTRACTED
            build_workspace=None
            previous_character_data=add_character.EXTRACTED
            previous_character_rom=add_character.ROM_ORIG
            self._compile_env={}
            original_player_files={}
            previous_save=None
            save_published=False
            succeeded=False
            original_save_src=add_character.SAVE_SRC
            previous_challenge_mode=add_character.USE_NATIVE_CHALLENGE_TEAM
            previous_challenge_template=add_character.CHALLENGE_TEAM_TEMPLATE_OVERRIDE
            previous_challenge_level=add_character.CHALLENGE_AVERAGE_LEVEL
            previous_challenge_rule=add_character.CHALLENGE_RULE_ID
            previous_challenge_rules=add_character.CHALLENGE_RULE_IDS
            previous_search_template=add_character.SEARCH_TEMPLATE_ID
            previous_search_name=add_character.NEW_SEARCH_NAME
            staged_save=ROOT/'rom/build/_tmp_studio_players.sav'
            try:
                base_rom = self.var_base_rom.get().strip() or str(ROM_ORIG)
                if base_rom:
                    (ROOT/'rom/build').mkdir(parents=True,exist_ok=True)
                    import tempfile
                    from extract_rom import extract_files
                    build_workspace=tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_studio_base_')
                    workspace=Path(build_workspace.name)
                    snapshot=workspace/'source.nds'
                    shutil.copyfile(ROOT/base_rom,snapshot)
                    selected=ndspy.rom.NintendoDSRom.fromFile(str(snapshot))
                    for rel in ('data_iz/logic/fr/unitbase.dat','data_iz/logic/fr/usearch.dat','data_iz/logic/mapidx.dat'):
                        try:selected.getFileByName(rel)
                        except ValueError:raise ValueError("Cette ROM ne contient pas les données Inazuma Eleven 2 attendues.")
                    build_data=workspace/'extracted/data'
                    extract_files(selected.filenames,selected.files,build_data)
                    self._compile_env={'IE2_BUILD_DATA':str(build_data),'IE2_BUILD_SOURCE':str(snapshot)}
                    self.log(f"📀 [Base] Données copiées depuis {base_rom} dans un espace de compilation isolé.")
                if any(x['kind']=='player' for x in items_snapshot):
                    previous_save=save_out.read_bytes() if save_out.is_file() else None
                    original_player_files={rel:(build_data/rel).read_bytes() if (build_data/rel).exists() else None for rel in add_character.FILES}
                    source=save_out if save_out.is_file() else ROOT/original_save_src
                    if not source.is_file():raise ValueError(f"Sauvegarde source introuvable : {source}")
                    staged_save.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source,staged_save)
                    add_character.SAVE_SRC=staged_save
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
                    new_index, new_id, usearch_slot = find_next_free_character_slot(build_data)
                    self.log(f"⚽ [Joueur] Injection de '{p_item['full_name']}' (Slot={new_index}, ID={new_id})...")
                    add_character.EXTRACTED = build_data
                    add_character.ROM_ORIG = ROM_ORIG
                    add_character.NEW_FULL_NAME = p_item["full_name"]
                    add_character.NEW_SHORT_NAME = p_item["short_name"]
                    add_character.NEW_DESCRIPTION = p_item["desc"]
                    add_character.ELEMENT = p_item["elem"]
                    add_character.APPEARANCE_TEMPLATE_INDEX = p_item["app_idx"]
                    challenge_count=int(p_item.get('challenge_count',1))
                    add_character.SCENE_TEMPLATE_ID = recruitment_challenges.scene_for(challenge_count,p_item["scene_id"])
                    add_character.NEW_INDEX = new_index
                    add_character.NEW_ID = new_id
                    add_character.USEARCH_SLOT = usearch_slot
                    add_character.NEW_PE = tuple(p_item["pe"])
                    add_character.NEW_PT = tuple(p_item["pt"])
                    add_character.NEW_STATS = {k: tuple(v) for k, v in p_item["stats"].items()}
                    add_character.NEW_MOVES = [(m[0], m[1]) for m in p_item["moves"]]
                    add_character.NEW_TEXTS = {int(k): v for k, v in p_item["texts"].items()}
                    fallback=self.db.location_details.get(p_item['scene_id'],{}).get('challenge_team_template')
                    script_team=self.db.location_details.get(p_item['scene_id'],{}).get('script_team')
                    add_character.USE_NATIVE_CHALLENGE_TEAM = challenge_count>1 or bool(p_item.get('native_challenge_team',False)) or (script_team not in add_character.CHALLENGE_TEAM_KEYS)
                    add_character.CHALLENGE_TEAM_TEMPLATE_OVERRIDE=p_item.get('challenge_team_template') or fallback
                    add_character.CHALLENGE_AVERAGE_LEVEL=p_item.get('challenge_level')
                    add_character.CHALLENGE_RULE_ID=p_item.get('challenge_rule')
                    add_character.CHALLENGE_RULE_IDS=recruitment_challenges.rules_for_item(p_item)
                    add_character.SEARCH_TEMPLATE_ID=p_item.get('search_model_id') or self.db.location_details.get(p_item['scene_id'],{}).get('search_model_id')
                    add_character.NEW_SEARCH_NAME=p_item.get('search_name')
                    if fallback and fallback!=script_team:
                        self.log(f"⚽ [Recrutement] Rencontre {p_item['scene_id']} conservée ; conditions de recherche du modèle {add_character.SEARCH_TEMPLATE_ID}, équipe {add_character.CHALLENGE_TEAM_TEMPLATE_OVERRIDE}.")
                    add_character.SAVE_OUT = staged_save
                    add_character.apply()
                    start_mode=p_item.get('start_mode','hillman')
                    staged_save.write_bytes(player_start_state.configure_save(
                        staged_save.read_bytes(),new_index,new_id,start_mode))
                    self.log(f"🎮 [Départ] {p_item['full_name']} : " + {
                        'hillman':'recrutable chez Hillman',
                        'owned':'déjà dans l’équipe',
                        'encounter':'à découvrir dans un défi aléatoire',
                    }[start_mode])
                    team_key=add_character.challenge_commands(add_character.SEARCH_KEY_BASE+new_id)[0][0]
                    team_header=(build_data/'data_iz/logic/fr/team.pkh').read_bytes()
                    team_body=(build_data/'data_iz/logic/fr/team.pkb').read_bytes()
                    team_count=struct.unpack_from('<H',team_header,0x16)[0]
                    team_keys=[struct.unpack_from('<I',team_header,0x30+4*i)[0] for i in range(team_count)]
                    team_off=team_keys.index(team_key)*add_character.TEAM_RECORD
                    actual_levels=tuple(team_body[team_off+0x36:team_off+0x3a])
                    self.log(f"⚽ [Défi] Niveaux réellement écrits dans la ROM pour {p_item['full_name']} : "
                             + ', '.join(map(str,actual_levels)) + f" (moyenne {sum(actual_levels)/4:g}).")

                    if p_item["pos_byte"] is not None:
                        ub_path = build_data / "data_iz/logic/fr/unitbase.dat"
                        ub_data = bytearray(ub_path.read_bytes())
                        ub_data[new_index * 96 + 0x55] = p_item["pos_byte"]
                        ub_path.write_bytes(ub_data)

                    ub_path=build_data/'data_iz/logic/fr/unitbase.dat'
                    school_path=build_data/'data_iz/logic/fr/uschool.dat'
                    profile,schools=player_profile.apply_profile(ub_path.read_bytes(),school_path.read_bytes(),new_index,
                        p_item.get('gender'),p_item.get('age'),p_item.get('school'),p_item.get('body_shape'))
                    ub_path.write_bytes(profile)
                    school_path.write_bytes(schools)
                    created_players.append((new_id, p_item))
                    self._progress_tick()

                # Sans map, on reconstruit quand meme une ROM de travail propre.
                # La ROM finale n'est remplacee qu'apres le succes de toutes les etapes.
                if base_rom or not maps_q:
                    self._run_cmd([
                        sys.executable, str(ROOT / "tools/build_rom.py"),
                        str(build_data.parent), str(work_rom),
                    ])
                    # Older test ROMs can retain a redirect from Hokkaido to
                    # mr99i03 even when that custom map is no longer in the project.
                    work=ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                    native=ndspy.rom.NintendoDSRom.fromFile(str(ROM_ORIG))
                    if restore_stale_hokkaido_exit(work,native):
                        work.saveToFile(str(work_rom))
                        self.log('🚪 [Hokkaïdo] Ancienne sortie de test restaurée vers mr10b06.')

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

                    player_backups = {p: (build_data / p).read_bytes() for p in add_character.FILES if (build_data / p).exists()}

                    self.log(f"🗺️ [Map 3D] Import de la scène {scene_dir.name} vers {dest_map} (A={dest_a})...")
                    cmd_scene = [
                        sys.executable,
                        str(ROOT / "tools/make_test_rom_scene.py"),
                        str(scene_dir),
                        "--skip-build",
                        "--host",
                        "mr99i03",
                    ]
                    if minimap_png.exists():
                        cmd_scene += ["--minimap", str(minimap_png)]
                    self._run_cmd(cmd_scene)

                    for p, data in player_backups.items():
                        (build_data / p).write_bytes(data)
                    self._run_cmd([sys.executable, str(ROOT / "tools/build_rom.py"), str(build_data.parent), str(tmp_rom1)])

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
                        "--no-preview",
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
                    if not m_item.get("direct_link",True):
                        separate_cmd.append("--no-direct-link")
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

                # Les destinations sont raccordées après l'import des maps.
                for destination in (x for x in items_snapshot if x["kind"] == "worldmap"):
                    config_path = ROOT / "rom/build/_tmp_worldmap_config.json"
                    try:
                        config_path.write_text(json.dumps(destination, ensure_ascii=False), encoding="utf-8")
                        self.log(f"🌍 [Carte] {worldmap_destination.CITIES[destination['city']]} : {destination['label']} → {destination['target_map']}")
                        self._run_cmd([sys.executable, str(ROOT / "tools/worldmap_destination.py"),
                                       "--input", str(work_rom), "--output", str(work_rom),
                                       "--config", str(config_path)])
                    finally:
                        config_path.unlink(missing_ok=True)

                # 3. Deplacer les joueurs qui ont choisi une Map 3D personnalisee comme lieu de rencontre
                for new_id, p_item in created_players:
                    if p_item.get('custom_head_blend'):
                        blend=Path(p_item['custom_head_blend'])
                        if not blend.is_absolute():blend=ROOT/blend
                        self.log(f"🎨 [Tête 3D] Visage et cheveux personnalisés de {p_item['full_name']} (B et S)…")
                        self._run_cmd([sys.executable,str(ROOT/'tools/character_model_import.py'),'--input',str(work_rom),'--output',str(work_rom),'--blend',str(blend),'--character',str(new_id)])
                    if any(p_item.get(field) for field in ('custom_portrait','custom_icon','custom_portrait_png','custom_icon_png')):
                        command=[sys.executable,str(ROOT/'tools/character_2d_import.py'),'--input',str(work_rom),'--output',str(work_rom),'--character',str(new_id)]
                        for field,option in (('custom_portrait','--portrait'),('custom_icon','--icon')):
                            if p_item.get(field):
                                image_path=Path(p_item[field])
                                if not image_path.is_absolute():image_path=ROOT/image_path
                                command.extend((option,str(image_path)))
                            elif p_item.get(field+'_png'):
                                if build_workspace is None:raise ValueError('Espace temporaire de compilation absent.')
                                image_path=Path(build_workspace.name)/f'prepared_{new_id}_{field}.png'
                                image_path.write_bytes(base64.b64decode(p_item[field+'_png'],validate=True))
                                command.extend((option,str(image_path)))
                        self.log(f"🖼️ [2D] Portrait et/ou icône personnalisés de {p_item['full_name']}…")
                        self._run_cmd(command)
                    if p_item.get('custom_sprite'):
                        atlas=Path(p_item['custom_sprite'])
                        if not atlas.is_absolute():atlas=ROOT/atlas
                        self.log(f"🚶 [Sprites 2D] Directions et animations personnalisées de {p_item['full_name']}…")
                        command=[sys.executable,str(ROOT/'tools/character_sprite_import.py'),'--input',str(work_rom),'--output',str(work_rom),'--character',str(new_id),'--atlas',str(atlas)]
                        if not (p_item.get('custom_icon') or p_item.get('custom_icon_png')):
                            command.append('--sync-icon')
                        self._run_cmd(command)
                    elif p_item.get('sprite_head_shape') is not None:
                        command=[sys.executable,str(ROOT/'tools/character_sprite_import.py'),'--input',str(work_rom),'--output',str(work_rom),'--character',str(new_id),'--shape',str(p_item['sprite_head_shape']),'--palette-source',str(p_item['sprite_palette_source'])]
                        if p_item.get('sprite_palette_colors'):
                            command.extend(('--colors',','.join(p_item['sprite_palette_colors'])))
                        if not (p_item.get('custom_icon') or p_item.get('custom_icon_png')):
                            command.append('--sync-icon')
                        self.log(f"🎨 [Coiffure 2D] Forme et couleurs de {p_item['full_name']}…")
                        self._run_cmd(command)
                    self._run_cmd([sys.executable,str(ROOT/'tools/character_face_id.py'),
                                   '--input',str(work_rom),'--output',str(work_rom),
                                   '--character',str(new_id)])
                    needs_relocation=((p_item["use_custom_map"] and p_item.get("custom_map"))
                                      or int(p_item.get('challenge_count',1))>1)
                    if needs_relocation or 'recruit_direction' in p_item:
                        move_command=[
                            sys.executable,
                            str(ROOT / "tools/move_luca_recruitment.py"),
                            "--input", str(work_rom),
                            "--output", str(work_rom),
                            "--player-id", str(new_id),
                            "--direction", str(p_item.get('recruit_direction',180.0)),
                        ]
                        if not needs_relocation:
                            self.log(f"🧭 [Recrutement] Orientation de '{p_item['full_name']}' : {p_item['recruit_direction']:g}°.")
                            move_command.append('--direction-only')
                        else:
                            location=self.db.location_details.get(p_item['scene_id'],{})
                            custom=p_item['use_custom_map'] and p_item.get('custom_map')
                            cmap=p_item['custom_map'] if custom else location['map']
                            x,y,z=(p_item['rx'],0.0,p_item['rz']) if custom else location['position']
                            hint=p_item['rhint'] if custom else location['hint']
                            self.log(f"🌟 [Recrutement] Placement de '{p_item['full_name']}' (ID {new_id}) sur {cmap}...")
                            move_command.extend(("--new-map",cmap,"--hint",hint,
                                                 "--x",str(x),"--y",str(y),"--z",str(z)))
                            if not custom:
                                move_command.extend(('--hint-source-scene',str(p_item['scene_id'])))
                        self._run_cmd(move_command)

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

                # 3c. Chaussures et gants
                equipment_items = [x for x in items_snapshot if x["kind"] == "equipment"]
                if equipment_items:
                    rom_tmp = ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                    for line in equipment_tab.apply_items(rom_tmp, equipment_items):
                        self.log(f"🥾 [Équipement] {line}")
                    rom_tmp.saveToFile(str(work_rom))
                    self._progress_tick()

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
                    encounter_players=[]
                    for new_id,p_item in created_players:
                        if p_item.get('start_mode')=='encounter':
                            team_key=add_character.challenge_commands(add_character.SEARCH_KEY_BASE+new_id)[0][0]
                            encounter_players.append(dict(map=p_item['encounter_map'],player_id=new_id,
                                                          challenge_team=team_key,chance=p_item['encounter_chance']))
                    if encounter_players:
                        for message in player_random_encounter.apply(rom,encounter_players):
                            self.log('🎲 [Rencontre] '+message)
                    restored=worldmap_destination.ensure_caravan_return(rom)
                    if restored or encounter_players:
                        rom.saveToFile(str(work_rom))
                    for rel_p in ("data_iz/script/fr/eve.pkh", "data_iz/script/fr/eve.pkb",
                                  "data_iz/script/fr/evet.pkh", "data_iz/script/fr/evet.pkb"):
                        (build_data / rel_p).write_bytes(rom.getFileByName(rel_p))

                if roster_112_selected:
                    from build_roster_112 import apply_roster_112
                    self.log('👥 [Équipe] Extension de la capacité à 112 joueurs…')
                    roster_rom=ndspy.rom.NintendoDSRom.fromFile(str(work_rom))
                    changed=apply_roster_112(roster_rom)
                    if changed:
                        roster_rom.saveToFile(str(work_rom))
                    self.log('👥 [Équipe] Capacité 112 vérifiée'
                             + (' (déjà présente dans la ROM de départ).' if not changed else '.'))

                # Publication atomique : une erreur ne detruit jamais la derniere ROM valide.
                if players_q:
                    save_out.parent.mkdir(parents=True,exist_ok=True)
                    os.replace(staged_save,save_out)
                    save_published=True
                os.replace(work_rom, rom_out)
                succeeded=True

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
                add_character.EXTRACTED=previous_character_data
                add_character.ROM_ORIG=previous_character_rom
                add_character.SAVE_SRC=original_save_src
                add_character.SAVE_OUT=save_out
                if not succeeded:
                    if save_published:
                        if previous_save is None:save_out.unlink(missing_ok=True)
                        else:save_out.write_bytes(previous_save)
                    for rel,contents in original_player_files.items():
                        path=build_data/rel
                        if contents is None:path.unlink(missing_ok=True)
                        else:path.write_bytes(contents)
                add_character.USE_NATIVE_CHALLENGE_TEAM=previous_challenge_mode
                add_character.CHALLENGE_TEAM_TEMPLATE_OVERRIDE=previous_challenge_template
                add_character.CHALLENGE_AVERAGE_LEVEL=previous_challenge_level
                add_character.CHALLENGE_RULE_ID=previous_challenge_rule
                add_character.CHALLENGE_RULE_IDS=previous_challenge_rules
                add_character.SEARCH_TEMPLATE_ID=previous_search_template
                add_character.NEW_SEARCH_NAME=previous_search_name
                staged_save.unlink(missing_ok=True)
                for temp in (
                    ROOT / "rom/build/_tmp_q_scene1.nds",
                    ROOT / "rom/build/_tmp_q_scene2.nds",
                    ROOT / "rom/build/_tmp_q_scene2.png",
                    ROOT / "rom/build/_tmp_mod_studio_project.nds",
                    *(ROOT / "rom/build").glob("_tmp_minimap_*.png"),
                ):
                    temp.unlink(missing_ok=True)
                self._compile_env={}
                if build_workspace is not None:build_workspace.cleanup()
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
        if hasattr(self,'recruit_preview'):self.recruit_preview.schedule()
        self.cb_profile_school.configure(values=[label for label,value in self.db.school_choices])
        self.cb_recruit_region.configure(values=['Tous les lieux']+sorted({detail['region'] for detail in self.db.location_details.values()},key=str.casefold))
        self._refresh_encounter_maps()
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
        self.lbl_app_portrait.configure(image=p_face)
        self.lbl_app_portrait.image = p_face
        self.lbl_app_name.configure(text=f"{ch.full_name} (ID {ch.pid} • Slot {ch.index} • {ch.elem_label})")
        self._refresh_player_body_preview()

    def _refresh_player_body_preview(self):
        ch=self.selected_app_char
        shape=player_profile.BODY_SHAPES.get(self.var_body_shape.get())
        build,variant=shape if shape is not None else (ch.body_var,self._body_variant(ch))
        wear=self.db.wear_rows[ch.outfit_row] if 0<=ch.outfit_row<len(self.db.wear_rows) else None
        if wear is not None:
            group=wear['model_group']
            valid=[]
            for label,candidate in player_profile.BODY_SHAPES.items():
                if candidate is None:
                    valid.append(label)
                elif all(group*10000+candidate[0]*100+candidate[1] in self.db.body_model_keys[bank]
                         for bank in ('pbb','psb')):
                    valid.append(label)
            self.cb_body_shape.configure(values=valid)
            if self.var_body_shape.get() not in valid:
                self.var_body_shape.set('Comme le modèle')
                build,variant=ch.body_var,self._body_variant(ch)
        preview=CharacterInfo(ch.index,ch.pid,ch.full_name,ch.short_name,ch.elem,ch.face_key,
                              ch.spr_id,ch.pal_id,ch.body_id,build,ch.has_npc_dlg,ch.outfit_row)
        sprite=self.db.get_body_sprite_image(preview)
        if sprite is not None:
            photo=ImageTk.PhotoImage(sprite.resize((56,56),Image.Resampling.NEAREST))
        else:
            photo=self.db.get_char_preview(ch,mode='body',size=56)
        self.lbl_app_body.configure(image=photo)
        self.lbl_app_body.image=photo
        if self.db.is_full_sprite(ch):
            note='Sprite 2D complet : son corps reste intégré à la tête. Le choix du gabarit agit sur le corps 3D.'
        elif build==2:
            note='Corps 2D : Tod utilise la variante standard du jeu ; le corps 3D utilise son petit gabarit.'
        else:
            note='Le corps 2D affiché utilise la silhouette choisie ; la tenue en jeu dépend de l’équipe.'
        self.lbl_body_shape_note.configure(text=note)
        if self._body_viewer is not None:self._update_body_shape_preview_3d()
        self._schedule_player_preview()

    def _body_variant(self,ch:CharacterInfo)->int:
        # +0x4e n'est pas inclus dans CharacterInfo (body_id est la classe à +0x53).
        return self.db.unitbase[ch.index*96+0x4e]

    def _open_body_shape_preview(self):
        if self._body_viewer is not None:
            self._body_viewer[0].lift()
            self._update_body_shape_preview_3d()
            return
        if not self.db.loaded:return
        from asset_preview_widget import AssetPreview3D
        top=tk.Toplevel(self)
        top.title('Aperçu du gabarit 3D')
        top.geometry('560x570')
        top.minsize(460,450)
        heading=ttk.Frame(top,padding=8)
        heading.pack(fill='x')
        ttk.Label(heading,text='Personnage 3D avec la tenue du modèle d’apparence').pack(anchor='w')
        ttk.Label(heading,text='Avec un fichier Blender choisi, l’aperçu assemble sa tête et le corps du jeu.',
                  wraplength=510).pack(anchor='w',pady=(2,5))
        mode=tk.StringVar(value='Personnage entier')
        for value in ('Personnage entier','Corps seul'):
            ttk.Radiobutton(heading,text=value,variable=mode,value=value,
                            command=self._update_body_shape_preview_3d).pack(side='left',padx=(0,12))
        version=tk.StringVar(value='B')
        for value in ('B','S'):
            ttk.Radiobutton(heading,text=f'Vue {value}',variable=version,value=value,
                            command=self._update_body_shape_preview_3d).pack(side='left',padx=(0,10))
        viewer=AssetPreview3D(top)
        viewer.pack(fill='both',expand=True,padx=8,pady=(0,8))
        self._body_viewer=(top,viewer,version,mode)
        def close():
            self._body_viewer=None
            viewer.destroy()
            top.destroy()
        top.protocol('WM_DELETE_WINDOW',close)
        self._update_body_shape_preview_3d()

    def _update_body_shape_preview_3d(self):
        if self._body_viewer is None:return
        _top,viewer,version,mode=self._body_viewer
        self._load_player_3d(viewer,version.get(),mode.get())

    def _open_head_palette_editor(self):
        if not self.db.loaded or not hasattr(self,'selected_app_char'):return
        source=next((ch for ch in self.db.characters if ch.spr_id==self.sprite_head_shape),self.selected_app_char)
        HeadPaletteEditor(self,self.db,source,self._set_head_palette_choice,
                          shape=self.sprite_head_shape,palette=self.sprite_palette_source,
                          colors=self.sprite_palette_colors)

    def _set_head_palette_choice(self,shape,palette,colors,name):
        self.sprite_head_shape=shape
        self.sprite_palette_source=palette
        self.sprite_palette_colors=list(colors) if colors else None
        self.var_custom_sprite.set('')
        self._refresh_sprite_head_choice()

    def _clear_head_palette_choice(self):
        self.sprite_head_shape=None
        self.sprite_palette_source=None
        self.sprite_palette_colors=None
        self._refresh_sprite_head_choice()

    def _refresh_sprite_head_choice(self):
        if self.sprite_head_shape is None:
            label='Coiffure 2D : comme le modèle d’apparence'
        else:
            source=next((ch.full_name for ch in self.db.characters if ch.spr_id==self.sprite_head_shape),f'forme {self.sprite_head_shape}')
            suffix=' · couleurs modifiées' if self.sprite_palette_colors else f' · palette {self.sprite_palette_source}'
            label=f'Coiffure 2D : {source}{suffix}'
        self.lbl_sprite_head_choice.configure(text=label)
        self._refresh_custom_2d_previews()

    def _open_image_preparation(self,kind):
        size=64 if kind=='portrait' else 32
        path=filedialog.askopenfilename(parent=self,title=f'Choisir une grande image pour le {kind}',
                                        filetypes=[('Images','*.png *.jpg *.jpeg *.webp *.bmp'),('Tous les fichiers','*.*')])
        if not path:return
        try:
            ImagePreparationDialog(self,path,size,lambda image,name:self._accept_prepared_image(kind,image,name))
        except (OSError,ValueError) as exc:
            messagebox.showerror('Préparation de l’image',str(exc),parent=self)

    def _accept_prepared_image(self,kind,image,source_name):
        data=io.BytesIO()
        image.save(data,format='PNG')
        setattr(self,f'custom_{kind}_png',base64.b64encode(data.getvalue()).decode('ascii'))
        setattr(self,f'custom_{kind}_source',source_name)
        (self.var_custom_portrait if kind=='portrait' else self.var_custom_icon).set('')
        self._refresh_prepared_note()
        self._refresh_custom_2d_previews()

    def _refresh_prepared_note(self):
        labels=[]
        for kind,name in (('portrait','Portrait'),('icon','Icône')):
            if getattr(self,f'custom_{kind}_png',None):
                source=getattr(self,f'custom_{kind}_source','')
                labels.append(f'{name} préparé depuis {source}' if source else f'{name} préparé')
        self.var_prepared_note.set('\n'.join(labels))

    def _refresh_custom_2d_previews(self):
        for variable,label,dimensions,kind in ((self.var_custom_portrait,self.lbl_custom_portrait,(64,64),'portrait'),
                                               (self.var_custom_icon,self.lbl_custom_icon,(32,32),'icon')):
            path_text=variable.get().strip()
            photo=None
            if path_text:
                path=Path(path_text)
                if not path.is_absolute():path=ROOT/path
                try:
                    with Image.open(path) as source:
                        if source.size==dimensions:
                            image=self._ds_image_preview(source.convert('RGBA')).resize((64,64),Image.Resampling.NEAREST)
                            photo=ImageTk.PhotoImage(image,master=label)
                except (OSError,ValueError):pass
            elif getattr(self,f'custom_{kind}_png',None):
                try:
                    raw=base64.b64decode(getattr(self,f'custom_{kind}_png'),validate=True)
                    with Image.open(io.BytesIO(raw)) as source:
                        image=source.convert('RGBA').resize((64,64),Image.Resampling.NEAREST)
                    photo=ImageTk.PhotoImage(image,master=label)
                except (OSError,ValueError,binascii.Error):pass
            if photo is None and kind=='icon':
                photo=self._auto_head_icon_preview()
            label.configure(image=photo if photo is not None else '',text='' if photo else 'Aucun aperçu')
            label.image=photo
        self._schedule_player_preview()

    def _auto_head_icon_preview(self):
        icon=self._auto_head_icon_image()
        if icon is None:return None
        return ImageTk.PhotoImage(icon.resize((64,64),Image.Resampling.NEAREST),master=self.lbl_custom_icon)

    def _auto_head_icon_image(self,fallback_model=False):
        """The list icon (PIL, 32x32) that compilation will derive from the head."""
        if not hasattr(self,'sprite_head_shape'):return None
        try:
            from character_sprite_import import icon_from_head_block
            atlas_path=self.var_custom_sprite.get().strip()
            if atlas_path:
                path=Path(atlas_path)
                if not path.is_absolute():path=ROOT/path
                with Image.open(path) as source:
                    atlas=self._ds_image_preview(source.convert('RGBA'))
                cell=atlas.width//8
                head=atlas.crop((0,0,cell,cell))
                icon=Image.new('RGBA',(32,32))
                icon.alpha_composite(head.resize((16,16),Image.Resampling.NEAREST),(8,8))
            elif self.sprite_head_shape is not None or fallback_model:
                shape=self.sprite_head_shape
                palette_source=self.sprite_palette_source
                if shape is None:
                    shape,palette_source=self.selected_app_char.spr_id,self.selected_app_char.pal_id
                key=next((k for k in (shape*100,shape*100+50) if k in self.db.pch_entries),None)
                palette=self.db.pph_map.get(palette_source) or self.db.pph_map.get(shape)
                if key is None or palette is None:return None
                if self.sprite_palette_colors:
                    words=[]
                    for color in self.sprite_palette_colors:
                        r,g,b=(int(color[i:i+2],16) for i in (1,3,5))
                        words.append(((r*31+127)//255)|(((g*31+127)//255)<<5)|(((b*31+127)//255)<<10))
                    palette=palette[:2]+struct.pack('<15H',*words)
                offset,length=self.db.pch_entries[key]
                data=ndspy.lz10.decompress(self.db.pch_pkb[offset:offset+length])
                icon=icon_from_head_block(data,palette)
            else:return None
            return icon
        except (OSError,ValueError,IndexError,KeyError):return None

    def _refresh_custom_sprite_preview(self):
        photo=None
        path_text=self.var_custom_sprite.get().strip()
        if path_text:
            path=Path(path_text)
            if not path.is_absolute():path=ROOT/path
            try:
                with Image.open(path) as source:
                    if source.format=='PNG':
                        image=self._ds_image_preview(source.convert('RGBA'))
                        image.thumbnail((320,320),Image.Resampling.NEAREST)
                        photo=ImageTk.PhotoImage(image,master=self.lbl_custom_sprite)
            except (OSError,ValueError):pass
        self.lbl_custom_sprite.configure(image=photo if photo is not None else '')
        self.lbl_custom_sprite.image=photo
        self._refresh_custom_2d_previews()

    def _current_sprite_atlas(self):
        """Atlas (PIL), nombre d'images, taille de case et séquences natives de la tête 2D choisie."""
        from character_sprite_import import _frames,_layout,render_block_atlas,native_sequences
        shape=self.sprite_head_shape if self.sprite_head_shape is not None else self.selected_app_char.spr_id
        key=next((number for number in (shape*100,shape*100+50) if number in self.db.pch_entries),None)
        if key is None:raise ValueError('La tête 2D du modèle est introuvable.')
        offset,size=self.db.pch_entries[key]
        data=ndspy.lz10.decompress(self.db.pch_pkb[offset:offset+size])
        frames=_frames(data)
        cell,columns,rows=_layout(frames)
        path_text=self.var_custom_sprite.get().strip()
        if path_text:
            path=Path(path_text)
            if not path.is_absolute():path=ROOT/path
            with Image.open(path) as source:
                if source.format!='PNG' or source.size!=(cell*columns,cell*rows):
                    raise ValueError(f'Atlas PNG {cell*columns}×{cell*rows} requis pour ce modèle.')
                atlas=self._ds_image_preview(source.convert('RGBA'))
        else:
            palette_source=self.sprite_palette_source if self.sprite_palette_source is not None else self.selected_app_char.pal_id
            palette=self.db.pph_map.get(palette_source) or self.db.pph_map.get(shape)
            if palette is None:raise ValueError('Palette de la tête 2D introuvable.')
            if self.sprite_palette_colors:
                words=[]
                for color in self.sprite_palette_colors:
                    r,g,b=(int(color[i:i+2],16) for i in (1,3,5))
                    words.append(((r*31+127)//255)|(((g*31+127)//255)<<5)|(((b*31+127)//255)<<10))
                palette=palette[:2]+struct.pack('<15H',*words)
            atlas,_=render_block_atlas(data,palette)
        return atlas,len(frames),cell,native_sequences(data)

    def _open_sprite_frames_viewer(self):
        try:
            from sprite_frames_viewer import SpriteFramesDialog
            atlas,count,cell,sequences=self._current_sprite_atlas()
            SpriteFramesDialog(self,atlas,count,cell,sequences)
        except (OSError,ValueError,IndexError,KeyError) as exc:
            messagebox.showerror('Images de la tête 2D',str(exc),parent=self)

    def _schedule_player_preview(self):
        card=getattr(self,'player_preview',None)
        if card is None or not self.db.loaded or not hasattr(self,'selected_app_char'):return
        if self._player_preview_job is not None:
            try:self.after_cancel(self._player_preview_job)
            except tk.TclError:pass
        self._player_preview_job=self.after(120,self._refresh_player_preview)

    def _custom_2d_pil(self,kind):
        """Image personnalisée (PIL RGBA) du portrait ou de l'icône, ou None."""
        dimensions=(64,64) if kind=='portrait' else (32,32)
        variable=self.var_custom_portrait if kind=='portrait' else self.var_custom_icon
        path_text=variable.get().strip()
        try:
            if path_text:
                path=Path(path_text)
                if not path.is_absolute():path=ROOT/path
                with Image.open(path) as source:
                    if source.size==dimensions:return self._ds_image_preview(source.convert('RGBA'))
            elif getattr(self,f'custom_{kind}_png',None):
                raw=base64.b64decode(getattr(self,f'custom_{kind}_png'),validate=True)
                with Image.open(io.BytesIO(raw)) as source:return source.convert('RGBA')
        except (OSError,ValueError,binascii.Error):pass
        return None

    def _model_face_pil(self,ch):
        if ch.face_key and ch.face_key in self.db.fac_entries:
            try:
                offset,size=self.db.fac_entries[ch.face_key]
                return decode_face_64(ndspy.lz10.decompress(self.db.fac_pkb[offset:offset+size]))
            except Exception:pass
        return None

    def _refresh_player_preview(self):
        self._player_preview_job=None
        card=self.player_preview
        ch=self.selected_app_char
        notes=[]
        portrait=self._custom_2d_pil('portrait')
        if portrait is None:
            portrait=self._model_face_pil(ch)
            if portrait is None:notes.append('Ce modèle n’a pas de portrait.')
        card.set_image('portrait',portrait)
        icon=self._custom_2d_pil('icon') or self._auto_head_icon_image(fallback_model=True)
        card.set_image('icon',icon)
        shape=player_profile.BODY_SHAPES.get(self.var_body_shape.get())
        build=shape[0] if shape is not None else ch.body_var
        look=CharacterInfo(ch.index,ch.pid,ch.full_name,ch.short_name,ch.elem,ch.face_key,
                           ch.spr_id,ch.pal_id,ch.body_id,build,ch.has_npc_dlg,ch.outfit_row)
        card.set_image('sprite',self.db.get_body_sprite_image(look))
        try:
            atlas,count,cell,sequences=self._current_sprite_atlas()
            frames=[atlas.crop(((i%8)*cell,(i//8)*cell,(i%8+1)*cell,(i//8+1)*cell)) for i in range(count)]
            card.set_sprite_frames(frames,sequences)
        except (OSError,ValueError,IndexError,KeyError) as exc:
            card.clear_sprite()
            notes.append(f'Tête animée indisponible : {exc}')
        if card.viewer is not None:self._load_player_3d(card.viewer,'B','Personnage entier')
        card.set_note(' '.join(notes))

    def _load_player_3d(self,viewer,version_value,mode_value):
        ch=self.selected_app_char
        if not 0<=ch.outfit_row<len(self.db.wear_rows):return
        shape=player_profile.BODY_SHAPES.get(self.var_body_shape.get())
        build,variant=shape if shape is not None else (ch.body_var,self._body_variant(ch))
        key=self.db.wear_rows[ch.outfit_row]['model_group']*10000+build*100+variant
        bank='pbb' if version_value=='B' else 'psb'
        if key not in self.db.body_model_keys[bank]:
            viewer.clear()
            viewer.caption.set('Ce gabarit n’existe pas pour cette tenue.')
            return
        if self._body_preview_catalog is None:
            from character_assets import CharacterAssets
            self._body_preview_catalog=CharacterAssets(ROM_ORIG)
        if mode_value=='Corps seul':
            viewer.load(self._body_preview_catalog,bank,key)
            return
        blend_value=self.var_custom_head_blend.get().strip()
        if blend_value:
            blend=Path(blend_value)
            if not blend.is_absolute():blend=ROOT/blend
            if not blend.is_file():
                viewer.clear()
                viewer.caption.set('Fichier Blender introuvable : vérifie le chemin de la tête personnalisée.')
                return
            viewer.load_custom_assembly(self._body_preview_catalog,bank,key,blend)
            return
        face=struct.unpack_from('<H',self.db.unitbase,ch.index*96+0x44)[0]*100
        face_bank='pbf' if version_value=='B' else 'psf'
        hair_bank='pbh' if version_value=='B' else 'psh'
        selection={'visage':(face_bank,face),'coiffure':(hair_bank,face),'gabarit':(bank,key)}
        if any(piece not in self._body_preview_catalog.entries('data_iz/model/char/'+part)
               for part,piece in selection.values()):
            viewer.clear()
            viewer.caption.set('Le visage ou la coiffure native manque pour ce modèle. Choisis « Corps seul ».')
            return
        viewer.load_assembly(self._body_preview_catalog,selection)

    @staticmethod
    def _ds_image_preview(image):
        from character_2d_import import _indexed
        indices,palette=_indexed(image)
        colors=bgr555_to_rgba_lut(palette)
        result=Image.new('RGBA',image.size)
        result.putdata([tuple(int(value) for value in colors[index]) for index in indices])
        return result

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

    def _generate_player_stats(self):
        role=self.var_gen_role.get().split(' - ')[0]
        values=stat_generator.generate(role,self.var_gen_level.get(),[name for name,var in self.gen_assets.items() if var.get()])
        for name,triple in values.items():
            for variable,value in zip(self.stat_vars[name],triple):variable.set(value)
        positions={'GK':'Gardien (0x20)','DF':'Défenseur (0x40)','MF':'Milieu (0x60)','FW':'Attaquant (0x80)'}
        self.var_position.set(f'{role} - {positions[role]}')
        self.gen_status.set('Valeurs appliquées. Relance pour une légère variation avec les mêmes choix.')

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
    def _refresh_unified_doors(self):
        if not hasattr(self,'unified_door_tree') or not hasattr(self,'extra_doors'):
            return
        rows={}
        if self.var_direct_link.get():
            rows['legacy']=(self.var_entry_map.get(),f'{self.var_map_door_x.get():g} / {self.var_map_door_z.get():g}')
        for index,door in enumerate(self.extra_doors):
            rows[f'extra:{index}']=(door['dest'],f"{door['x']:g} / {door['z']:g}")
        for iid in self.unified_door_tree.get_children():
            if iid not in rows:self.unified_door_tree.delete(iid)
        for iid,values in rows.items():
            if self.unified_door_tree.exists(iid):self.unified_door_tree.item(iid,values=values)
            else:self.unified_door_tree.insert('','end',iid=iid,values=values)

    def _new_unified_door(self):
        self.unified_door_tree.selection_set(())
        self._xd_clear_selection()
        self.map_door_tabs.select(1)
        self.var_prev_mode.set('extra')
        self.var_map_click_mode.set('door')

    def _select_unified_door(self,event=None):
        selection=self.unified_door_tree.selection()
        if not selection:return
        if selection[0]=='legacy':
            self.map_door_tabs.select(0)
            self.var_prev_mode.set('main')
        else:
            index=selection[0].split(':')[1]
            self.map_door_tabs.select(1)
            self.tree_doors.selection_set(index)
            self._on_extra_door_select()
            self.var_prev_mode.set('extra')
        self._refresh_all_map_canvases()

    def _remove_unified_door(self):
        selection=self.unified_door_tree.selection()
        if not selection:return
        if selection[0]=='legacy':self.var_direct_link.set(False)
        else:
            self.tree_doors.selection_set(selection[0].split(':')[1])
            self._on_extra_door_del()
        self._refresh_unified_doors()
        self._new_unified_door()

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
            messagebox.showerror("Porte", f"Nom de map invalide : '{dest}' (format mr07b01).")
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
            messagebox.showerror("Porte", "Une valeur numérique est invalide.")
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
            messagebox.showerror("Portes", "6 portes maximum pour cette map.")
            return
        else:
            self.extra_doors.append(d)
        self._refresh_extra_tree()
        index=int(sel[0]) if sel else len(self.extra_doors)-1
        self.tree_doors.selection_set(str(index))
        self.unified_door_tree.selection_set(f'extra:{index}')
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

        self._refresh_unified_doors()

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
        q=self._get_queued_map_item(name)
        if q is not None:
            p,ox,oy,sx,sz=self._get_active_map_calibration(name)
            return self._load_minimap_image(p,self._ds_mode_for(name)),(ox,oy,sx,sz),[]
        # A map being prepared may not yet exist in the ROM.
        try:
            selected=self.var_custom_map_slot.get()
            if self.editing_queue_index is not None and self.pending_queue[self.editing_queue_index]['kind']=='map':
                form_name=self.pending_queue[self.editing_queue_index]['dest_map']
            else:
                form_name=self._next_free_slot()[0] if selected==AUTO_SLOT else selected.split()[0]
            path=ROOT/self.var_minimap_png.get()
            if name==form_name and path.is_file():
                return self._load_minimap_image(path,self._ds_mode_for(name)),tuple(float(v.get()) for v in (self.var_orig_x,self.var_orig_y,self.var_scale_x,self.var_scale_z)),[]
        except (ValueError,KeyError,IndexError,RuntimeError):
            pass
        base=self.var_base_rom.get().strip()
        stamp_path=ROOT/base if base else ROM_ORIG
        watched=[stamp_path]
        stamp=tuple(path.stat().st_mtime_ns if path.is_file() else 0 for path in watched)
        key=(base,stamp,name)
        cache=getattr(self,'_zone_preview_cache',{})
        if key in cache:
            return cache[key]
        info=self.conn_db.get(name,{})
        image=None
        calibration=tuple(info['calib']) if info.get('calib') else None
        try:
            from separate_custom_map import raw_entries,plain
            import map2d,mapmod
            from add_map_travel_exit import fields_offset
            rom=self._start_source()
            if rom is not None:
                image=map2d.decode(plain(raw_entries(rom,map2d.B)[mapmod.map_key(name)])).convert('RGBA')
                index=rom.getFileByName('data_iz/logic/mapidx.dat')
                area=next((struct.unpack_from('<H',index,o+8)[0] for o in range(0,len(index),12) if bytes(index[o:o+8]).split(b'\0')[0]==name.encode()),None)
                if area is not None:
                    scripts=raw_entries(rom,fix_test_minimap.EVE)
                    data=plain(scripts[25040000+area])
                    for rid,off,size,op in fix_test_minimap.records(data):
                        if op==0x4037 and data[off+6]==8:
                            start=fields_offset(data[off:off+size])
                            ox,oy,sx,sz=struct.unpack_from('<4i',data,off+start+12)
                            calibration=(ox,oy,sx/4096,sz/4096)
        except (OSError,KeyError,ValueError,struct.error):
            png=ROOT/'rom/export/minimaps'/f'{name}.png'
            if png.is_file():image=Image.open(png).convert('RGBA')
        result=(image,calibration,info.get('doors',[]))
        self._zone_preview_cache={k:v for k,v in cache.items() if k[:2]==key[:2]}
        self._zone_preview_cache[key]=result
        return result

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
            head = "ARRIVÉE — " + head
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
        if self.map_tabs.select()!=str(self.map_pages['doors']):
            return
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
            extra=self.var_prev_mode.get()=='extra'
            if mode == "spawn":
                (self.var_xd_bx if extra else self.var_map_spawn_x).set(x_3d)
                (self.var_xd_bz if extra else self.var_map_spawn_z).set(z_3d)
            elif mode == "door":
                (self.var_xd_x if extra else self.var_map_door_x).set(x_3d)
                (self.var_xd_z if extra else self.var_map_door_z).set(z_3d)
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
        """Source choisie ou ROM originale ; identique à la base de compilation."""
        base=self.var_base_rom.get().strip() if hasattr(self,'var_base_rom') else ''
        path=ROOT/base if base else ROM_ORIG
        if not path.is_file():return None
        stamp=path.stat()
        key=(str(path.resolve()),stamp.st_mtime_ns,stamp.st_size)
        cached=getattr(self,'_preview_source_cache',None)
        if cached is None or cached[0]!=key:
            cached=(key,ndspy.rom.NintendoDSRom.fromFile(str(path)))
            self._preview_source_cache=cached
        return cached[1]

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
                if self.var_direct_link.get():
                    self.canvas_minimap.create_rectangle(
                        d_px - half_w, d_py - half_h, d_px + half_w, d_py + half_h,
                        outline="#ff8800", width=2, fill="#ff8800", stipple="gray50"
                    )

                # Croix rouge = Origine (0,0)
                self.canvas_minimap.create_line(ox - 10, oy, ox + 10, oy, fill="#ff3333", width=2)
                self.canvas_minimap.create_line(ox, oy - 10, ox, oy + 10, fill="#ff3333", width=2)
                self.canvas_minimap.create_oval(ox - 3, oy - 3, ox + 3, oy + 3, outline="white", width=1)

                # Rond vert = Point de Spawn d'arrivee dans la map
                extra_mode=self.var_prev_mode.get()=='extra'
                spx = float((self.var_xd_bx if extra_mode else self.var_map_spawn_x).get())
                spz = float((self.var_xd_bz if extra_mode else self.var_map_spawn_z).get())
                s_px = ox + spx * sx
                s_py = oy + spz * sz
                if self.var_direct_link.get() or extra_mode:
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
                if self.var_prev_mode.get()=="extra":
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
                for cid, inst, (ex, ey, ez), facing in self._read_rom_npcs(tmap):
                    px = ox + ex * sx
                    py = oy + ez * sz
                    gone = self._removal_index(tmap, cid, inst, ex, ez) is not None
                    self.canvas_npc_map.create_oval(px - 4, py - 4, px + 4, py + 4,
                                                    fill="#777777" if gone else "#00a2ff", outline="white")
                    draw_facing(self.canvas_npc_map,px,py,facing,sx,sz,color="#777777" if gone else "#00a2ff")

                # PNJ et Joueurs en attente dans la Queue sur cette map en vert / violet
                for q_item in self.pending_queue:
                    if q_item["kind"] == "npc" and q_item["target_map"] == tmap:
                        px = ox + q_item["x"] * sx
                        py = oy + q_item["z"] * sz
                        self.canvas_npc_map.create_oval(px - 5, py - 5, px + 5, py + 5, fill="#2ecc71", outline="white", width=1)
                        draw_facing(self.canvas_npc_map,px,py,q_item["direction"],sx,sz,color="#2ecc71")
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
                draw_facing(self.canvas_npc_map,px,py,self.var_npc_dir.get(),sx,sz,color="#cc0000")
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
        ("worldmap_destination", "Destination sur la carte de ville"),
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
            env={**os.environ, **getattr(self,"_compile_env",{}), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        )
        assert proc.stdout is not None
        tail: list[str] = []
        for line in proc.stdout:
            self.log(line.rstrip())
            if line.strip():
                tail = (tail + [line.rstrip()])[-3:]
        proc.stdout.close()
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
