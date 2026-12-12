import fable
p = open('prompts/p14d.md').read()
r = fable.call([{"role": "user", "content": p}], "p14d timebase mutant tests", max_tokens=12000, effort="low", partial_path="fable_out/p14d_partial.md")
open('fable_out/p14d_raw.md', 'w').write(r); print(len(r))
