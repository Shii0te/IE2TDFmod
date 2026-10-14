"""
Trouve quelle stat affichee correspond a quel groupe (depart, max, courbe) de unitstat.dat.
Pour chaque permutation, calcule la fraction (affiche - depart) / (max - depart) ; les groupes d'un meme joueur
partageant la meme courbe doivent avoir des fractions proches.
"""
import itertools
import struct
import ndspy.rom

rom = ndspy.rom.NintendoDSRom.fromFile("rom/original/jeu.nds")
us = rom.getFileByName("data_iz/logic/fr/unitstat.dat")
STATS = ["Frappe", "Puissance", "Precision", "Defense", "Vitesse", "Endurance", "Hargne"]
SEEN = {  # index unitbase : (niveau, PE, PT, 7 stats dans l'ordre de l'ecran)
    912: (8, 59, 57, (13, 10, 15, 12, 12, 10, 17)),
    107: (10, 73, 68, (20, 20, 21, 16, 25, 22, 21)),
    160: (13, 88, 90, (27, 25, 21, 13, 24, 23, 25)),
    58:  (16, 99, 70, (21, 27, 27, 18, 28, 24, 21)),
}
groups = {k: [tuple(us[k*80+0x10+4*i:k*80+0x13+4*i]) for i in range(7)] for k in SEEN}

best = []
for perm in itertools.permutations(range(7)):   # perm[stat affichee] = groupe
    score, ok = 0.0, True
    for k, (lvl, _, _, shown) in SEEN.items():
        by_curve = {}
        for s, g in enumerate(perm):
            a, b, c = groups[k][g]
            if not a <= shown[s] <= b:
                ok = False
                break
            by_curve.setdefault(c, []).append((shown[s] - a) / (b - a))
        if not ok:
            break
        for fr in by_curve.values():
            m = sum(fr) / len(fr)
            score += sum((x - m) ** 2 for x in fr)
    if ok:
        best.append((score, perm))
best.sort()
print(len(best), "permutations compatibles")
for score, perm in best[:5]:
    print(f"score {score:.5f} :", {STATS[s]: f"groupe {g}" for s, g in enumerate(perm)})

score, perm = best[0]
print("\nFractions avec la meilleure association (par courbe) :")
for k, (lvl, pe, pt, shown) in SEEN.items():
    us_e = bytes(us[k*80:(k+1)*80])
    pe_a, pe_b, pe_c = struct.unpack_from("<HHH", us_e, 0)
    pt_a, pt_b, pt_c = struct.unpack_from("<HHH", us_e, 8)
    fr = {}
    for s, g in enumerate(perm):
        a, b, c = groups[k][g]
        fr.setdefault(c, []).append(round((shown[s] - a) / (b - a), 3))
    print(f"  niv {lvl:2d} (L-1={lvl-1:2d}) stats {fr}  PE c{pe_c} {round((pe-pe_a)/(pe_b-pe_a),3)}  PT c{pt_c} {round((pt-pt_a)/(pt_b-pt_a),3)}")
