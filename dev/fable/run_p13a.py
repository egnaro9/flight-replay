import fable
p = open('prompts/p13a.md').read()
r = fable.call([{"role": "user", "content": p}], "p13a global time base", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p13a_raw.md', 'w').write(r); print(len(r))
