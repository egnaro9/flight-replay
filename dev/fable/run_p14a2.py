import fable
p = open('prompts/p14a2.md').read()
r = fable.call([{"role": "user", "content": p}], "p14a2 gauge arbitration (diffs only)", max_tokens=20000, effort="low", partial_path="fable_out/p14a2_partial.md")
open('fable_out/p14a2_raw.md', 'w').write(r); print(len(r))
