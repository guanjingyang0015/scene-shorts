"""Render a project in a fresh directory. Copy the master AAC track unchanged."""
import argparse
import subprocess
import sys
from scene_lib import (Image,ImageDraw,Path,cv2,build,read_plan,font_at,need,encoder,json)

def stamp(f, fps):
    t = round(f*1000/fps)
    return f"{t//3600000:02d}:{t//60000%60:02d}:{t//1000%60:02d},{t%1000:03d}"

def subtitle(p, c):
    r=p['unit']
    lines=c[2].split('\n')
    word=c[3] if len(c)>3 else ''
    for px in range(round(68*r),round(44*r)-1,-1):
        font=font_at(p['face'],px)
        if max(font.getlength(line) for line in lines)<=850*r:
            break
    else:
        raise ValueError(f"字幕超出安全宽度，断成两行或分句 {c}")
    sw=max(1,round(px*.085))
    step=round(px*1.33)
    surf=Image.new('RGBA',(p['w'],step*(len(lines)+1)))
    d=ImageDraw.Draw(surf)
    for j,line in enumerate(lines):
        x=round(510*r-font.getlength(line)/2)
        y=step*(j+1)
        a=line.find(word) if word else -1
        pieces=[(line,'white')] if a<0 else [(line[:a],'white'),(word,p['accent']),(line[a+len(word):],'white')]
        for text,color in pieces:
            if text:
                d.text((x,y),text,font=font,fill=color,stroke_width=sw,
                       stroke_fill='#0B111D',anchor='lm')
                x+=font.getlength(text)
    return surf,round(p.get('subtitle_y',1410)*r-surf.height/2)

def frames(p,proc):
    cap=cv2.VideoCapture(str(p['src']))
    j=0
    small=[]
    n=0
    caps={c[0]:c for c in p['captions']}
    label=None
    try:
        for f in range(p['n']):
            ok,raw=cap.read()
            need(ok,f'原片提前结束于第 {f} 帧')
            if f>=p['shots'][j]['end']:
                j+=1
            s=p['shots'][j]
            im,area=build(p,s,f,Image.fromarray(cv2.cvtColor(raw,cv2.COLOR_BGR2RGB)))
            if area is not None and area<.06:
                small.append(f)
            if s['mode']!='insert':
                n+=1
            if f in caps:
                label,y=subtitle(p,caps[f])
                stop=caps[f][1]
            if label is not None and f<stop:
                im.paste(label,(0,y),label)
            proc.stdin.write(im.tobytes())
        need(not cap.read()[0],"视频元数据帧数与实际不一致")
    finally:
        cap.release()
    return n,small

def run(file,out,silent=False):
    p=read_plan(file)
    out=Path(out)
    need(p['captions'] or silent,"未提供实录字幕")
    for c in p['captions']:
        subtitle(p,c)
    out.mkdir(parents=True,exist_ok=False)
    fps=p['fps']
    cmd=[encoder(),'-hide_banner','-loglevel','error','-nostdin','-n','-f','rawvideo',
         '-video_size',f"{p['w']}x{p['h']}",'-pixel_format','rgb24','-framerate',str(fps),'-i','pipe:0',
         '-i',str(p['src']),'-map','0:v:0']
    cmd+=['-an'] if silent else ['-map','1:a:0','-c:a','copy']
    tmp=out/'render.partial.mp4'
    cmd+=['-map_metadata','-1','-c:v','libx264','-preset','fast','-threads','4','-crf','16',
          '-pix_fmt','yuv420p','-movflags','+faststart',str(tmp)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        try:
            n,small=frames(p,proc)
            proc.stdin.close()
            need(proc.wait()==0,"编码失败，检查 AAC 音轨和 FFmpeg")
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            raise
    info=dict(frames=p['n'],fps=fps,seconds=p['n']/fps,portrait_planned=n,portrait_seconds=n/fps,
              portrait_ratio=round(n/p['n'],4),small_mask_frames=small,
              insert_ranges=[[s['start'],s['end']] for s in p['shots'] if s['mode']=='insert'],
              cut_edges=p.get('cut_edges',[]),fade_loss_frames=p.get('fade_loss_frames',[]),silent_demo=silent,review="计划时长仅按镜头和遮罩计算，请复核表情、完整轮廓、实际可见性和原声。")
    (out/'timeline.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    subs='\n\n'.join(f"{i}\n{stamp(c[0],fps)} --> {stamp(c[1],fps)}\n{c[2]}" for i,c in enumerate(p['captions'],1))
    (out/'captions.srt').write_text(subs+'\n',encoding='utf-8-sig')
    (out/'transcript.txt').write_text(''.join(c[2].replace('\n','')+'\n' for c in p['captions']),
                                     encoding='utf-8-sig')
    tmp.rename(out/'film.mp4')
    print(f"Rendered {p['n']} frames. Planned presenter {n}/{p['n']}. Small masks {len(small)}.")

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("out")
    parser.add_argument("--silent-demo",action="store_true",help="Only for intentionally silent fixtures")
    args=parser.parse_args()
    try:
        run(args.plan,args.out,args.silent_demo)
    except (ValueError,KeyError,OSError,TypeError) as exc:
        sys.exit(f'合成中止 {exc}')
