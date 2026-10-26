"""
Lecture des archives .pkh/.pkb du jeu (en-tete 'PackNum 20080626').
pkh : 0x30 -> entrees de 12 octets (cle u32, offset u32, taille u32) jusqu'a cle 0xFFFFFFFF.
pkb : blocs a l'offset donne, souvent compresses en LZ10 (octet 0x10).
"""
import os
import struct
import ndspy.rom, ndspy.lz10

_rom = None


def rom():
    global _rom
    if _rom is None:
        _rom = ndspy.rom.NintendoDSRom.fromFile(os.environ.get("IE2_BUILD_SOURCE","rom/original/jeu.nds"))
    return _rom


def entries(base):
    pkh = rom().getFileByName(base + ".pkh")
    out, off = {}, 0x30
    while off + 12 <= len(pkh):
        k, o, s = struct.unpack_from("<III", pkh, off)
        if k == 0xFFFFFFFF or (k == 0 and o == 0):
            break
        out[k] = (o, s)
        off += 12
    return out


def block(base, key, ents=None):
    ents = ents or entries(base)
    o, s = ents[key]
    raw = bytes(rom().getFileByName(base + ".pkb")[o:o+s])
    return ndspy.lz10.decompress(raw) if raw[:1] == b"\x10" else raw
