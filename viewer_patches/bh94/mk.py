import sys,json
from PIL import Image, ImageDraw
# usage: mk.py out.png webcastname name1 name2 ...
out=sys.argv[1]; wn=sys.argv[2]; names=sys.argv[3:]
W,H=640,360
cells=[Image.open('/workspace/bh84/webcast_frames/%s.png'%wn).convert('RGB').resize((W,H))]+[Image.open('/workspace/bh94/shots/%s.png'%n).convert('RGB').resize((W,H)) for n in names]
cols=2; rows=(len(cells)+1)//2
s=Image.new('RGB',(W*cols,H*rows))
for i,c in enumerate(cells):
    s.paste(c,((i%cols)*W,(i//cols)*H)); ImageDraw.Draw(s).text(((i%cols)*W+6,(i//cols)*H+4),(wn if i==0 else names[i-1]),fill=(255,255,0))
s.save(out)
