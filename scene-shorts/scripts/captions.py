"""Bring reviewed UTF-8 SRT to the master frame clock. Never guess words across a cut."""
import argparse
import json
import re
import sys
from pathlib import Path

def millis(stamp):
    m=re.fullmatch(r'(\d+):([0-5]\d):([0-5]\d)[,.](\d{3})',stamp.strip())
    if not m:
        raise ValueError(f'时间码错误 {stamp}')
    h,mi,s,ms=map(int,m.groups())
    return (((h*60)+mi)*60+s)*1000+ms

def convert(subs,meta,source=False):
    fps=meta['fps']
    draft=[]
    flags=[]
    drop=[]
    prev=0
    count=0
    for i,block in enumerate(re.split(r'\n\s*\n',subs.strip()),1):
        lines=block.strip().splitlines()
        if lines and lines[0].strip().isdigit():
            lines.pop(0)
        if len(lines)<2 or lines[0].count('-->')!=1:
            raise ValueError(f'不能识别第 {i} 段 SRT')
        a,b=[(millis(t)*fps+500)//1000 for t in lines[0].split('-->')]
        text='\n'.join(lines[1:]).strip()
        if not text or b<=a:
            raise ValueError(f'第 {i} 条为空或不足一帧')
        count+=1
        if source:
            if b>meta['source_frames']:
                raise ValueError(f'第 {i} 条超出原片')
            overlaps=[cut for cut in meta['cuts'] if cut['source'][0]<b and cut['source'][1]>a]
            if not overlaps:
                drop.append(i)
                continue
            cut=overlaps[0]
            x,y=cut['source']
            if len(overlaps)>1 or a<x or b>y:
                flags.append(dict(index=i,reason="跨剪点，请重听并手填保留的文字",source=[a,b],
                                  output=[[max(a,c['source'][0])-c['source'][0]+c['output'][0],
                                           min(b,c['source'][1])-c['source'][0]+c['output'][0]] for c in overlaps],
                                  text=text))
                continue
            offset=cut['output'][0]-x
            a,b=a+offset,b+offset
        if a<prev or b>meta['frames'] or len(lines)>3 or re.search(r'<[^>]*>|\{\\',text):
            flags.append(dict(index=i,reason="重叠、越界、超两行或含样式标记",output=[a,b],text=text))
            continue
        draft.append([a,b,text])
        prev=b
    if not draft and not flags:
        raise ValueError('没有保留的字幕，请检查时间轴')
    return dict(captions=draft,review=flags,dropped=drop,input_count=count)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('srt',type=Path)
    cli.add_argument('cuts',type=Path)
    cli.add_argument('draft',type=Path)
    cli.add_argument('--source',action='store_true',help='输入是剪前时间线，默认剪后母版')
    a=cli.parse_args()
    data=convert(a.srt.read_text(encoding='utf-8-sig'),
                 json.loads(a.cuts.read_text(encoding='utf-8-sig')),a.source)
    with a.draft.open('x',encoding='utf8') as out:
        json.dump(data,out,ensure_ascii=False,indent=2)
        out.write('\n')
    print(f"Mapped {len(data['captions'])} | Review {len(data['review'])} | Dropped {len(data['dropped'])}")
    if data['review']:
        sys.exit(2)

if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError) as e:
        sys.exit(f'字幕转换中止 {e}')
