import fable
p = open('prompts/p11a.md').read()
r = fable.call([{"role": "user", "content": p}], "p11a timebase pipeline cli maxq", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p11a_raw.md', 'w').write(r); print(len(r))
