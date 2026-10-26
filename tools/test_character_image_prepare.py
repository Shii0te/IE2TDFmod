import unittest

from PIL import Image

from character_image_prepare import apply_selected_colors, candidate_colors, prepare_image
from character_2d_import import _indexed


class ImagePreparationTests(unittest.TestCase):
    def test_white_background_is_removed_without_erasing_inner_white(self):
        source=Image.new('RGBA',(400,500),(255,255,255,255))
        for y in range(60,440):
            for x in range(50,350):source.putpixel((x,y),(130,50,35,255))
        for y in range(180,260):
            for x in range(160,240):source.putpixel((x,y),(255,255,255,255))
        for method in ('details','pixels'):
            with self.subTest(method=method):
                result=prepare_image(source,64,margin=2,remove_white=True,method=method)
                self.assertEqual(result.size,(64,64))
                self.assertEqual(result.getpixel((0,0))[3],0)
                self.assertEqual(result.getpixel((32,32))[3],255)
                self.assertLessEqual(len({pixel for pixel in result.get_flattened_data() if pixel[3]}),15)
        self.assertEqual(source.getpixel((0,0)),(255,255,255,255))

    def test_icon_preserves_proportions(self):
        source=Image.new('RGBA',(200,100),(0,0,0,0))
        source.paste((200,0,0,255),(0,0,200,100))
        result=prepare_image(source,32,margin=2)
        bounds=result.getchannel('A').getbbox()
        self.assertEqual(bounds,(2,9,30,23))

    def test_accepted_palette_is_preserved_by_import(self):
        image=Image.new('RGBA',(64,64),(0,0,0,0))
        image.putpixel((12,12),(255,0,0,255))
        image.putpixel((13,12),(0,255,0,255))
        indices,palette=_indexed(image)
        self.assertEqual(indices[12*64+12],1)
        self.assertEqual(indices[12*64+13],2)
        self.assertEqual(int.from_bytes(palette[2:4],'little'),31)
        self.assertEqual(int.from_bytes(palette[4:6],'little'),31<<5)

    def test_user_selects_which_source_colors_survive(self):
        source=Image.new('RGBA',(32,32),(255,0,0,255))
        source.paste((0,255,0,255),(0,0,8,32))
        source.paste((0,0,255,255),(8,0,16,32))
        choices=candidate_colors(source)
        self.assertEqual(len(choices),3)
        chosen=[color for color in choices if color != (0,0,255)]
        result=apply_selected_colors(source,chosen)
        self.assertLessEqual(len(set(result.get_flattened_data())),2)
        self.assertNotIn((0,0,255,255),result.get_flattened_data())
        indices,palette=_indexed(result)
        self.assertLessEqual(max(indices),2)


if __name__=='__main__':unittest.main()
