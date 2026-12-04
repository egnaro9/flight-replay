import fable
p = open('prompts/p14a.md').read()
r = fable.call([{"role": "user", "content": p}], "p14a gauge arbitration of short segments", max_tokens=48000, thinking={"type": "adaptive"}, effort="low", partial_path="fable_out/p14a_partial.md")
open('fable_out/p14a_raw.md', 'w').write(r); print(len(r))
