"""Generate a silent 4 s calibration job with moving geometry. No external media or network."""
import argparse
import math
import shutil
import subprocess
import sys
from scene_lib import Image,ImageDraw,Path,encoder
from compose import run
from audit import report
from covers import run as make_covers

def props(folder):
    dark='#182D48'
    paper='#FFF2D6'
    coral='#F27354'
    bg=Image.new('RGB',(1080,1920),'#164850')
    d=ImageDraw.Draw(bg)
    for x in range(-1600,1400,80):
        d.line((x,0,x+1750,1920),fill='#23565B',width=3)
    d.ellipse((60,90,1080,1110),fill='#F4BC55',outline=paper,width=10)
    for x in range(95,1040,44):
        d.ellipse((x,1652,x+14,1666),fill='#6A9C99')
    bg.save(folder/'studio.png')
    obj=Image.new('RGBA',(580,744))
    d=ImageDraw.Draw(obj)
    d.rounded_rectangle((9,11,566,724),56,fill=dark)
    d.rounded_rectangle((9,11,566,694),56,fill=paper,outline=dark,width=15)
    d.rounded_rectangle((67,70,508,278),25,fill=coral)
    for y in range(340,610,62):
        d.rounded_rectangle((67,y,468 if y<554 else 302,y+24),12,fill=dark)
    obj.save(folder/'sheet.png')
    obj=Image.new('RGBA',(410,410))
    d=ImageDraw.Draw(obj)
    d.ellipse((10,10,400,400),fill='#097A67',outline=paper,width=18)
    d.line((88,196,166,274,315,125),fill=paper,width=37,joint='curve')
    obj.save(folder/'tick.png')
    obj=Image.new('RGBA',(840,390))
    d=ImageDraw.Draw(obj)
    d.rounded_rectangle((8,8,830,380),35,fill=coral,outline=dark,width=16)
    d.polygon((16,35,420,280,825,35,802,16,38,16),fill='#F8AD83')
    d.line((16,35,420,280,825,35),fill=dark,width=14,joint='curve')
    d.ellipse((361,189,479,307),fill=paper,outline=dark,width=14)
    obj.save(folder/'envelope.png')

def fixture(folder):
    w,h=360,640
    cmd=[encoder(),'-v','error','-n','-f','rawvideo','-pixel_format','rgb24','-video_size',
         f'{w}x{h}','-framerate','25','-i','pipe:0','-an','-c:v','libx264','-pix_fmt',
         'yuv420p','-crf','12',str(folder/'master.mp4')]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for i in range(100):
            # Abstract crop marker with a moving aperture, never presented as real footage.
            im=Image.new('RGB',(w,h),'#00FF00')
            d=ImageDraw.Draw(im)
            x=180+round(7*math.sin(i*.11))
            y=227+round(6*math.cos(i*.15))
            d.rounded_rectangle((x-101,y-115,x+101,y+230),70,fill='#243659',outline='#10182D',width=6)
            d.ellipse((x-81,y-94,x+81,y+68),fill='#FEF3D9')
            t=max(-34,min(34,round(-34+(i if i<75 else 45)*2)))
            d.ellipse((x+t-41,y-54,x+t+41,y+28),fill='#162337')
            d.ellipse((x+t-20,y-40,x+t-4,y-24),fill='white')
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise ValueError("FFmpeg 测试视频生成失败")

def demo(folder,zh=False):
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    here=Path(__file__).resolve().parent
    plan=folder/'plan.json'
    shutil.copyfile(here.parent/'assets'/('plan-zh.json' if zh else 'plan.json'),plan)
    props(folder)
    fixture(folder)
    subprocess.run([sys.executable,'-B',str(here/'matte.py'),str(folder/'master.mp4'),
                    str(folder/'masks'),'--green'],check=True)
    run(plan,folder/'render',True)
    report(plan,folder/'render',True)
    make_covers(plan,folder/'covers',preview=True)
    print('PASS | silent calibration, 100 frames |',folder)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--zh',action='store_true',help='Chinese typesetting and contact animation')
    args=parser.parse_args()
    demo(args.out,args.zh)
