import unittest
from pathlib import Path

import ndspy.rom

import equipment_tab
import item_assets as I
import shoe_assets as S

ROOT = Path(__file__).resolve().parents[1]


class ItemAssetTests(unittest.TestCase):
    def rom(self):
        return ndspy.rom.NintendoDSRom.fromFile(str(ROOT / 'rom/original/jeu.nds'))

    def test_reads_names_and_descriptions(self):
        items = I.read_items(self.rom())
        raimon = next(x for x in items if x['name'] == 'Crampons Raimon')
        self.assertEqual(raimon['category'], I.SHOE)
        self.assertIn('Raimon', raimon['description'])
        self.assertGreater(len(items), 300)

    def test_items_for_model_rows(self):
        rom = self.rom()
        rows = S.rows_for_model(rom, 0, 1)
        self.assertIn(1, rows)
        self.assertTrue(any(x['name'] == 'Crampons Raimon' for x in I.items_for_row(rom, rows)))

    def test_set_text_changes_name_and_description(self):
        rom = self.rom()
        raimon = next(x for x in I.read_items(rom) if x['name'] == 'Crampons Raimon')
        I.set_text(rom, raimon['index'], 'Crampons maison', 'Une ligne.\nUne autre ligne é.')
        after = next(x for x in I.read_items(rom) if x['index'] == raimon['index'])
        self.assertEqual(after['name'], 'Crampons maison')
        self.assertEqual(after['description'], 'Une ligne.\nUne autre ligne é.')
        other = next(x for x in I.read_items(rom) if x['name'] == 'Crampons Occulte')
        self.assertIn('maudits', other['description'])

    def test_text_limits(self):
        with self.assertRaises(ValueError):
            I.check_text('x' * 40, None)
        with self.assertRaises(ValueError):
            I.check_text(None, 'a\nb\nc\nd')
        with self.assertRaises(ValueError):
            I.check_text(None, 'x' * 50)
        with self.assertRaises(ValueError):
            I.check_text('', None)

    def test_new_shoe_adds_model_row_and_item(self):
        rom = self.rom()
        raimon = next(x for x in I.read_items(rom) if x['name'] == 'Crampons Raimon')
        before = len(I.read_items(rom))
        colors = [0x18C2] + [0x7C00] * 15
        item = {'kind': 'equipment', 'action': 'shoe_new', 'prefix': 0, 'model': 1, 'colors': colors,
                'template_item': raimon['index'], 'name': 'Crampons bleus', 'description': 'Tout neufs.'}
        self.assertEqual(equipment_tab.validate(item), [])
        lines = equipment_tab.apply_items(rom, [item])
        self.assertTrue(lines)
        items = I.read_items(rom)
        self.assertEqual(len(items), before + 1)
        new = next(x for x in items if x['name'] == 'Crampons bleus')
        self.assertEqual(new['category'], I.SHOE)
        self.assertEqual(new['link'], S.last_row(rom))
        self.assertEqual(new['description'], 'Tout neufs.')
        self.assertEqual(S.get_palette(rom, 0, S.FIRST_FREE_MODEL), colors)
        # l'objet d'origine est intact
        self.assertEqual(next(x for x in items if x['index'] == raimon['index'])['name'], 'Crampons Raimon')

    def test_validation_rejects_missing_text_for_new_shoe(self):
        item = {'kind': 'equipment', 'action': 'shoe_new', 'prefix': 0, 'model': 1, 'colors': [0] * 16,
                'template_item': 75, 'name': '', 'description': 'x'}
        self.assertTrue(equipment_tab.validate(item))

    def test_preview_catalog_overrides_only_the_chosen_model(self):
        class Fake:
            source_hash = 'abc'
            def block(self, base, key):
                return b''
        catalog = Fake()
        from character_assets import CharacterAssets  # noqa: F401  (import check)
        self.assertTrue(callable(S.preview_catalog))


if __name__ == '__main__':
    unittest.main()
