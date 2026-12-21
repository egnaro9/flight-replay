import sys
from PIL import Image, ImageDraw
tag=sys.argv[1]; names=sys.argv[2].split(','); out=sys.argv[3]
import glob,json
W,H=640,360
fr=json.load(open('/workspace/bh84/frames_ss15.json'))
tm={f['name']:f['t'] for f in fr}
tags=tag.split('+')
sh=Image.new('RGB',(W*(1+len(tags)),H*len(names)))
for i,n in enumerate(names):
    w=Image.open(f'/workspace/bh84/webcast_frames/{n}.png').convert('RGB').resize((W,H)); sh.paste(w,(0,i*H))
    ImageDraw.Draw(sh).text((6,i*H+4),'webcast '+n,fill=(255,255,0))
    for j,tg in enumerate(tags):
        t=round(tm[n],2)
        p=f'/workspace/bh94/shots/{tg}_T{t:+07.1f}.png'
        b=Image.open(p).convert('RGB').resize((W,H)); sh.paste(b,(W*(j+1),i*H))
        ImageDraw.Draw(sh).text((W*(j+1)+6,i*H+4),tg,fill=(255,255,0))
sh.save(out)
