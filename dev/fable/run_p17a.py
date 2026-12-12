import fable
p = open("prompts/p17a.md").read()
r = fable.call([{"role": "user", "content": p}], "p17a read-sample event support module", max_tokens=12000, effort="low", partial_path="fable_out/p17a_partial.md")
open("fable_out/p17a_raw.md", "w").write(r)
print(len(r))
