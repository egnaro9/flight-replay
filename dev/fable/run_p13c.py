import fable
p = open('prompts/p13c.md').read()
r = fable.call([{"role": "user", "content": p}], "p13c layout change continuity", max_tokens=32000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p13c_raw.md', 'w').write(r); print(len(r))
