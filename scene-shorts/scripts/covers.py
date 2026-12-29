"""Three independent covers from clean video frames or dedicated stills."""
import sys
import argparse
from poster import poster, proof, read_stills
from pathlib import Path
from image_lib import need, fields, check_text, font_at

SIZES={'9x16':(1080,1920),'3x4':(1080,1440),'4x3':(1440,1080)}

def make(p,cap,ratio,cfg):
    from scene_lib import Image, ImageDraw, ImageOps, cv2, np, build, integer
    fields(cfg,'frame lines crop box accent')
    f=cfg['frame']
    lines=cfg['lines']
    need(integer(f) and 0<=f<p['n'],'封面帧越界')
    need(isinstance(lines,list) and 1<=len(lines)<=3 and all(isinstance(t,str)
         and t.strip() and '\n' not in t for t in lines),'封面需 1–3 行标题')
    for t in lines:
        check_text(p['face'],t)
    shot=next(s for s in p['shots'] if s['start']<=f<s['end'])
    cap.set(cv2.CAP_PROP_POS_FRAMES,f)
    ok,raw=cap.read()
    need(ok and abs(cap.get(cv2.CAP_PROP_POS_FRAMES)-1-f)<.5,'封面定位失败')
    rgb=Image.fromarray(cv2.cvtColor(raw,cv2.COLOR_BGR2RGB))
    im,_=build(p,shot,f,rgb)
    W,H=SIZES[ratio]
    crop=cfg.get('crop',.12)
    need(0<=crop<=1,"crop 取 0 到 1")
    if ratio=='4x3':
        # Fit a portrait subject into the right side. Left side shares the same dark gradient.
        w=864
        portion=ImageOps.fit(im,(w,H),method=Image.Resampling.LANCZOS,centering=(.5,crop))
        bg=Image.new('RGB',(W,H),'#0B1121')
        bg.paste(portion,(W-w,0))
        im=bg
        grad=np.linspace(-.75,1,W)
        opacity=np.clip((.32-grad)*3.4,0,1)
        shade=Image.fromarray(np.uint8(255*opacity[None,:])).resize((W,H))
        default=[.052,.18,.435,.64]
    else:
        im=ImageOps.fit(im,(W,H),method=Image.Resampling.LANCZOS,centering=(.5,crop))
        opacity=np.clip((np.linspace(0,1,H)-.40)*3,0,.91)
        shade=Image.fromarray(np.uint8(255*opacity[:,None])).resize((W,H))
        default=[.067,.605,.85,.275]
    im.paste('#0B1121',(0,0,W,H),shade)
    x,y,w,h=cfg.get('box',default)
    need(min(x,y,w,h)>=0 and x+w<=1 and y+h<=1,'检查标题框范围')
    x,y,w,h=round(x*W),round(y*H),round(w*W),round(h*H)
    d=ImageDraw.Draw(im)
    for size in range(min(200,int(h/(len(lines)*1.17))),48,-2):
        font=font_at(p['face'],size)
        boxes=[d.textbbox((0,0),t,font=font,stroke_width=4) for t in lines]
        if all(b[2]-b[0]<w and b[3]-b[1]<h/len(lines) for b in boxes):
            break
    else:
        raise ValueError(f"{ratio} 标题太长，请换行或缩短")
    accent=cfg.get('accent',p['accent'])
    ty=round(y+(h-size*1.17*len(lines))*.5)
    for i,(t,b) in enumerate(zip(lines,boxes)):
        xx=x if ratio=='4x3' else x+(w-(b[2]-b[0]))//2
        yy=ty+round(i*size*1.17)
        d.text((xx-b[0],yy-b[1]),t,font=font,fill=accent if i==len(lines)-1 else 'white',
               stroke_width=4,stroke_fill='#0B1121')
    return im

def run(file,out,*,stills=False,preview=False):
    if stills:
        p=read_stills(file)
    else:
        from scene_lib import read_plan, cv2
        p=read_plan(file)
    need(isinstance(p.get('covers'),dict) and set(p['covers'])==set(SIZES),'请分别设计 9x16、3x4、4x3 三个封面')
    cap=None
    covers={}
    try:
        for k,size in SIZES.items():
            cfg=p['covers'][k]
            need(isinstance(cfg,dict),f'{k} 应为对象')
            if 'image' in cfg:
                covers[k]=poster(p,cfg,size)
            else:
                need(not stills, f'{k} 需要 image，--stills 不读取视频')
                if cap is None:
                    cap=cv2.VideoCapture(str(p['src']))
                covers[k]=make(p,cap,k,cfg)
    finally:
        if cap is not None:
            cap.release()
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    for k,im in covers.items():
        im.save(out/(k+'.jpg'),quality=95,subsampling=0)
    if preview:
        proof(covers).save(out/'preview-160.png')
    print('9x16  3x4  4x3')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan')
    cli.add_argument('out')
    cli.add_argument('--stills',action='store_true',help='只用封面底图，无需母片')
    cli.add_argument('--preview',action='store_true',help='同时输出 160 像素宽缩略图对照')
    a=cli.parse_args()
    try:
        run(a.plan,a.out,stills=a.stills,preview=a.preview)
    except (ValueError,OSError,TypeError,KeyError) as exc:
        sys.exit(f'封面中止 {exc}')
