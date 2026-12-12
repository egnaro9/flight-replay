import fable
p = open("prompts/p18a.md").read()
r = fable.call([{"role": "user", "content": p}], "p18a detector walkers without fallback", max_tokens=12000, effort="low", partial_path="fable_out/p18a_partial.md")
open("fable_out/p18a_raw.md", "w").write(r)
print(len(r))
