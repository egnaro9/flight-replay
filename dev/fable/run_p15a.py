import fable
p = open("prompts/p15a.md").read()
r = fable.call([{"role": "user", "content": p}], "p15a anomaly module", max_tokens=12000, effort="low", partial_path="fable_out/p15a_partial.md")
open("fable_out/p15a_raw.md", "w").write(r)
print(len(r))
