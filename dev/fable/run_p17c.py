import fable
p = open("prompts/p17c.md").read()
r = fable.call([{"role": "user", "content": p}], "p17c anomaly modelled band seconds not assessed", max_tokens=4000, effort="low", partial_path="fable_out/p17c_partial.md")
open("fable_out/p17c_raw.md", "w").write(r)
print(len(r))
