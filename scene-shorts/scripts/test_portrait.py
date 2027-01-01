"""Synthetic checks only. No customer media, model or network required."""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from portrait import exterior, resample, texture, validate_finish
from scene_lib import actor, build


class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.rgb = Image.new('RGB', (180, 320), (130, 80, 40))
        self.mask = Image.new('L', self.rgb.size)
        ImageDraw.Draw(self.mask).rectangle((40, 50, 135, 240), 255)
        self.line = {'outline': {'color': '#FFF0DD', 'width': 5}}

    def test_hidden_green_does_not_tint_scaled_foreground(self):
        rgb = Image.new('RGB', self.rgb.size, 'lime')
        rgb.paste(self.rgb, mask=self.mask)
        for width in [77, 209]:
            im, a = resample(rgb, self.mask, (width, 165), {})
            edge = (a > 0) & (a < 255)
            self.assertTrue(edge.any())
            self.assertTrue(np.all(np.asarray(im)[edge] == [130, 80, 40]))

    def test_spill_is_local_and_preserves_partial_coverage(self):
        self.mask.putpixel((39, 80), 100)
        self.mask.putpixel((15, 80), 100)
        for x in (15, 39):
            self.rgb.putpixel((x, 80), (32, 180, 31))
        pic, a = resample(self.rgb, self.mask, self.rgb.size, {'clean': 1})
        self.assertLess(pic.getpixel((39, 80))[1], 145)
        self.assertEqual(pic.getpixel((15, 80)), self.rgb.getpixel((15, 80)))
        self.assertEqual(pic.getpixel((40, 80)), self.rgb.getpixel((40, 80)))
        np.testing.assert_array_equal(a, np.asarray(self.mask))

    def test_exterior_ignores_holes_specks_and_frame_boundary(self):
        m = np.zeros((110, 110), np.uint8)
        m[20:95, 23:] = 255
        m[35:55, 53:78] = 0
        m[5, 5] = 255
        a = exterior(m, 5)
        self.assertGreater(a[60, 20], 245)
        self.assertFalse(a[30:90, 23:].any())
        self.assertFalse(a[:13].any())
        self.assertFalse(a[m > 0].any())

    def test_width_follows_canvas_not_zoom(self):
        for width in (117, 180, 224):
            im = Image.new('RGB', self.rgb.size)
            vis = actor(im, self.rgb, self.mask, [90, 0, width], 1, [], 0, self.line)
            start = np.where(np.asarray(vis)[119] >= 128)[0][0]
            self.assertGreater(im.getpixel((start-3,119))[2], 160)
            self.assertEqual(im.getpixel((start-8,119)), (0,0,0))
            self.assertEqual(im.getpixel((90,119)), self.rgb.getpixel((90,119)))
            self.assertEqual(vis.getpixel((start-3,119)), 0)

    def test_reject_bad_controls(self):
        for val in [[], {'gain': [1,1]}, {'contrast': float('nan')}, {'grain': -1},
                    {'clean': True}, {'glow': 1}, {'outline': {}},
                    {'outline': {'width': 55, 'color': '#112233'}},
                    {'outline': {'width': 3, 'color': 'blue'}}]:
            with self.subTest(val=val), self.assertRaises(ValueError):
                validate_finish(val)
        validate_finish(self.line)

    def test_grade_does_not_move_alpha(self):
        pic, a = resample(self.rgb, self.mask, self.rgb.size, {'gain':[1.1,1,.9]})
        self.assertEqual(pic.getpixel((60,100)), (143,80,36))
        np.testing.assert_array_equal(a, np.asarray(self.mask))
        self.assertIs(texture(pic, 0, 4), pic)
        self.assertEqual(texture(pic, 2, 8).tobytes(), texture(pic, 2, 8).tobytes())

    def test_fade_review_respects_front_layer(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp).resolve()
            self.mask.save(job/'000000.png')
            plan = dict(root=job, masks='.', n=1, unit=1)
            shot = dict(mode='scene', actor=[[0,90,0,180]], bg='#000000',
                        finish=self.line, fade=[110,0,0,0])
            build(plan, shot, 0, self.rgb)
            self.assertEqual(plan.pop('fade_loss_frames'), [0])
            Image.new('RGBA',(90,320),'#111111').save(job/'card.png')
            shot['front']=[dict(file='card.png',keys=[[0,45,160,90,0,1]])]
            im,area = build(plan,shot,0,self.rgb)
            self.assertNotIn('fade_loss_frames',plan)
            self.assertEqual(im.getpixel((37,100)), (17,17,17))
            self.assertGreater(area,.01)

    def test_translucent_prop_still_reveals_faded_shoulder(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp).resolve()
            self.mask.save(job/'000000.png')
            Image.new('RGBA',(90,320),'#111111').save(job/'card.png')
            for opacity in (.48, .5, .7):
                with self.subTest(opacity=opacity):
                    plan = dict(root=job, masks='.', n=1, unit=1)
                    shot = dict(mode='scene', actor=[[0,90,0,180]], bg='#000000',
                                finish=self.line, fade=[110,0,0,0],
                                front=[dict(file='card.png',keys=[[0,45,160,90,0,opacity]])])
                    build(plan,shot,0,self.rgb)
                    self.assertEqual(plan.get('fade_loss_frames'), [0])

    def test_no_finish_preserves_source_and_insert(self):
        for mode in ('source','insert'):
            layer, area = build({}, dict(mode=mode, bg='#825028'), 0, self.rgb)
            self.assertIsNone(area)
            self.assertEqual(layer.tobytes(), self.rgb.tobytes())


if __name__ == '__main__':
    unittest.main()
