import fable
p=open('prompts/p9_tests.md').read()
r=fable.call([{"role":"user","content":p}],"p9 tests",max_tokens=90000,thinking={"type":"adaptive"},effort="medium")
open('fable_out/p9_raw.md','w').write(r); print(len(r))
