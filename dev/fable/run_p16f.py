import fable
p = open("prompts/p16f.md").read()
r = fable.call([{"role": "user", "content": p}], "p16f viewer anomaly status", max_tokens=7000, effort="low", partial_path="fable_out/p16f_partial.md")
open("fable_out/p16f_raw.md", "w").write(r)
print(len(r))
