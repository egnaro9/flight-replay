import fable
p = open('prompts/p14b3.md').read()
r = fable.call([{"role": "user", "content": p}], "p14b3 vehicle mutant tests", max_tokens=6000, effort="low", partial_path="fable_out/p14b3_partial.md")
open('fable_out/p14b3_raw.md', 'w').write(r); print(len(r))
