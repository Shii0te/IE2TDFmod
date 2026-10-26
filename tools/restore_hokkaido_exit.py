"""Restore the old mr10b05 door 8 redirect left by early custom-map builds."""
import re
import struct

from mapmod import map_key
from separate_custom_map import MAP_ARCHIVES, packed, plain, raw_entries, write_entries


def _destination(data, rec_id):
    pattern = re.compile(rb"(.{2})(.{2})\x14\x00\x00\x00(mr\d\d[a-z]\d\d)\x00", re.S)
    for match in pattern.finditer(data):
        if struct.unpack('<H', match[1])[0] == rec_id:
            return match.start(3), match[3]
    raise ValueError(f'Connexion de la porte {rec_id} absente.')


def _door(data, rec_id):
    offset = 0x20
    while offset + 8 <= len(data):
        rid, size = struct.unpack_from('<HH', data, offset)
        if size < 8 or offset + size > len(data):
            break
        if rid == rec_id and struct.unpack_from('<H', data, offset + 4)[0] == 0x4027:
            return offset, size
        offset += size
    raise ValueError(f'Zone de la porte {rec_id} absente.')


def restore_stale_hokkaido_exit(current, original):
    """Repair only the old mr99i03 redirect; preserve unrelated map edits."""
    base = MAP_ARCHIVES['mbld']
    key = map_key('mr10b05')
    entries = raw_entries(current, base)
    originals = raw_entries(original, base)
    data = bytearray(plain(entries[key]))
    reference = plain(originals[key])
    pos, target = _destination(data, 8)
    if target != b'mr99i03':
        return False
    _, native_target = _destination(reference, 8)
    if native_target != b'mr10b06':
        raise ValueError('La ROM de référence ne possède pas la sortie Hokkaïdo attendue.')
    door_pos, door_size = _door(data, 8)
    ref_pos, ref_size = _door(reference, 8)
    if door_size != ref_size:
        raise ValueError('La porte Hokkaïdo a une taille inattendue ; restauration annulée.')
    data[door_pos:door_pos + door_size] = reference[ref_pos:ref_pos + ref_size]
    data[pos:pos + 7] = native_target
    entries[key] = packed(bytes(data), entries[key])
    write_entries(current, base, entries)
    return True
