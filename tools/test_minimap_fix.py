"""Verifie le retrait cible des PNJ et la preservation du flot du script."""
import struct
import unittest

from fix_test_minimap import patch_caravan_crew, records


def record(rid, op, values):
    return struct.pack("<HHHBBI", rid, 12 + len(values) * 4, op,
                       len(values), 1, 0x11) + struct.pack(f"<{len(values)}I", *values)


def script(body):
    header = bytearray(32)
    header[:4] = b"SSD\0"
    struct.pack_into("<I", header, 0x10, len(body))
    return bytes(header) + body


class CrewPatchTest(unittest.TestCase):
    def test_only_marked_caravan_group_is_changed(self):
        body = (record(1, 0x3070, []) + record(2, 0x3058, [1301, 26])
                + record(3, 0x305A, [1301, 26, 0, 0, 0])
                + record(4, 0x305C, [1301, 26, 0])
                + record(5, 0x3058, [1301, 27]))
        original = script(body)
        label = "■キャラバン瞳子配置".encode("cp932") + b"\0"
        texts = b"\0" * 4 + struct.pack("<4H", 1, 1, 8 + len(label), 0) + label
        updated, changed = patch_caravan_crew(original, texts)
        self.assertEqual(changed, [1])
        self.assertEqual(len(updated), len(original))
        self.assertEqual([r[:3] for r in records(updated)], [r[:3] for r in records(original)])
        self.assertEqual([r[3] for r in records(updated)],
                         [0x3070, 0x3059, 0x3070, 0x3070, 0x3058])
        last = list(records(original))[-1][1]
        self.assertEqual(updated[last:], original[last:])
        untouched, ids = patch_caravan_crew(original, b"\0" * 4)
        self.assertEqual(untouched, original)
        self.assertEqual(ids, [])


if __name__ == "__main__":
    unittest.main()
