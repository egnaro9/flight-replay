import fable
p = open("prompts/p17b.md").read()
r = fable.call([{"role": "user", "content": p}], "p17b starship stage identity across holes", max_tokens=7000, effort="low", partial_path="fable_out/p17b_partial.md")
open("fable_out/p17b_raw.md", "w").write(r)
print(len(r))
