import fable
p = open("prompts/p16d.md").read()
r = fable.call([{"role": "user", "content": p}], "p16d anomaly behaviour tests", max_tokens=9000, effort="low", partial_path="fable_out/p16d_partial.md")
open("fable_out/p16d_raw.md", "w").write(r)
print(len(r))
