import fable, sys
which=sys.argv[1]
p=open(f'prompts/{which}.md').read()
r=fable.call([{"role":"user","content":p}],which,max_tokens=80000,thinking={"type":"adaptive"},effort="low")
open(f'fable_out/{which}_raw.md','w').write(r); print(len(r))
