"""Decode the complete result. Check master audio, timeline, subtitles, shot boundaries."""
import argparse
import subprocess
import sys
import re
from scene_lib import (cv2,Image,ImageDraw,Path,json,encoder,np,read_plan,need)
from compose import stamp

def decode(path):
    run=subprocess.run([encoder(),'-hide_banner','-loglevel','error','-xerror','-i',str(path),
                        '-map','0:v:0','-map','0:a:0?','-f','null','-'],stderr=subprocess.PIPE)
    need(run.returncode==0 and not run.stderr.strip(),run.stderr.decode(errors='replace'))

def audio(path):
    # Align the first decoded sample to t=0, making timestamp-only shifts observable.
    cmd=[encoder(),'-v','error','-xerror','-copyts','-i',str(path),'-map','0:a:0',
         '-af','aresample=48000:async=1:first_pts=0','-ac','2','-f','s16le','pipe:1']
    data=subprocess.check_output(cmd)
    return np.frombuffer(data,dtype='<i2')

def report(file,dest,silent):
    p=read_plan(file)
    dest=Path(dest)
    movie=dest/'film.mp4'
    fps=p['fps']
    n=p['n']
    info=json.loads((dest/'timeline.json').read_text(encoding='utf-8'))
    need(info['frames']==n and info['fps']==fps and info['silent_demo']==silent,'时间线或静音模式不符')
    want='\n\n'.join(f"{i}\n{stamp(c[0],fps)} --> {stamp(c[1],fps)}\n{c[2]}" for i,c in enumerate(p['captions'],1))
    need((dest/'captions.srt').read_text(encoding='utf-8-sig').rstrip('\n')==want,'SRT 与计划不符')
    for file in (dest/'qc.json',dest/'contact.jpg'):
        need(not file.exists() and not file.is_symlink(),f"检查文件已存在 {file.name}，请用新的成片目录")
    decode(movie)
    issues=[]
    metrics={}
    if not silent:
        base,got=audio(p['src']),audio(movie)
        need(base.size and np.array_equal(base,got),'输出 PCM 或时间戳和预剪母片不一致')
        need(abs(got.size//2-round(48000*n/fps))<=1024,'音画总时长差超过一帧 AAC')
        peak=np.max(np.abs(got.astype(np.int32)))/32768
        need(peak>0,'静音音轨')
        if peak>.98:
            issues.append("峰值接近满刻度，复查爆音")
        if peak<.06:
            issues.append("人声可能过小，复听")
        metrics.update(pcm_equal=True,peak_dbfs=round(20*np.log10(peak),2),audio_seconds=round(got.size/96000,4))
    cap=cv2.VideoCapture(str(movie))
    need(cap.isOpened() and cap.get(3)==p['w'] and cap.get(4)==p['h']
         and abs(cap.get(5)-fps)<.0001,'成片尺寸或帧率异常')
    # Sample shot boundaries and a uniform selection for a compact review sheet.
    marks={0,n-1}
    for s in p['shots']:
        marks.update((s['start'],s['end']-1,(s['start']+s['end'])//2))
    marks.update(map(int,np.linspace(0,n-1,12)))
    marks=sorted(marks)
    if len(marks)>40:
        marks=[marks[i] for i in np.linspace(0,len(marks)-1,40,dtype=int)]
    sheet=Image.new('RGB',(4*216,((len(marks)+3)//4)*410),'#14171b')
    d=ImageDraw.Draw(sheet)
    flat=[]
    frozen=[]
    prev=None
    count=0
    repeat=0
    while True:
        ok,im=cap.read()
        if not ok:
            break
        if count in marks:
            j=marks.index(count)
            x,y=216*(j%4),410*(j//4)
            a=cv2.resize(im,(216,384),interpolation=cv2.INTER_AREA)
            sheet.paste(Image.fromarray(a[:,:,::-1]),(x,y))
            d.text((x+6,y+388),f"#{count}   {count/fps:.2f} s",fill="white")
        tiny=cv2.cvtColor(cv2.resize(im,(90,160),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        if tiny.std()<2:
            flat.append(count)
        if prev is not None and cv2.absdiff(tiny,prev).mean()<.14:
            repeat+=1
            if repeat==max(1,round(fps*.40)):
                frozen.append(count-repeat)
        else:
            repeat=0
        prev=tiny
        count+=1
    cap.release()
    need(count==n,f'解码帧数异常 {count} != {n}')
    for a,b,line,*_ in p['captions']:
        if (b-a)<.42*fps or len(re.sub(r'\s','',line))*fps/(b-a)>9:
            issues.append(f'字幕可能过快 #{a}')
    if flat or frozen:
        issues.append("检查纯色和近静止区段，排除意外黑场、卡帧")
    if info['small_mask_frames']:
        issues.append('有小面积真人，检查是否还能辨认')
    losses=info.get('fade_loss_frames',[])
    metrics['fade_loss_frames']=losses
    if losses:
        issues.append(f'画框渐隐削弱实心人物，首个待查帧 {losses[0]}。查看发际、肩线和下摆，尝试移位或用实物遮挡')
    if info['cut_edges']:
        issues.append('人物下缘可能悬空，查 timeline.json 的 cut_edges，放大人物或用有动机的前景遮挡')
    metrics['presenter_plan'] = {
        'fraction': info['portrait_ratio'],
        'seconds': info['portrait_seconds'],
        'review': '计划里有真人图层不代表观众能看清。另用 framing.py 核对实际主次与连续近景。'
    }
    metrics.update(decoded_frames=count,shot_starts=[s['start'] for s in p['shots']],
                   flat_frames=flat,still_starts=frozen,review=issues,silent_demo=silent,
                   manual_check="请复听原片和成片、检查动作回应、语义字幕和嘴型，不能由本脚本代验。")
    sheet.save(dest/'contact.jpg',quality=93)
    (dest/'qc.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf8')
    print(f"Decoded {count} frames. Review {len(issues)} flags in qc.json and contact.jpg.")

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan')
    cli.add_argument('out')
    cli.add_argument('--silent-demo',action='store_true')
    a=cli.parse_args()
    try:
        report(a.plan,a.out,a.silent_demo)
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as e:
        sys.exit(f'核验中止 {e}')
