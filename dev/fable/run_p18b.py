import fable
p = open("prompts/p18b.md").read()
r = fable.call([{"role": "user", "content": p}], "p18b stage identity plausibility and continuity", max_tokens=16000, effort="low", partial_path="fable_out/p18b_partial.md")
open("fable_out/p18b_raw.md", "w").write(r)
print(len(r))
