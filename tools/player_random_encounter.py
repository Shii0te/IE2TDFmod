"""Give a custom player a weighted random challenge in one map."""
from __future__ import annotations

import struct
from collections import defaultdict

from add_map_npc import command
from fix_test_minimap import EVE, records
from separate_custom_map import plain, packed, raw_entries, write_entries

PROFILE_FILES = ("data_iz/script/rpgencountf.dat", "data_iz/script/rpgencountb.dat")
TEAM_HEADER = "data_iz/logic/fr/team.pkh"
TEAM_BODY = "data_iz/logic/fr/team.pkb"
MAP_INDEX = "data_iz/logic/mapidx.dat"
PROFILE_SIZE = 36
# Les numeros de profil des scripts commencent a 1 : le profil `n` est la ligne `n - 1` des tables (verifie sur 57 lieux).
TEAM_SIZE = 320


def area_for_map(rom, map_name: str) -> int:
    index = bytes(rom.getFileByName(MAP_INDEX))
    target = map_name.encode("ascii")
    for offset in range(0, len(index), 12):
        if index[offset:offset + 8].split(b"\0")[0] == target:
            return struct.unpack_from("<H", index, offset + 8)[0]
    raise ValueError(f"Map de défi introuvable : {map_name}")


def current_profile(script: bytes) -> int:
    values = [struct.unpack_from("<I", script, offset + 12)[0]
              for _, offset, size, opcode in records(script)
              if opcode == 0x4064 and size == 16 and script[offset + 6] == 1]
    active = {value for value in values if value}
    if len(active) != 1:
        raise ValueError("Cette map n'a pas un profil de défis aléatoires unique et actif.")
    return active.pop()


def redirect_profile(script: bytes, old: int, new: int) -> bytes:
    result = bytearray(script)
    changed = 0
    for rid, offset, size, opcode in records(script):
        if opcode == 0x4064 and size == 16 and struct.unpack_from("<I", script, offset + 12)[0] == old:
            result[offset:offset + size] = command(rid, opcode, [1], [new], size=size)
            changed += 1
    if not changed:
        raise ValueError("Commandes de défis aléatoires introuvables sur cette map.")
    return bytes(result)


def _append_team(rom, template_key: int, player_id: int) -> int:
    header = bytearray(rom.getFileByName(TEAM_HEADER))
    body = bytearray(rom.getFileByName(TEAM_BODY))
    count = struct.unpack_from("<H", header, 0x16)[0]
    keys = [struct.unpack_from("<I", header, 0x30 + 4 * i)[0] for i in range(count)]
    if template_key not in keys or len(body) != count * TEAM_SIZE:
        raise ValueError("Équipe modèle du joueur introuvable.")
    new_key = max(keys) + 1
    if new_key > 65535:
        raise ValueError("Plus d'identifiant d'équipe disponible.")
    source = keys.index(template_key) * TEAM_SIZE
    record = bytearray(body[source:source + TEAM_SIZE])
    struct.pack_into("<H", record, 0x20, new_key)
    # Les défis aléatoires affichent les quatre premiers adversaires.
    # Mettre le nouveau joueur en tête garantit sa présence dans le défi.
    for offset in range(0x40, TEAM_SIZE - 7, 8):
        if struct.unpack_from("<H", record, offset)[0] == player_id:
            record[offset:offset + 8] = bytes(8)
    record[0x40:0x42] = struct.pack("<H", player_id)
    header = bytearray(header[:0x30]) + struct.pack("<" + "I" * (count + 1), *keys, new_key)
    header.extend(bytes((-len(header)) % 16))
    struct.pack_into("<H", header, 0x16, count + 1)
    rom.setFileByName(TEAM_HEADER, bytes(header))
    rom.setFileByName(TEAM_BODY, bytes(body + record))
    return new_key


def _new_profile(data: bytes, source_index: int, additions: list[tuple[int, int]]) -> bytes:
    if len(data) % PROFILE_SIZE or not 0 <= source_index < len(data) // PROFILE_SIZE:
        raise ValueError("Table des défis aléatoires invalide.")
    if len(additions) > 7 or sum(weight for _, weight in additions) >= 100:
        raise ValueError("Trop de personnages ou de chances sur cette map.")
    source = data[source_index * PROFILE_SIZE:(source_index + 1) * PROFILE_SIZE]
    native = [struct.unpack_from("<HH", source, 4 + 4 * i) for i in range(8)]
    native = [(team, weight) for team, weight in native if team and weight]
    native = native[:8 - len(additions)]
    if not native:
        raise ValueError("Le profil de défis de cette map ne contient aucune équipe native.")
    empty_count = 8 - len(native) - len(additions)
    budget = 100 - sum(weight for _, weight in additions) - empty_count
    total = sum(weight for _, weight in native)
    scaled = [weight * budget // total for _, weight in native]
    residues = [weight * budget % total for _, weight in native]
    for i in sorted(range(len(native)), key=lambda n: residues[n], reverse=True)[:budget - sum(scaled)]:
        scaled[i] += 1
    rows = [(team, weight) for (team, _), weight in zip(native, scaled) if weight]
    rows.extend(additions)
    rows.extend([(0, 1)] * (8 - len(rows)))
    result = bytearray(source[:4])
    for team, weight in rows:
        result.extend(struct.pack("<HH", team, weight))
    return data + result


def apply(rom, players: list[dict]) -> list[str]:
    """Each player: map, player_id, challenge_team, chance (5..50)."""
    by_map = defaultdict(list)
    for item in players:
        by_map[item["map"]].append(item)
    messages = []
    for map_name, group in by_map.items():
        area = area_for_map(rom, map_name)
        eve = raw_entries(rom, EVE)
        scene_key = 25040000 + area
        if scene_key not in eve:
            raise ValueError(f"Script de défis introuvable pour {map_name}.")
        script = plain(eve[scene_key])
        old_profile = current_profile(script)
        additions = []
        for item in group:
            chance = int(item["chance"])
            if chance not in (5, 10, 20, 30, 50):
                raise ValueError("Chance de rencontre invalide.")
            key = _append_team(rom, item["challenge_team"], item["player_id"])
            additions.append((key, chance))
            messages.append(f"{item['player_id']} : {chance} % de défis sur {map_name} (équipe {key})")
        indexes = []
        for path in PROFILE_FILES:
            data = bytes(rom.getFileByName(path))
            indexes.append(len(data) // PROFILE_SIZE)
            rom.setFileByName(path, _new_profile(data, old_profile - 1, additions))
        if len(set(indexes)) != 1:
            raise ValueError("Tables de défis des deux versions désynchronisées.")
        eve[scene_key] = packed(redirect_profile(script, old_profile, indexes[0] + 1), eve[scene_key])
        write_entries(rom, EVE, eve)
    return messages
