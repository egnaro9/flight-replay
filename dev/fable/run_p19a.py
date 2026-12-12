import fable
p = open("prompts/p19a.md").read()
r = fable.call([{"role": "user", "content": p}], "p19a stale readings mask", max_tokens=6000, effort="low", partial_path="fable_out/p19a_partial.md")
open("fable_out/p19a_raw.md", "w").write(r)
print(len(r))
