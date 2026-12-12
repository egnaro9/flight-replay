import fable
p = open('prompts/p12a.md').read()
r = fable.call([{"role": "user", "content": p}], "p12a red team round 2 fixes", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p12a_raw.md', 'w').write(r); print(len(r))
