"""Offline checks for cover-only projects and the thumbnail proof."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops

import covers
from poster import poster, proof, read_stills, view


class CoverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "job"
        self.root.mkdir()
        self.plan = self.root / "covers.json"
        self.image = self.root / "art.png"
        Image.new("RGB", (240, 320), "#246097").save(self.image)
        self.spec = {"image": "art.png", "lines": ["ONE", "MORE"], "label": "EDIT"}
        data = {"covers": {k: self.spec for k in ("9x16", "3x4", "4x3")}}
        self.plan.write_text(json.dumps(data), encoding="utf8")

    def test_stills_cli(self):
        out = self.root / "output"
        cmd = [sys.executable, "-B", str(Path(covers.__file__).resolve()),
               str(self.plan), str(out), "--stills", "--preview"]
        before = self.image.read_bytes()
        subprocess.run(cmd, cwd=self.root.parent, check=True, stdout=subprocess.PIPE)
        for name, size in [("9x16", (1080, 1920)), ("3x4", (1080, 1440)), ("4x3", (1440, 1080))]:
            with Image.open(out / (name + ".jpg")) as im:
                self.assertEqual(im.size, size)
                im.load()
        with Image.open(out / "preview-160.png") as preview:
            self.assertGreaterEqual(preview.width, 3 * 160)
            preview.verify()
        saved = out / "9x16.jpg"
        saved.write_bytes(b"keep my cover")
        with self.assertRaises(FileExistsError):
            covers.run(self.plan, out, stills=True)
        self.assertEqual(saved.read_bytes(), b"keep my cover")
        self.assertEqual(self.image.read_bytes(), before)

    def test_stills_without_video_dependencies(self):
        cmd = [sys.executable, "-B", "-c",
               "import sys, runpy; sys.modules['cv2']=None; sys.modules['numpy']=None; "
               "sys.argv.pop(0); runpy.run_path(sys.argv[0],run_name='__main__')",
               "covers.py", str(self.plan), str(self.root / "light"), "--stills"]
        subprocess.run(cmd, cwd=Path(covers.__file__).resolve().parent, check=True,
                       stdout=subprocess.PIPE)
        self.assertTrue((self.root / "light" / "9x16.jpg").is_file())

    def test_contain_keeps_opposite_edges(self):
        art = Image.new("RGBA", (200, 100), "white")
        art.paste("red", (0, 0, 20, 100))
        art.paste("blue", (180, 0, 200, 100))
        result = view(art, (200, 300), [0, 0, 1, 1], .5, "contain")
        self.assertEqual(result.getpixel((5, 150)), (255, 0, 0))
        self.assertEqual(result.getpixel((195, 150)), (0, 0, 255))

    def test_thumbnail_scaling(self):
        for size in covers.SIZES.values():
            red = proof({"a": Image.new("RGB", size, "red")})
            blue = proof({"a": Image.new("RGB", size, "blue")})
            x, y, right, bottom = ImageChops.difference(red, blue).getbbox()
            self.assertEqual(right - x, 160)
            self.assertAlmostEqual(bottom - y, 160 * size[1] / size[0], delta=1)

    def test_headline_changes_the_artwork(self):
        p = read_stills(self.plan)
        size = covers.SIZES["3x4"]
        first = poster(p, self.spec, size)
        second = poster(p, dict(self.spec, lines=["TRY", "LESS"]), size)
        self.assertIsNotNone(ImageChops.difference(first, second).getbbox())

    def test_invalid_art_and_layout(self):
        p = read_stills(self.plan)
        (self.root.parent / "outside.png").write_bytes(self.image.read_bytes())
        for bad in ({"image": "../outside.png"}, {"image": str(self.image.resolve())},
                    {"box": [.7, .5, .5, .3]}, {"image_box": [0, 0, 1, 0]},
                    {"crop": -1}, {"fit": "stretch"}, {"lines": []}, {"label": "TWO\nLINES"},
                    {"lines": ["W" * 70]}, {"align": "other"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                poster(p, dict(self.spec, **bad), covers.SIZES["9x16"])


if __name__ == "__main__":
    unittest.main()
