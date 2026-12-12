import os,subprocess,sys,tempfile,cv2,numpy as np
f,t0,t1,step,out=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),sys.argv[5]
ims=[]
for t in range(t0,t1,step):
    p=os.path.join(tempfile.gettempdir(), "_s.png")
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(t),"-i",f,"-frames:v","1","-vf","scale=384:-1",p])
    im=cv2.imread(p)
    if im is None: im=np.zeros((216,384,3),np.uint8)
    cv2.putText(im,str(t),(5,20),0,0.6,(0,255,255),2); ims.append(im)
while len(ims)%5: ims.append(np.zeros_like(ims[0]))
rows=[np.hstack(ims[i:i+5]) for i in range(0,len(ims),5)]
cv2.imwrite(out,np.vstack(rows))
