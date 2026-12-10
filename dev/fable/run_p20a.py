import fable
p = open("prompts/p20a.md").read()
r = fable.call([{"role": "user", "content": p}], "p20a implausible stillness mask (F1, F2)", max_tokens=8000, effort="low", partial_path="fable_out/p20a_partial.md")
open("fable_out/p20a_raw.md", "w").write(r)
print(len(r))
