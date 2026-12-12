import fable
p = open("prompts/p16c.md").read()
r = fable.call([{"role": "user", "content": p}], "p16c assess missing events coverage confidence", max_tokens=8000, effort="low", partial_path="fable_out/p16c_partial.md")
open("fable_out/p16c_raw.md", "w").write(r)
print(len(r))
