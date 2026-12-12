import fable
p=open('prompts/p10_polish.md').read()
content=[fable.img_block(f'tmp/shots/s_{f}.jpg') for f in ['f9b_530','ss15_400','ss15_-3','nrol_200']]+[{"type":"text","text":p}]
r=fable.call([{"role":"user","content":content}],"p10 viewer polish",max_tokens=90000,thinking={"type":"adaptive"},effort="low")
open('fable_out/p10_raw.md','w').write(r); print(len(r))
