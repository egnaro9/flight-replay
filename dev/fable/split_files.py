"""Write '=== FILE: path ===' + fenced blocks from a Fable response to disk (director glue)."""
import re, sys, os
txt = open(sys.argv[1]).read()
for m in re.finditer(r"=== FILE: (\S+) ===\s*\n```[a-zA-Z]*\n(.*?)\n```", txt, re.S):
    path, body = m.group(1), m.group(2)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w").write(body + "\n"); print("wrote", path, body.count("\n") + 1, "lines")
print(txt[txt.rfind("```") + 3:])
