"""Thin logged wrapper around the Anthropic API. Never logs the key. Hard cap on estimated spend."""
import os, json, time, base64, anthropic
MODEL = "claude-fable-5-2"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api_usage.jsonl")
# Real list price for claude-fable-5-2 (platform.claude.com/docs pricing, checked Dec 4 2026 ET): $8 in, $40 out per MTok.
P_IN, P_OUT = 8.0, 40.0
CAP = 66.0  # phase 1 real spend about $6.9 plus a $60 phase 2 budget
def spent():
    s = 0.0
    if os.path.exists(LOG):
        for l in open(LOG):
            s += json.loads(l)["est_usd"]
    return s
def call(messages, purpose, system=None, max_tokens=8000, images=None, thinking=None, effort=None, partial_path=None):
    if spent() > CAP: raise RuntimeError("API spend cap reached")
    c = anthropic.Anthropic()
    kw = dict(model=MODEL, max_tokens=max_tokens, messages=messages)
    if system: kw["system"] = system
    if thinking is not None: kw["thinking"] = thinking
    if effort: kw["extra_body"] = {"output_config": {"effort": effort}}
    part = partial_path and open(partial_path, "w")
    try:
        with c.messages.stream(**kw) as st:
            for ev in st:
                if part and ev.type == "text":       # keep streamed text if the connection drops
                    part.write(ev.text); part.flush()
            r = st.get_final_message()
    except Exception as e:
        with open(LOG, "a") as f:   # usage is not returned on a dropped stream; record the attempt
            f.write(json.dumps(dict(t=time.strftime("%Y-%m-%d %H:%M:%S"), purpose=purpose + " (FAILED: " + type(e).__name__ + ", usage unknown)", inp=0, out=0, est_usd=0))+"\n")
        raise
    finally:
        if part: part.close()
    u = r.usage
    est = (u.input_tokens*P_IN + u.output_tokens*P_OUT)/1e6
    with open(LOG, "a") as f:
        f.write(json.dumps(dict(t=time.strftime("%Y-%m-%d %H:%M:%S"), purpose=purpose, inp=u.input_tokens, out=u.output_tokens, est_usd=est))+"\n")
    types=[b.type for b in r.content]
    with open(LOG,"a") as f: f.write(json.dumps(dict(note="blocks",types=types,stop=r.stop_reason,est_usd=0))+"\n")
    return "".join(b.text for b in r.content if b.type == "text")
def img_block(path):
    d = base64.b64encode(open(path, "rb").read()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png" if path.endswith("png") else "image/jpeg", "data": d}}
