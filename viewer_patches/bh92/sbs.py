import sys,glob
from PIL import Image, ImageDraw
tag,dirn,ts,out=sys.argv[1],sys.argv[2],sys.argv[3].split(','),sys.argv[4]
W,H=640,360
sh=Image.new('RGB',(W*2,H*len(ts)))
for i,t in enumerate(ts):
    a=Image.open(f'webcast/w_T{t}.png').convert('RGB').resize((W,H))
    tf=float(t); fn=f'{dirn}/{tag}_T{tf:+07.1f}.png'
    b=Image.open(fn).convert('RGB').resize((W,H))
    sh.paste(a,(0,i*H)); sh.paste(b,(W,i*H))
    ImageDraw.Draw(sh).text((6,i*H+4),f'webcast T+{t}',fill=(255,255,0))
sh.save(out)
