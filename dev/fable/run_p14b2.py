import fable
p = open('prompts/p14b2.md').read()
r = fable.call([{"role": "user", "content": p}], "p14b2 max q edges, tiny inputs, time check, bundle index", max_tokens=40000, thinking={"type": "adaptive"}, effort="low", partial_path="fable_out/p14b2_partial.md")
open('fable_out/p14b2_raw.md', 'w').write(r); print(len(r))
