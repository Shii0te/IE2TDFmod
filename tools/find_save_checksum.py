"""
Cherche l'algorithme et la plage de la somme de controle des donnees de la save (valeur a 0x20).
L'en-tete (0x00) est deja identifie : CRC32 zlib sur [0x04, 0x40).
"""
import zlib, binascii
from pathlib import Path

s = Path("saves/ie2tdf.sav").read_bytes()
T32 = int.from_bytes(s[0x20:0x24], "little")
targets = {T32, int.from_bytes(s[0x20:0x24], "big"), T32 & 0xFFFF, T32 >> 16}
print("cible 0x20 =", hex(T32))


def table_refl(poly):
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        t.append(c)
    return t


def table_msb(poly):
    t = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
        t.append(c)
    return t


T_ZLIB = table_refl(0xEDB88320)
T_C = table_refl(0x82F63B78)
T_MSB = table_msb(0x04C11DB7)

ENDS = set(range(0x40, 0x10001, 4))
starts = [0x24, 0x28, 0x2C, 0x30, 0x40, 0x100, 0x200]
hits = 0
for a in starts:
    st = {
        "crc32 init0": 0, "crc32 init~0": 0xFFFFFFFF,
        "crc32c init~0": 0xFFFFFFFF, "crc32-msb init~0": 0xFFFFFFFF, "crc32-msb init0": 0,
    }
    adler = 1
    hq = 0
    hq_ff = 0xFFFF
    for i in range(a, 0x10000):
        b = s[i]
        for k in ("crc32 init0", "crc32 init~0"):
            c = st[k]; st[k] = T_ZLIB[(c ^ b) & 0xFF] ^ (c >> 8)
        c = st["crc32c init~0"]; st["crc32c init~0"] = T_C[(c ^ b) & 0xFF] ^ (c >> 8)
        for k in ("crc32-msb init~0", "crc32-msb init0"):
            c = st[k]; st[k] = (T_MSB[((c >> 24) ^ b) & 0xFF] ^ (c << 8)) & 0xFFFFFFFF
        end = i + 1
        if end in ENDS:
            if end - a == 0: continue
            adler = zlib.adler32(s[a:end]) if end % 0x1000 == 0 else adler
            hq = binascii.crc_hqx(s[a:end], 0) if end % 0x1000 == 0 else None
            vals = dict(st)
            vals.update({k + " ~": v ^ 0xFFFFFFFF for k, v in st.items()})
            if end % 0x1000 == 0:
                vals["adler32"] = adler
                vals["crc16-ccitt init0"] = hq
                vals["crc16-ccitt initFFFF"] = binascii.crc_hqx(s[a:end], 0xFFFF)
            for name, v in vals.items():
                if v in targets:
                    print(f"TROUVE : {name} sur [0x{a:04X}, 0x{end:04X}) = {hex(v)}")
                    hits += 1
print("termine,", hits, "resultat(s)")
