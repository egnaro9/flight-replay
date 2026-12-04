import fable
p=open('prompts/p8_viewer.md').read()
r=fable.call([{"role":"user","content":p}],"p8 viewer",max_tokens=100000,thinking={"type":"adaptive"},effort="medium")
open('fable_out/p8_raw.md','w').write(r); print(len(r))
