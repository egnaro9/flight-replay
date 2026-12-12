import fable
p = open('prompts/p11d.md').read()
r = fable.call([{"role": "user", "content": p}], "p11d DROP_CLOCK_MISMATCH test", max_tokens=32000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p11d_raw.md', 'w').write(r); print(len(r))
