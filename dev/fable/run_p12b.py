import fable
p = open('prompts/p12b.md').read()
r = fable.call([{"role": "user", "content": p}], "p12b round 2 severity, callouts, tests", max_tokens=64000, thinking={"type": "adaptive"}, effort="low")
open('fable_out/p12b_raw.md', 'w').write(r); print(len(r))
