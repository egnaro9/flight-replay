import fable
p = open("prompts/p16b.md").read()
r = fable.call([{"role": "user", "content": p}], "p16b anomaly attach fail closed", max_tokens=6000, effort="low", partial_path="fable_out/p16b_partial.md")
open("fable_out/p16b_raw.md", "w").write(r)
print(len(r))
