import fable
p = open('prompts/p11c.md').read()
r = fable.call([{"role": "user", "content": p}], "p11c vehicles fix and round 1 tests", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p11c_raw.md', 'w').write(r); print(len(r))
