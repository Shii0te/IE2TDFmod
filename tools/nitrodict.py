"""
Dictionnaires Nitro (info blocks) : arbre de recherche Patricia sur les noms (16 octets, remplis de zeros).

Disposition (relative au debut du dictionnaire) :
  u8 0, u8 n, u16 taille totale
  u16 8 (taille de l'en-tete de l'arbre), u16 taille de l'arbre (4 + 4 (n + 1)... voir build), puis n+1 noeuds de 4 octets
  u16 taille d'un element de donnees, u16 taille du bloc de donnees, n elements, n noms de 16 octets.
Noeud : (bit_de_test, gauche, droite, indice_du_nom). Le noeud 0 est la tete (bit 127, cle = 16 zeros).
Les noms sont lus comme un entier de 128 bits : bit b = (octet b // 8 >> (b % 8)) & 1.
Recherche : on part du noeud 0 ; on suit droite si le bit de test du noeud courant vaut 1, gauche sinon, tant que le
bit de test du noeud suivant est inferieur a celui du noeud precedent ; le noeud atteint donne l'indice du nom.
La construction suit l'insertion Patricia de Sedgewick (noeud k = k-ieme nom insere).
"""
import struct


def bit(name: bytes, b: int) -> int:
    return (name[b // 8] >> (b % 8)) & 1


def pad(name: str) -> bytes:
    raw = name.encode("latin1")
    assert len(raw) <= 16, f"nom trop long : {name}"
    return raw.ljust(16, b"\0")


def lookup(nodes, names, name: str):
    """nodes : [(bit, gauche, droite, idx)] ; names : liste des noms. Renvoie l'indice trouve (ou None)."""
    key = pad(name)
    cur = 0
    while True:
        prev = cur
        cur = nodes[cur][2] if bit(key, nodes[cur][0]) else nodes[cur][1]
        if nodes[cur][0] >= nodes[prev][0]:
            break
    idx = nodes[cur][3]
    return idx if cur != 0 and pad(names[idx]) == key else None


def build(names):
    """Construit les n+1 noeuds pour une liste de noms (insertion dans l'ordre)."""
    keys = [b"\0" * 16] + [pad(n) for n in names]
    node = [[127, 1, 0, 0]]                     # tete : gauche -> noeud 1 des qu'il existe, droite -> elle-meme
    node[0][1] = 0
    for k in range(1, len(keys)):
        key = keys[k]
        # recherche du noeud le plus proche
        cur = 0
        while True:
            prev = cur
            cur = node[cur][2] if bit(key, node[cur][0]) else node[cur][1]
            if node[cur][0] >= node[prev][0]:
                break
        near = keys[cur]
        if near == key:
            raise ValueError(f"nom en double : {names[k - 1]}")
        diff = next(b for b in range(127, -1, -1) if bit(key, b) != bit(near, b))
        # descente jusqu'a l'endroit d'insertion
        parent = 0
        cur = node[0][2] if bit(key, node[0][0]) else node[0][1]
        while node[cur][0] < node[parent][0] and node[cur][0] > diff:
            parent = cur
            cur = node[cur][2] if bit(key, node[cur][0]) else node[cur][1]
        new = [diff, 0, 0, k - 1]
        if bit(key, diff):
            new[1], new[2] = cur, k
        else:
            new[1], new[2] = k, cur
        node.append(new)
        if bit(key, node[parent][0]):
            node[parent][2] = k
        else:
            node[parent][1] = k
    return [tuple(x) for x in node]


def pack_dict(names, data_items, datum_size):
    """Serialise un dictionnaire complet. data_items : liste de bytes de longueur datum_size."""
    n = len(names)
    nodes = build(names)
    tree = b"".join(struct.pack("<BBBB", *nd) for nd in nodes)
    head = struct.pack("<BBH", 0, n, 0)
    sub = struct.pack("<HH", 8, 4 + 4 * (n + 1) + 4)   # sera corrige ci-dessous
    sub = struct.pack("<HH", 8, 8 + 4 * (n + 1) - 4 + 4)
    body = head + struct.pack("<HH", 8, 4 + 4 + 4 * (n + 1) - 4 + 0)
    # format exact : voir tests sur les dictionnaires reels (read_dict_raw)
    raise NotImplementedError


def read_dict_raw(d: bytes, off: int):
    """Lit un dictionnaire ; renvoie (nodes, names, data_items, datum_size, total_size)."""
    n = d[off + 1]
    nodes = [tuple(d[off + 8 + 4 * i:off + 12 + 4 * i]) for i in range(n + 1)]
    p = off + 12 + 4 * n
    dsz, dblock = struct.unpack_from("<HH", d, p)
    p += 4
    items = [bytes(d[p + i * dsz:p + (i + 1) * dsz]) for i in range(n)]
    names = [d[p + n * dsz + 16 * i:p + n * dsz + 16 * i + 16].split(b"\0")[0].decode("latin1") for i in range(n)]
    total = struct.unpack_from("<H", d, off + 2)[0]
    return nodes, names, items, dsz, total
