"""Typeset a separate cover illustration and export a small-screen proof."""
import json
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps
from pathlib import Path
from image_lib import check_text, fields, font_at, font_file, need, path, picture

INK = "#040b13"
WHITE = "#fffcf4"


def read_stills(file):
    file = Path(file).resolve()
    p = json.loads(file.read_text(encoding="utf-8-sig"))
    fields(p, "font covers accent")
    p["root"] = file.parent
    p["face"] = font_file(file.parent, p.get("font"))
    p.setdefault("accent", "#ffe249")
    return p


def rect(spec, size, name):
    need(isinstance(spec, list) and len(spec) == 4
         and all(type(v) in (float, int) and 0 <= v <= 1 for v in spec),
         f"{name} 需要四个 0 到 1 之间的数")
    x, y, w, h = spec
    need(x + w <= 1 and y + h <= 1, f"{name} 超出画布")
    W, H = size
    x0, y0 = round(x*W), round(y*H)
    sw, sh = round((x+w)*W)-x0, round((y+h)*H)-y0
    need(sw >= 2 and sh >= 2, f"{name} 太小")
    return x0, y0, sw, sh


def view(image, size, box, crop, fit):
    """Continue the image into a soft backdrop and feather only the interior edges."""
    W, H = size
    x, y, w, h = rect(box, size, "image_box")
    need(type(crop) in (float, int) and 0 <= crop <= 1, "crop 取 0 到 1")
    need(fit in ("cover", "contain"), "fit 应为 cover 或 contain")
    src = Image.new("RGB", image.size, INK)
    src.paste(image, mask=image.getchannel("A"))
    small = ImageOps.fit(src, (W//8, H//8)).filter(ImageFilter.GaussianBlur(9))
    out = Image.blend(small.resize(size), Image.new("RGB", size, INK), .68)
    if fit == "contain":
        pic = ImageOps.contain(src, (w,h), method=Image.Resampling.LANCZOS)
        out.paste(pic, (x+(w-pic.width)//2,y+(h-pic.height)//2))
        return out
    pic = ImageOps.fit(src, (w,h), method=Image.Resampling.LANCZOS, centering=(.5,crop))
    mask = Image.new("L", (w,h), 255)
    fade = max(1, round(min(w,h)*.09))
    for i in range(fade):
        a = round(255*(i/fade)**.8)
        if x:
            mask.paste(a, (i,0,i+1,h))
        if x+w < W:
            mask.paste(a, (w-i-1,0,w-i,h))
        if y:
            mask.paste(a, (0,i,w,i+1))
        if y+h < H:
            mask.paste(a, (0,h-i-1,w,h-i))
    out.paste(pic, (x,y), mask)
    return out


def fit_line(face, line, width, height, minimum, limit):
    """Find the true ink bounds, including punctuation and bearings."""
    lo, hi = minimum, limit
    best = None
    while lo <= hi:
        size = (lo+hi)//2
        f = font_at(face, size)
        b = f.getbbox(line)
        if b[2]-b[0] <= width and b[3]-b[1] <= height:
            best = (f, b)
            lo = size+1
        else:
            hi = size-1
    need(best, "文字放不下，请缩短、换行或加大 box")
    return best


def poster(p, cfg, size):
    fields(cfg, "image image_box crop box lines label accent align fit")
    lines, label = cfg["lines"], cfg.get("label", "")
    need(isinstance(lines, list) and 1 <= len(lines) <= 3 and isinstance(label, str),
         "主标题 1–3 行，label 为可选短句")
    for t in lines + ([label] if label else []):
        need(isinstance(t, str) and t.strip() and len(t) <= 80 and not any(
            c in t for c in "\n\r\t"), "每项为一行可见短文字")
        check_text(p["face"], t)
    art = picture(path(p["root"], cfg["image"]))
    wide = size[0] > size[1]
    shape = [0,0,.56,1] if wide else [0,0,1,.69]
    out = view(art, size, cfg.get("image_box",shape), cfg.get("crop",.25), cfg.get("fit","cover"))
    area = [.52,.16,.44,.68] if wide else [.052,.59,.896,.31]
    x,y,w,h = rect(cfg.get("box",area),size,"box")
    align = cfg.get("align","left" if wide else "center")
    need(align in ("left","center","right"),"align 应为 left / center / right")
    def start(length):
        return x + {"left":0, "center":(w-length)//2, "right":w-length}[align]
    accent = cfg.get("accent",p["accent"])
    need(isinstance(accent,str) and len(ImageColor.getrgb(accent)) == 3, "只支持 RGB 强调色")
    # Place contrast behind the chosen text area, including when the headline is at the top.
    mask = Image.new("L",size)
    draw = ImageDraw.Draw(mask)
    draw.rectangle((x-52,y-30,x+w+52,y+h+42),fill=193)
    out.paste(INK,(0,0,*size),mask.filter(ImageFilter.GaussianBlur(71)))
    d = ImageDraw.Draw(out)
    label_h = min(94,round(h*.215)) if label else 0
    gap = max(10,round(h*.039))
    line_h = (h-label_h-(len(lines)-1+bool(label))*gap)//len(lines)
    # Short sideways headlines are width-limited. Group ink, not empty text cells.
    layout = [fit_line(p["face"], s, w-8, line_h-9, 48, 280) for s in lines]
    group_h = sum(b[3]-b[1] for _, b in layout) + label_h + gap*(len(lines)-1+bool(label))
    top = y + (h-group_h)//2
    for i,(s,(f,b)) in enumerate(zip(lines,layout)):
        left = start(b[2]-b[0])
        pos = left-b[0],top-b[1]
        d.text(pos,s,font=f,fill=accent if i==len(lines)-1 else WHITE,
               stroke_width=4,stroke_fill=INK)
        top += b[3]-b[1]+gap
    if label:
        f,b = fit_line(p["face"],label,w-56,label_h-18,31,60)
        tw = b[2]-b[0]+54
        left = start(tw)
        d.rounded_rectangle((left,top,left+tw-1,top+label_h-1),radius=9,fill=WHITE)
        d.text((left+27-b[0],top+(label_h-b[3]+b[1])//2-b[1]),label,font=f,fill=INK)
    return out


def proof(covers):
    """Render each image at 160 actual pixels wide, with no zoom or cropping."""
    thumbs = [im.resize((160,round(160*im.height/im.width)), Image.Resampling.LANCZOS)
              for im in covers.values()]
    out = Image.new("RGB",(172*len(thumbs)+12,max(i.height for i in thumbs)+24),"#d9dddf")
    for i, thumb in enumerate(thumbs):
        out.paste(thumb,(12+172*i,12))
    return out
