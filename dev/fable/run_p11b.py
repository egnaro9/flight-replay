import fable
p = open('prompts/p11b.md').read()
r = fable.call([{"role": "user", "content": p}], "p11b validation accuracy holdout broken readers", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p11b_raw.md', 'w').write(r); print(len(r))
