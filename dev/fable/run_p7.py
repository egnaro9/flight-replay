import fable
p=open('prompts/p7_fixes.md').read()
r=fable.call([{"role":"user","content":p}],"p7 physics/vehicle fixes",max_tokens=64000,thinking={"type":"adaptive"},effort="medium")
open('fable_out/p7_raw.md','w').write(r); print(len(r))
