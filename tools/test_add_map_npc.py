import struct
import unittest

from add_map_npc import (build_npc_script, command, add_archive_block,
                         custom_dialogue_block)
from fix_test_minimap import records, block


class AddNpcTest(unittest.TestCase):
    def test_custom_dialogue_replaces_all_spoken_variants(self):
        first = struct.pack("<HHHH", 10, 1, 12, 4) + b"old\0"
        marker = struct.pack("<HHHH", 11, 2, 12, 5) + b"tag\0"
        second = struct.pack("<HHHH", 12, 1, 12, 6) + b"two\0"
        source = struct.pack("<I", len(first + marker + second)) + first + marker + second
        result, count = custom_dialogue_block(source, "Salut!\\nBienvenue.")
        self.assertEqual(count, 2)
        self.assertEqual(struct.unpack_from("<I", result)[0], len(result) - 4)
        self.assertEqual(result.count(b"Salut!\\nBienvenue.\0"), 2)
        self.assertIn(b"tag\0", result)

    def test_root_scope_and_signed_coordinates(self):
        header = bytearray(32)
        header[:4] = b"SSD\0"
        body = command(1, 0x3001, [1, 1], [1, 8192])
        body += command(2, 0x6001, [1, 1], [0, 39])
        for rid in range(3, 39):
            op, types, values = 0x3070, [], []
            if rid == 8:
                op, types, values = 0x3058, [1, 1, 1], [1559, 0, 401]
            elif rid == 9:
                op, types, values = 0x305A, [1, 1, 2, 2, 2], [1559, 0, 0, 0, 0]
            elif rid == 10:
                op, types, values = 0x305C, [1, 1, 2], [1559, 0, 0]
            body += command(rid, op, types, values)
        body += command(39, 0x6002, [1, 1], [0, 2])
        struct.pack_into("<I", header, 0x10, len(body))
        original = bytes(header) + body
        result = build_npc_script(original, 1751, 0, (3.5, 0, -10), 180)
        parsed = {rid: (off, size, op) for rid, off, size, op in records(result)}
        self.assertEqual([r[:3] for r in records(result)], [r[:3] for r in records(original)])
        for rid in (1, 2, 39):
            off, size, _ = parsed[rid]
            self.assertEqual(result[off:off + size], original[off:off + size])
        off = parsed[9][0]
        self.assertEqual(struct.unpack_from("<5i", result, off + 12),
                         (1751, 0, 14336, 0, -40960))
        self.assertEqual(result[parsed[8][0] + 6], 2)

    def test_archive_insertion_preserves_old_blocks(self):
        class FakeRom:
            def __init__(self):
                hdr = bytearray(0x30)
                struct.pack_into("<H", hdr, 0x16, 2)
                hdr += struct.pack("<6I", 10, 0, 4, 30, 4, 4)
                self.files = {"test.pkh": hdr, "test.pkb": b"abcdwxyz"}
            def getFileByName(self, name):
                return self.files[name]
            def setFileByName(self, name, data):
                self.files[name] = data
        rom = FakeRom()
        add_archive_block(rom, "test", 20, b"nouveau script")
        self.assertEqual(block(rom, "test", 10), b"abcd")
        self.assertEqual(block(rom, "test", 20), b"nouveau script")
        self.assertEqual(block(rom, "test", 30), b"wxyz")


if __name__ == "__main__":
    unittest.main()
