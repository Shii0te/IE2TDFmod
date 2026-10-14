"""
Compare les champs de unitstat.dat aux stats affichees en jeu (ecran de recrutement Hillman).
"""
import struct
import ndspy.rom

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
ub = rom.getFileByName("data_iz/logic/fr/unitbase.dat")
us = rom.getFileByName("data_iz/logic/fr/unitstat.dat")

# nom : (niveau, PE, PT, Frappe, Puissance, Precision, Defense, Vitesse, Endurance, Hargne)
SEEN = {
    "Olly Gammy":     (8, 59, 57, 13, 10, 15, 12, 12, 10, 17),
    "Jupiter Jumper": (10, 73, 68, 20, 20, 21, 16, 25, 22, 21),
    "Gus Heeley":     (13, 88, 90, 27, 25, 21, 13, 24, 23, 25),
    "Steve Eagle":    (16, 99, 70, 21, 27, 27, 18, 28, 24, 21),
}

for name, seen in SEEN.items():
    ks = [k for k in range(2400) if bytes(ub[k*96:k*96+32]).split(b"\0")[0] == name.encode()]
    for k in ks:
        e = bytes(us[k*80:(k+1)*80])
        print(f"== {name} (index {k}) niveau {seen[0]} PE {seen[1]} PT {seen[2]} stats {seen[3:]}")
        print("   PE", struct.unpack_from("<HHHH", e, 0), " PT", struct.unpack_from("<HHHH", e, 8))
        print("   7 groupes:", [tuple(e[0x10+4*i:0x14+4*i]) for i in range(7)])
        print("   reste:", e[0x2C:].hex(" "))
