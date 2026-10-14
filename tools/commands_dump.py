"""
Liste les techniques : command.dat = 512 enregistrements de 28 octets, +20 = u16 position du nom dans command.STR / 32.
Usage: python tools/commands_dump.py [filtre_nom]
"""
import struct
import sys
import ndspy.rom

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
c = bytes(rom.getFileByName("data_iz/logic/fr/command.dat"))
s = bytes(rom.getFileByName("data_iz/logic/fr/command.STR"))
flt = sys.argv[1].lower() if len(sys.argv) > 1 else ""


def text(off32):
    return s[off32*32:].split(b"\0")[0].decode("latin1")


for i in range(len(c)//28):
    r = c[i*28:(i+1)*28]
    name = text(struct.unpack_from("<H", r, 20)[0])
    if flt and flt not in name.lower():
        continue
    if not name:
        continue
    print(f"{i:3d} {r[:20].hex(' ')} | {r[22:].hex(' ')}  {name}")
