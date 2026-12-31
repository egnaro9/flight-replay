#!/usr/bin/env python3
"""bh171: verify every NASA report event unit and keep each unit on the same line as its value."""
import argparse, ast, html, json, os, re, sys
from pathlib import Path

sys.path.insert(0, "/workspace/flight-replay-archive/critic_r10_fix")
import apply_r10_fixes as r10

GEN = Path("/workspace/flight-replay-archive/critic_r9_fix/apply_r9_fixes.py")
CSS = ('<style id="bh171-report-units">'
       '@media (min-width:641px){table tbody td:nth-child(3),table thead th:nth-child(3){white-space:nowrap}}'
       '</style>')

def load_gen():
    import importlib.util
    spec=importlib.util.spec_from_file_location("r9_report_generator",GEN)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def patch_generator():
    src=GEN.read_text()
    if "def r11_event_unit" not in src:
        fn=Path("/workspace/flight-replay-archive/critic_r11_fix/event_units.py").read_text()
        src=src.replace("def report_page(fid, d, style):",fn+"\ndef report_page(fid, d, style):",1)
        a=src.index('        _u = e.get("unit") or')
        b=src.index("        ev_rows.append(",a)
        src=src[:a]+'        val_s = r11_event_value(e)\n'+src[b:]
        anchor='    parts.append("</head>\\n<body>\\n<div class=\\"wrap\\">\\n")'
        if anchor in src:
            src=src.replace(anchor,'    parts.append('+repr(CSS)+')\n'+anchor,1)
        else:
            needle="    page = \"\".join(parts)\n"
            assert src.count(needle)==1
            src=src.replace(needle,needle+'    assert page.count("</head>") == 1\n    page = page.replace("</head>", '+repr(CSS+'</head>')+', 1)\n',1)
        ast.parse(src)
        GEN.write_text(src)

    # Keep the Round 10 reapplication script from restoring the old unit logic.
    p=Path(r10.__file__)
    s=p.read_text()
    marker="# bh171: delegate unit formatting to the shared NASA report generator.\n"
    if marker not in s:
        helper=marker+'''def _bh171_generator():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bh171_report_generator", R9_GEN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_bh171_mod = None
def _bh171_units():
    global _bh171_mod
    if _bh171_mod is None:
        _bh171_mod = _bh171_generator()
    return _bh171_mod

'''
        tree=ast.parse(s)
        lines=s.splitlines(keepends=True)
        edits=[]
        for n in tree.body:
            if isinstance(n,ast.FunctionDef) and n.name in ("event_unit","fmt_event_value"):
                edits.append(n)
        assert len(edits)==2
        for i,n in reversed(list(enumerate(edits))):
            body=("def event_unit(e):\n    return _bh171_units().r11_event_unit(e)\n\n\n" if n.name=="event_unit"
                  else "def fmt_event_value(e):\n    return _bh171_units().r11_event_value(e)\n\n\n")
            lines[n.lineno-1:n.end_lineno]=[body]
        s="".join(lines)
        s=s.replace("def event_unit(e):",helper+"def event_unit(e):",1)
        anchor_css=repr(CSS+'</head>')
        needle="        h = open(hp, encoding=\"utf-8\").read()\n"
        assert s.count(needle)==1
        s=s.replace(needle,needle,1)
        needle2="        if h2 != h:\n            open(hp, \"w\", encoding=\"utf-8\").write(h2)"
        assert s.count(needle2)==1
        s=s.replace(needle2,'        if "bh171-report-units" not in h2:\n            h2 = h2.replace("</head>", '+anchor_css+', 1)\n'+needle2,1)
        ast.parse(s)
        p.write_text(s)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--tag",default="20261231h")
    args=ap.parse_args()
    root=Path(args.tree)
    patch_generator()
    gen=load_gen()
    idx=json.loads((root/"data/index.json").read_text())
    api={f["id"] for f in json.loads((root/"api/flights.json").read_text())["flights"]}
    pages=events=values=changed=styled=0
    changes=[]
    for f in idx:
        fid=f["name"]
        d=json.loads((root/"data"/f["file"]).read_text())
        p=root/"flights"/fid/"index.html"
        if fid in api:
            continue
        h=p.read_text()
        original=h
        pages+=1
        tables=list(re.finditer(r"<tbody>(.*?)</tbody>",h,re.S))
        assert len(tables)==1,(fid,len(tables))
        table=tables[0]
        ev=d.get("events") or []
        count=0
        def fix_row(m):
            nonlocal count,events,values,changed
            row=m.group(0)
            e=ev[count]; count+=1; events+=1
            cells=list(re.finditer(r"<td>(.*?)</td>",row,re.S))
            assert len(cells)==5,(fid,row)
            assert html.unescape(cells[0][1])==str(e.get("label") or e.get("key")),(fid,row,e)
            new=gen.r11_event_value(e)
            if new: values+=1
            old=html.unescape(cells[1+1][1])
            if old!=new:
                changed+=1
                changes.append((fid,e.get("label"),old,new))
                c=cells[2]
                row=row[:c.start(1)]+html.escape(new,quote=True)+row[c.end(1):]
            return row
        body=re.sub(r"<tr>.*?</tr>",fix_row,table[1],flags=re.S)
        assert count==len(ev),(fid,count,len(ev))
        h=h[:table.start(1)]+body+h[table.end(1):]
        if "bh171-report-units" not in h:
            assert h.count("</head>")==1
            h=h.replace("</head>",CSS+"</head>",1)
            styled+=1
        if h!=original:
            p.write_text(h)
    print(f"Checked {pages} NASA pages, {events} events, {values} values; changed {changed} values; kept units together by CSS on {styled} pages")
    for c in changes: print(c)
    r10.bump_tag(str(root),args.tag)

if __name__=="__main__":
    main()
