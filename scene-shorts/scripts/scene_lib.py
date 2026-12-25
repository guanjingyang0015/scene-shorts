"""Shared validation, layout and 2D compositing. Coordinates use a 1080 x 1920 stage."""
import os
import json
import math
import shutil
from pathlib import Path
from functools import lru_cache
import numpy as np
import cv2
from PIL import Image, ImageColor, ImageOps, ImageFont, ImageFilter, ImageDraw

def need(cond, msg):
    if not cond:
        raise ValueError(msg)

def encoder():
    exe = os.environ.get("IMAGEIO_FFMPEG_EXE") or shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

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

def integer(n):
    return type(n) is int

def numbers(items):
    return all(type(n) in (int, float) and math.isfinite(n) for n in items)

def verify_keys(keys, dim, start, end):
    need(isinstance(keys,list) and keys, "缺少 keys")
    last = start-1
    for k in keys:
        need(isinstance(k,list) and len(k)==dim and numbers(k) and integer(k[0])
             and last < k[0] < end and 0 < k[3] <= 4320, f"检查全局关键帧、宽度、维度 {k}")
        if dim == 6:
            need(0 <= k[5] <= 1, "透明度应在 0 到 1 之间")
        last = k[0]

def interp(keys, f):
    a = keys[0]
    if f <= a[0]:
        return a[1:]
    for b in keys[1:]:
        if f <= b[0]:
            t = (f-a[0])/(b[0]-a[0])
            t = t*t*(3-2*t)
            return [x+(y-x)*t for x,y in zip(a[1:],b[1:])]
        a = b
    return a[1:]

def asset(root, name, f):
    return path(root, name.replace("{frame}", f"{f:06d}"))

def read_plan(file):
    file = Path(file).resolve()
    p = json.loads(file.read_text(encoding='utf-8-sig'))
    root = file.parent
    fields(p,'video masks font shots captions accent subtitle_y covers')
    src = path(root, p['video'])
    cap = cv2.VideoCapture(str(src))
    need(cap.isOpened(), "无法解码视频")
    w,h,n = (int(cap.get(k)) for k in [3,4,7])
    rate = cap.get(5)
    cap.release()
    need(w>=180 and w%2==0 and h%2==0 and w*16==h*9 and n>0, "应先预剪为正向 9:16 偶数尺寸 CFR 视频")
    need(0 < rate <= 120 and abs(rate-round(rate)) < 1e-5, "先转整数恒定帧率")
    p.update(root=root,src=src,w=w,h=h,n=n,fps=round(rate),unit=w/1080)
    p['face'] = font_file(root,p.get('font'))
    p.setdefault('accent','#FFDB53')
    ImageColor.getrgb(p['accent'])
    need(180 <= p.get('subtitle_y',1410) <= 1530, '请将字幕放在安全区')
    start = 0
    for s in p['shots']:
        fields(s, 'mode end bg back actor shadow fade front')
        end = s['end']
        mode = s['mode']
        need(integer(end) and start < end <= n and mode in ('scene','source','insert'), f"镜头起止或模式错误 {start} {end}")
        if mode == 'scene':
            verify_keys(s['actor'],4,start,end)
            fade = s.get('fade',[0,0,0,0])
            need(len(fade)==4 and numbers(fade) and min(fade)>=0 and max(fade)<=300,'fade 超界')
            need(0<=s.get('shadow',0.24)<=1,'shadow 超界')
            for f in range(start,end):
                path(root, f"{p['masks']}/{f:06d}.png")
        else:
            need(not any(k in s for k in ('actor','fade','shadow')), '只有 scene 使用 actor、fade、shadow')
        if mode == 'source':
            need(not s.get('back') and 'bg' not in s, '原实拍背景不能放后景图层')
        else:
            bg=s['bg']
            if bg.startswith('#'):
                ImageColor.getrgb(bg)
            else:
                asset(root,bg,start)
        for layer in s.get('back',[])+s.get('front',[]):
            fields(layer, 'file keys in out text color stroke')
            a,b=layer.get('in',start),layer.get('out',end)
            need(integer(a) and integer(b) and start <= a < b <= end,'图层越过镜头')
            verify_keys(layer['keys'],6,a,b)
            need(('file' in layer) != ('text' in layer),'图层必须选择 file 或 text')
            if 'file' in layer:
                need('color' not in layer and 'stroke' not in layer,'文字色只适用于 text')
                asset(root,layer['file'],a)
            else:
                t=layer['text']
                need(isinstance(t,str) and t.strip() and '\n' not in t and len(t)<=40,'单行场景文字限 40 字')
                check_text(p['face'],t)
        s['start'] = start
        start=end
    need(start==n,f"镜头必须覆盖完整视频，共 {n} 帧，收到 {start}")
    last=0
    for c in p['captions']:
        need(isinstance(c,list) and len(c) in (3,4),f'检查字幕 {c}')
        a,b,line=c[:3]
        need(integer(a) and integer(b) and last<=a<b<=n and isinstance(line,str)
             and 1<=len(line.split('\n'))<=2 and all(x.strip() for x in line.split('\n')) and '\r' not in line, f"字幕重叠、越界或超过两行 {c}")
        if len(c)==4:
            need(isinstance(c[3],str) and c[3] in line and '\n' not in c[3],f'字幕关键词不在同一行 {c}')
        check_text(p['face'],line)
        last=b
    return p

