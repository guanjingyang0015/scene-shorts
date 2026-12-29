"""Image, glyph and job-path validation shared by video and standalone artwork."""
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageFont, ImageOps

def need(cond, msg):
    if not cond:
        raise ValueError(msg)

def path(root, name):
    """Keep all project input assets within the job directory, including symlinks."""
    need(isinstance(name, str) and name.strip(), "项目路径不能为空")
    p = (root / name).resolve()
    need(not Path(name).is_absolute() and p.is_relative_to(root) and p.is_file(),
         f"只接受项目内存在的相对文件路径 {name}")
    return p

def font_file(root, value):
    if value:
        return str(path(root, value))
    for f in ["msyhbd.ttc", "simhei.ttf", "PingFang.ttc", "NotoSansCJK-Bold.ttc",
              "NotoSansCJK-Regular.ttc", "SourceHanSansSC-Bold.otf", "DejaVuSans-Bold.ttf"]:
        try:
            return ImageFont.truetype(f, 24).path
        except OSError:
            continue
    raise ValueError("请把有授权的字体放到项目下并指定 font")

@lru_cache(maxsize=64)
def font_at(font, size):
    return ImageFont.truetype(font, size)

@lru_cache(maxsize=1024)
def supports(font, char):
    face = font_at(font, 36)
    glyph = face.getmask(char)
    blank = face.getmask(chr(0x10ffff))
    return bool(glyph.getbbox()) and (glyph.size != blank.size or bytes(glyph) != bytes(blank))

def check_text(font, line):
    bad = ''.join(sorted({c for c in line if not c.isspace() and not supports(font,c)}))
    need(not bad, f"请更换字体，检测到缺字 {bad}")

def fields(obj, valid):
    need(isinstance(obj,dict), "期望一个 JSON 对象")
    extra = set(obj) - set(valid.split())
    need(not extra, f"未知字段 {extra}")

@lru_cache(maxsize=12)
def picture(file):
    with Image.open(file) as im:
        return ImageOps.exif_transpose(im).convert('RGBA')
