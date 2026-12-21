import sys, os
from PIL import Image, ImageDraw
tag=sys.argv[1]; times=sys.argv[2].split(','); out=sys.argv[3]
W,H=480,270
rows=[]
for t in times:
    tt=float(t)
    wp='/workspace/bh92/webcast/w_T%s.png'%t
    mp='/workspace/bh96/shots/%s_T%+07.1f.png'%(tag,tt)
    cells=[]
    for p,l in ((wp,'webcast T+'+t),(mp,'ours T+'+t)):
        im=Image.open(p).convert('RGB').resize((W,H)) if os.path.exists(p) else Image.new('RGB',(W,H),(60,0,0))
        ImageDraw.Draw(im).text((6,4),l,fill=(255,255,0)); cells.append(im)
    rows.append(cells)
s=Image.new('RGB',(W*2,H*len(rows)))
for i,r in enumerate(rows):
    for j,c in enumerate(r): s.paste(c,(j*W,i*H))
s.save(out)
