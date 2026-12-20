import sys,glob
from PIL import Image
tag=sys.argv[1]; names=sys.argv[2].split(','); out=sys.argv[3]; scale=float(sys.argv[4]) if len(sys.argv)>4 else 0.55
fs=[]
for n in names:
    fs+=sorted(glob.glob(f'out/sbs_{tag}_{n}*.png'))
ims=[Image.open(f) for f in fs]
w=int(ims[0].width*scale);h=int(ims[0].height*scale)
sh=Image.new('RGB',(w,h*len(ims)))
for i,im in enumerate(ims): sh.paste(im.resize((w,h)),(0,i*h))
sh.save(out)
