"""Libellés multilignes : rendu, taille, zone tactile et PAC exporté."""
import copy
import unittest
import ndspy.rom
import worldmap_destination as w
from worldmap_label import label_canvas, decode_pac, sfp_resources


class LabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom=ndspy.rom.NintendoDSRom.fromFile(str(w.prototype.ROOT/'rom/build/test_carte_college_style.nds'))
        cls.font=bytes(cls.rom.getFileByName('data_iz/font/FONT12T.NFTR'))

    def test_original_college_keeps_identical_pixels(self):
        assets=sfp_resources(self.rom.getFileByName('data_iz/pic2d/menu/fr/MGMap_02.SPF_'))
        self.assertEqual(decode_pac(assets['MADNP37.PAC'],64,24).tobytes(),label_canvas(self.font,'College').tobytes())

    def test_three_lines_accents_and_export_match_preview(self):
        for text in ['College','Quartier\nrésidentiel','Complexe des\nMessagers\ndes étoiles']:
            for scale,spacing,gap,compact in [(100,1,2,False),(80,0,0,True),(150,-1,1,True)]:
                with self.subTest(text=text,scale=scale):
                    config=copy.deepcopy(w.DEFAULT)
                    config.update(label=text,point=[0,0],label_scale=scale,letter_spacing=spacing,line_gap=gap,compact=compact)
                    w.validate(config)
                    w.graphics(self.rom,config)
                    resources=sfp_resources(self.rom.getFileByName('data_iz/pic2d/menu/fr/MGMap_02.SPF_'))
                    geometry=resources['GMAP_DRAW_INFO_02.DAT'][264:288]
                    preview=label_canvas(self.font,text,**w.label_style(config))
                    self.assertEqual((geometry[2]*8,geometry[3]*8),preview.size)
                    self.assertEqual(tuple(geometry[6:8]),preview.size)
                    self.assertEqual(decode_pac(resources['MADNP37.PAC'],*preview.size).tobytes(),preview.tobytes())

    def test_compact_and_spacing_reduce_dimensions(self):
        normal=label_canvas(self.font,'Quartier\nrésidentiel')
        compact=label_canvas(self.font,'Quartier\nrésidentiel',scale=80,letter_spacing=0,line_gap=0,compact=True)
        self.assertLess(compact.width,normal.width)
        self.assertLessEqual(compact.height,normal.height)

    def test_invalid_sizes_and_overflow_are_rejected(self):
        for text,style in [('a\nb\nc\nd',{}),('A'*80,{}),('College',dict(scale=10)),('College',dict(line_gap=-1))]:
            with self.assertRaises(ValueError): label_canvas(self.font,text,**style)
        config=copy.deepcopy(w.DEFAULT)
        config.update(label='Complexe des\nMessagers\ndes étoiles',point=[192,168])
        with self.assertRaisesRegex(ValueError,'dépasse'): w.graphics(self.rom,config)


if __name__=='__main__':
    unittest.main(verbosity=2)
