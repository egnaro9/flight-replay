import fable
p = open('prompts/p14b.md').read()
r = fable.call([{"role": "user", "content": p}], "p14b swap, max q edges, tiny inputs, time check, bundle index, mutant tests", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p14b_raw.md', 'w').write(r); print(len(r))
