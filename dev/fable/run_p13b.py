import fable
p = open('prompts/p13b.md').read()
r = fable.call([{"role": "user", "content": p}], "p13b stage assignment, bundle, max q edge", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p13b_raw.md', 'w').write(r); print(len(r))
