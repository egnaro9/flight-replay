import fable
p = open("prompts/p18c.md").read()
r = fable.call([{"role": "user", "content": p}], "p18c gate module R*", max_tokens=16000, effort="low", partial_path="fable_out/p18c_partial.md")
open("fable_out/p18c_raw.md", "w").write(r)
print(len(r))
