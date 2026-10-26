"""Correctif de la ROM test_ma_map, sans modifier rom/extracted.

python tools/fix_test_minimap.py [--scale-x 4] [--scale-z 5.333333]
    [--origin-x 128] [--origin-y 136] [--keep-npcs]
    [--remove-caravan-crew --output rom/build/test_ma_map_minimap_v2.nds]

Calibration validee en jeu par l'utilisateur : u=128+4*x, v=136+5.333333*z.
Les ressources 3D, collisions, personnages jouables et sauvegardes sont conservees.
"""
import argparse
import struct
from pathlib import Path

import ndspy.lz10
import ndspy.rom
from PIL import Image

import map2d
import mapmod

EVE = "data_iz/script/fr/eve"
EVET = "data_iz/script/fr/evet"
INIT = 25042700


def text_records(data):
    off = 4
    while off + 8 <= len(data):
        rid, kind, size, _ = struct.unpack_from("<4H", data, off)
        if size < 8 or off + size > len(data):
            raise ValueError(f"EVET invalide a {off:#x}")
        yield rid, kind, data[off + 8:off + size].split(b"\0")[0]
        off += size


def patch_caravan_crew(data, texts):
    """Retire les trois placements communs de caravane, sans changer le flot SSD.

    3058 = creation, 3059 = retrait (deja utilise par le callback de nettoyage).
    Les deux commandes suivantes de position/rotation sont neutralisees pour ne
    pas attendre une operation sur un acteur absent. Seulement groupe 26 et ids
    1301/1105/1118, apres un commentaire explicite de placement de caravane.
    """
    data = bytearray(data)
    recs = list(records(data))
    labels = {rid: text.decode("cp932", errors="replace")
              for rid, kind, text in text_records(texts) if kind == 1}
    changed = []
    for i, (rid, _, _, op) in enumerate(recs):
        label = labels.get(rid, "")
        if op != 0x3070 or "キャラバン" not in label or "配置" not in label:
            continue
        group = recs[i + 1:i + 4]
        if [r[3] for r in group] != [0x3058, 0x305A, 0x305C]:
            raise ValueError(f"Bloc de placement inattendu apres {rid}: {label}")
        for _, off, _, _ in group:
            if struct.unpack_from("<2I", data, off + 12) not in {
                    (1301, 26), (1105, 26), (1118, 26)}:
                raise ValueError(f"Acteur/groupe inattendu apres {rid}")
        _, off, _, _ = group[0]
        struct.pack_into("<H", data, off + 4, 0x3059)
        for _, off, size, _ in group[1:]:
            data[off + 4:off + size] = b"\0" * (size - 4)
            struct.pack_into("<HBB", data, off + 4, 0x3070, 0, 1)
        changed.append(rid)
    return bytes(data), changed


def records(d):
    end = 0x20 + struct.unpack_from("<I", d, 0x10)[0]
    off = 0x20
    while off < end:
        rid, size, opcode = struct.unpack_from("<HHH", d, off)
        if size < 8 or off + size > end:
            raise ValueError(f"SSD invalide a {off:#x}")
        yield rid, off, size, opcode
        off += size


def block(rom, base, key):
    entries = mapmod.read_entries(rom.getFileByName(base + ".pkh"))
    off, size = next((o, s) for k, o, s in entries if k == key)
    raw = bytes(rom.getFileByName(base + ".pkb")[off:off + size])
    return bytes(ndspy.lz10.decompress(raw)) if raw[:1] == b"\x10" else raw


def replace(rom, base, key, data):
    hdr = bytearray(rom.getFileByName(base + ".pkh"))
    body = bytearray(rom.getFileByName(base + ".pkb"))
    index = next(i for i, (k, _, _) in enumerate(mapmod.read_entries(hdr)) if k == key)
    raw = bytes(ndspy.lz10.compress(data))
    assert bytes(ndspy.lz10.decompress(raw)) == data
    off = (len(body) + 15) & ~15
    body.extend(b"\0" * (off - len(body)))
    body.extend(raw)
    struct.pack_into("<III", hdr, 0x30 + index * 12, key, off, len(raw))
    rom.setFileByName(base + ".pkh", hdr)
    rom.setFileByName(base + ".pkb", body)


