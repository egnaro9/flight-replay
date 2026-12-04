import fable
p = open("prompts/p16a.md").read()
r = fable.call([{"role": "user", "content": p}], "p16a event coverage rule", max_tokens=8000, effort="low", partial_path="fable_out/p16a_partial.md")
open("fable_out/p16a_raw.md", "w").write(r)
print(len(r))
