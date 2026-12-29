import os,sys,hashlib,urllib.request,concurrent.futures as cf,json
S=sys.argv[1]
files=[]
for root,d,fs in os.walk(S):
  for f in fs:
    p=os.path.relpath(os.path.join(root,f),S)
    files.append(p)
def get(p):
  url='https://flightreplay.org/'+p
  if p.endswith('index.html'): url=url[:-10]
  elif p=='index.html': url='https://flightreplay.org/'
  req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'})
  try:
    r=urllib.request.urlopen(req,timeout=60); return p,r.status,r.read()
  except urllib.error.HTTPError as e: return p,e.code,b''
  except Exception as e: return p,-1,str(e).encode()
match=[];diff=[];notserved=[];err=[]
with cf.ThreadPoolExecutor(12) as ex:
  for p,st,b in ex.map(get,files):
    loc=open(os.path.join(S,p),'rb').read()
    if st!=200: notserved.append((p,st)); continue
    if b==loc: match.append(p)
    else: diff.append((p,len(loc),len(b)))
print('files',len(files),'match',len(match),'diff',len(diff),'notserved',len(notserved))
print('DIFF',diff)
print('NOTSERVED',notserved)
