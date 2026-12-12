import fable
p = open("prompts/p16e.md").read()
r = fable.call([{"role": "user", "content": p}], "p16e event coverage regression tests", max_tokens=8000, effort="low", partial_path="fable_out/p16e_partial.md")
open("fable_out/p16e_raw.md", "w").write(r)
print(len(r))
