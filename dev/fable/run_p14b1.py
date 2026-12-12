import fable
p = open('prompts/p14b1.md').read()
r = fable.call([{"role": "user", "content": p}], "p14b1 swap rule and vehicle mutant tests", max_tokens=40000, thinking={"type": "adaptive"}, effort="low", partial_path="fable_out/p14b1_partial.md")
open('fable_out/p14b1_raw.md', 'w').write(r); print(len(r))