def patch_init(data, origin, scale, clean):
    data = bytearray(data)
    found = 0
    disabled = []
    for rid, off, size, op in records(data):
        if op == 0x4037 and data[off + 6] == 8:
            # Types 31 13 21 12 : mode, nom, type, origine X/Y, echelles fx12, drapeau.
            start = off + 12
            struct.pack_into("<4i", data, start + 3 * 4,
                             *origin, *(round(s * 4096) for s in scale))
            found += 1
        if clean and 49 <= rid <= 55:
            # Uniquement le bloc de creation/configuration du PNJ local de la caravane.
            # Commentaire sans argument, meme id et meme taille : references SSD intactes.
            data[off + 4:off + size] = b"\0" * (size - 4)
            struct.pack_into("<HBB", data, off + 4, 0x3070, 0, 1)
            disabled.append(rid)
    if found != 1:
        raise ValueError(f"Commande de minimap attendue une fois, trouvee {found} fois")
    if clean and disabled != list(range(49, 56)):
        raise ValueError("Structure du script de caravane inattendue")
    return bytes(data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=Path("rom/build/test_ma_map.nds"))
    p.add_argument("--output", type=Path, default=Path("rom/build/test_ma_map_minimap.nds"))
    p.add_argument("--image", type=Path, default=Path("rom/export/ma_minimap.png"))
    p.add_argument("--scale-x", type=float, default=4.0)
    p.add_argument("--scale-z", type=float, default=16 / 3)
    p.add_argument("--origin-x", type=int, default=128)
    p.add_argument("--origin-y", type=int, default=136)
    p.add_argument("--keep-npcs", action="store_true")
    p.add_argument("--remove-caravan-crew", action="store_true",
                   help="Retirer les trois placements de caravane des scripts communs")
    p.add_argument("--no-preview", action="store_true", help="Ne pas exporter l’aperçu PNG intermédiaire")
    args = p.parse_args()
    if args.input.resolve() == args.output.resolve():
        p.error("Utiliser un fichier de sortie distinct pour conserver la ROM testee")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.input))
    origin = (args.origin_x, args.origin_y)
    scale = (args.scale_x, args.scale_z)
    original = block(rom, EVE, INIT)
    updated = patch_init(original, origin, scale, not args.keep_npcs)
    replace(rom, EVE, INIT, updated)
    crew_changes = {}
    if args.remove_caravan_crew:
        eve_keys = {k for k, _, _ in mapmod.read_entries(rom.getFileByName(EVE + ".pkh"))}
        evet_keys = {k for k, _, _ in mapmod.read_entries(rom.getFileByName(EVET + ".pkh"))}
        marker = "キャラバン".encode("cp932")
        for script_key in sorted(eve_keys & evet_keys):
            texts = block(rom, EVET, script_key)
            if marker not in texts:
                continue
            script = block(rom, EVE, script_key)
            try:
                patched, ids = patch_caravan_crew(script, texts)
            except ValueError as exc:
                # Script ajoute par un mod (ex. recrutement d'un joueur) : structure differente, on le laisse tel quel.
                print(f"  script {script_key} ignore : {ascii(str(exc))}")
                continue
            if ids:
                replace(rom, EVE, script_key, patched)
                crew_changes[script_key] = ids
        if not crew_changes:
            raise ValueError("Aucun placement commun de caravane trouve")
    key = mapmod.map_key("mr99i03")
    minimap = map2d.encode(Image.open(args.image), block(rom, map2d.B, key))
    replace(rom, map2d.B, key, minimap)
    assert block(rom, EVE, INIT) == updated
    assert block(rom, map2d.B, key) == minimap
    args.output.parent.mkdir(parents=True, exist_ok=True)
    preview = args.output.with_suffix(".png")
    if not args.no_preview:
        map2d.decode(minimap).save(preview)
    rom.saveToFile(str(args.output))
    print(f"ROM : {args.output}")
    if not args.no_preview:
        print(f"Apercu : {preview}")
    print(f"Calibration : origine={origin}, pixels/unite={scale}")
    print(f"Placements communs retires : {sum(map(len, crew_changes.values()))} dans {len(crew_changes)} scripts")
    print("PNJ : retrait a confirmer en jeu apres reentree dans la map.")


if __name__ == "__main__":
    main()
