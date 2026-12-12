import fable
p = open('prompts/p14c.md').read()
r = fable.call([{"role": "user", "content": p}], "p14c timebase repro tests", max_tokens=12000, effort="low", partial_path="fable_out/p14c_partial.md")
open('fable_out/p14c_raw.md', 'w').write(r); print(len(r))