@lru_cache(maxsize=12)
def picture(file):
    with Image.open(file) as im:
        return ImageOps.exif_transpose(im).convert('RGBA')

@lru_cache(maxsize=4)
def plate(file, size):
    bg=ImageOps.fit(picture(file),size,method=Image.Resampling.LANCZOS)
    need(bg.getchannel('A').getextrema()[0]==255, "背景应完全不透明")
    return bg.convert('RGB')

def resize(im,w):
    w=max(1,round(w))
    h=max(1,round(im.height*w/im.width))
    need(w*h <= 46_000_000,'图层过大，检查素材宽高与比例')
    return im.resize((w,h),Image.Resampling.BILINEAR)

@lru_cache(maxsize=16)
def lettering(face,text,color,stroke):
    font=font_at(face,160)
    sw=7 if stroke else 0
    a,b,c,d=font.getbbox(text,stroke_width=sw)
    im=Image.new('RGBA',(c-a+4,d-b+4))
    ImageDraw.Draw(im).text((2-a,2-b),text,font=font,fill=color,stroke_width=sw,stroke_fill=stroke)
    return im

def paint(im, obj, f, p, visibility=None):
    if f < obj.get('in',0) or f>=obj.get('out',p['n']):
        return
    x,y,w,ang,opacity=interp(obj['keys'],f)
    r=p['unit']
    art=picture(asset(p['root'],obj['file'],f)) if 'file' in obj else lettering(
        p['face'],obj['text'],obj.get('color','white'),obj.get('stroke'))
    layer=resize(art,w*r)
    if ang:
        layer=layer.rotate(ang,expand=True,resample=Image.Resampling.BICUBIC)
    pos=round(x*r-layer.width/2),round(y*r-layer.height/2)
    alpha=layer.getchannel('A')
    if opacity<1:
        alpha=alpha.point(lambda a: round(a*opacity))
    im.paste(layer,pos,alpha)
    if visibility is not None:
        visibility.paste(0, pos + (pos[0]+alpha.width,pos[1]+alpha.height), alpha)

def actor(im, rgb, mat, pos, r, fade, shadow):
    x,y,w=pos
    subject=resize(rgb,w*r)
    a=np.asarray(mat.resize(subject.size,Image.Resampling.BILINEAR)).astype('float32')
    for k,extent in enumerate(fade):
        if extent:
            d=np.arange(subject.size[k%2],dtype='float32')
            if k>=2:
                d=d[::-1]
            v=np.clip(d/max(1,extent*r),0,1)
            v*=v*(3-2*v)
            a*= v[None,:] if k%2==0 else v[:,None]
    alpha=Image.fromarray(np.uint8(np.clip(a,0,255)))
    left,top=round(x*r-subject.width/2),round(y*r)
    vis=Image.new('L',im.size,0)
    vis.paste(alpha,(left,top))
    if shadow:
        thumb=vis.resize((im.width//4,im.height//4)).filter(ImageFilter.GaussianBlur(6*r))
        soft=thumb.point(lambda a:round(a*shadow)).resize(im.size)
        d,e=round(12*r),round(16*r)
        im.paste((11,17,34),(d,e,d+im.width,e+im.height),soft)
    im.paste(subject,(left,top),alpha)
    return vis

def build(p,s,f,rgb):
    mode=s['mode']
    size=rgb.size
    vis=None
    if mode=='source':
        im=rgb.copy()
    else:
        bg=s['bg']
        im=Image.new('RGB',size,bg) if bg.startswith('#') else plate(asset(p['root'],bg,f),size).copy()
        for obj in s.get('back',[]):
            paint(im,obj,f,p)
        if mode=='scene':
            with Image.open(path(p['root'],f"{p['masks']}/{f:06d}.png")) as m:
                need(m.mode=='L' and m.size==size, f"第 {f} 帧遮罩须与视频等尺寸、8 位灰度")
                need(m.getextrema()[0]<240, f"第 {f} 帧遮罩全白或近乎全白")
                vis=actor(im,rgb,m,interp(s['actor'],f),p['unit'],s.get('fade',[]),s.get('shadow',0.24))
    for obj in s.get('front',[]):
        paint(im,obj,f,p,vis)
    if vis is not None:
        area=cv2.countNonZero(np.uint8(np.asarray(vis)>96))/float(im.width*im.height)
        need(area>=0.01,f"第 {f} 帧人物有效面积低于 1%，请检查遮罩、位置或改为 insert")
        cx,top,width=interp(s['actor'],f)
        foot=round(top*p['unit'])+round(round(width*p['unit'])*16/9)
        if 0<foot<im.height-2 and (np.asarray(vis)[foot-1]>100).sum()>im.width*.04:
            p.setdefault('cut_edges',[]).append(f)
        return im,area
    return im,None
