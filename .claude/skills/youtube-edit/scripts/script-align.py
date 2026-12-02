#!/usr/bin/env python3
"""script-align.py: line a written script up with the recording read from it, and plan its livestream B-roll.

The livestream-summary route (SKILL.md "Livestream summary route"): the creator records a script in Tella; the script
carries, in brackets, what is on screen for each scene and where in the livestream that footage is:

  ### Hook (0:00–0:25)
  [Cold open, screen recording: editing the banner in DevTools. Source: 18:55–19:50.]
  Spoken paragraph...
  [Face cam. Cutaways: "hack yourself first" 41:10–41:16, the whiteboard 52:03–52:20.]
  Spoken paragraph...
  [On-screen text: Never trust the client. Source: 23:40–23:52.]

This reads the scenes (### headings; the "## The script" part of a promo-script doc when it has one), splits each into
spoken paragraphs and bracketed cues, matches the spoken words to --transcript (the recording's words, flat or export
time), and writes:
  --out   script-map.json: scenes with their spoken paragraphs [t0, t1, coverage], each cue with its window (from the
          paragraph after it to the next cue or the scene's end) and a plan: footage clips at 1x (no speed change: a
          range longer than its window keeps its first part, a shorter one hands back to the recording), face-cam
          cutaways, on-screen text cards, alternates; plus "unscripted" runs (said but not in the script: retakes,
          false starts, asides: cut candidates for Gate A, read each one).
  --md    SCRIPT-MAP.md, the same for reading, with one broll-conform.py command per clip.
Matching prefers the LAST take of a line said twice (last take wins).

Usage: python3 script-align.py --script script.md --transcript W/transcript.json --out W/script-map.json
         [--md W/SCRIPT-MAP.md] [--stream W/livestream/stream.mp4] [--lead 0.25] [--min-unscripted 3]
"""
import argparse, difflib, json, os, re, sys

ap = argparse.ArgumentParser()
ap.add_argument("--script", required=True)
ap.add_argument("--transcript", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--md")
ap.add_argument("--stream", default="$W/livestream/stream.mp4", help="the downloaded livestream, for the printed commands")
ap.add_argument("--lead", type=float, default=0.25, help="a cutaway cuts in this long before its first word")
ap.add_argument("--min-unscripted", type=int, default=3, help="report unscripted runs of at least this many words")
a = ap.parse_args()

DASH = r"\s*(?:–|—|-|to)\s*"
TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
RANGE = re.compile(r"(%s)%s(%s)" % (TIME, DASH, TIME))


def secs(t):
    p = [int(x) for x in t.split(":")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower().replace("’", "'"))


def ranges(text):
    """'restaurant 4:28–6:45, website 6:45–9:00' -> [{label, t0, t1}]: the label is the words since the last range."""
    out, last = [], 0
    for m in RANGE.finditer(text):
        lab = text[last:m.start()].strip(" ,;:.\"'“”()")
        out.append({"label": lab, "t0": secs(m.group(1)), "t1": secs(m.group(2))})
        last = m.end()
    return out


def parse_cue(body):
    cue = {"text": body}
    head = re.split(r"[.:,]", body, 1)[0].strip().lower()
    cue["kind"] = ("face" if head.startswith("face") else "text" if head.startswith("on-screen text") else
                   "endscreen" if "end screen" in head or "end-screen" in head else "footage")
    parts = re.split(r"\b(Source|Sources|Alternate|Alternates|Cutaways|Deeper-topic teasers)\s*:", body)
    lead = parts[0]
    cue["what"] = re.sub(r"^\s*(On-screen text|Face cam)\s*[:.,]?\s*", "", lead, flags=re.I).strip(" .")
    if not cue["what"]:
        cue["what"] = {"face": "face cam", "endscreen": "end screen"}.get(cue["kind"], lead.strip(" ."))
    cue["source"], cue["alternates"], cue["cutaways"], cue["teasers"] = [], [], [], []
    for key, val in zip(parts[1::2], parts[2::2]):
        k = key.lower()
        bucket = ("source" if k.startswith("source") else "alternates" if k.startswith("alternate") else
                  "cutaways" if k == "cutaways" else "teasers")
        cue[bucket] += ranges(val)
    if cue["kind"] == "text":                # an on-screen card: its Source is where it is said, not footage to show
        cue["said_at"], cue["source"] = cue["source"], []
    return cue


# ---- the script -------------------------------------------------------------------------------------------------------
raw = open(a.script, encoding="utf-8").read()
m = re.search(r"^##\s+The script\s*$", raw, re.M | re.I)
if m:
    nxt = re.search(r"^##\s+\S", raw[m.end():], re.M)
    raw = raw[m.end(): m.end() + nxt.start()] if nxt else raw[m.end():]
blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
scenes, cur = [], None
for b in blocks:
    for line in [b] if not b.startswith("#") else b.split("\n", 1):
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            cur = {"title": line.lstrip("#").strip(), "items": []}
            scenes.append(cur)
            continue
        if cur is None:
            cur = {"title": "", "items": []}
            scenes.append(cur)
        if line.startswith("[") and line.rstrip().endswith("]"):
            cur["items"].append({"cue": parse_cue(line.strip()[1:-1].strip())})
        elif line.lower().startswith("on-screen cues are in brackets"):
            continue
        else:
            cur["items"].append({"say": re.sub(r"[*_`]", "", line)})
scenes = [s for s in scenes if s["items"]]
if not scenes:
    sys.exit("no scenes or spoken text found in %s" % a.script)

# ---- align the spoken words (reversed, so a line said twice matches its LAST take) ----------------------------------
words = json.load(open(a.transcript))
words = words["words"] if isinstance(words, dict) else words
tw = [norm(w["text"]) for w in words]
sw, owner = [], []                            # script words and (scene, item) of each
for si, s in enumerate(scenes):
    for ii, it in enumerate(s["items"]):
        if "say" in it:
            for w in it["say"].split():
                n = norm(w)
                if n:
                    sw.append(n); owner.append((si, ii))
S, T = len(sw), len(tw)
sm = difflib.SequenceMatcher(None, sw[::-1], tw[::-1], autojunk=False)
match = {}                                    # script index -> transcript index
for blk in sm.get_matching_blocks():
    for k in range(blk.size):
        match[S - 1 - (blk.a + k)] = T - 1 - (blk.b + k)

for si, s in enumerate(scenes):
    for ii, it in enumerate(s["items"]):
        if "say" not in it:
            continue
        idx = [j for j, o in enumerate(owner) if o == (si, ii)]
        hit = [match[j] for j in idx if j in match]
        it["words"] = len(idx)
        it["coverage"] = round(len(hit) / float(len(idx)), 2) if idx else 0.0
        if hit:
            it["t0"], it["t1"] = words[min(hit)]["start"], words[max(hit)]["end"]
            it["anchor"] = " ".join(words[k]["text"] for k in sorted(hit)[:3])
    said = [it for it in s["items"] if it.get("t0") is not None]
    s["t0"] = min(it["t0"] for it in said) if said else None
    s["t1"] = max(it["t1"] for it in said) if said else None

used = set(match.values())
unscripted, run = [], []
for k in range(T + 1):
    if k < T and k not in used:
        run.append(k); continue
    if len(run) >= a.min_unscripted:
        unscripted.append({"t0": words[run[0]]["start"], "t1": words[run[-1]]["end"], "text": " ".join(words[q]["text"] for q in run)})
    run = []

# ---- each cue's window and its plan ---------------------------------------------------------------------------------
clips, n = [], 0
for si, s in enumerate(scenes):
    items = s["items"]
    for ii, it in enumerate(items):
        if "cue" not in it:
            continue
        cue = it["cue"]
        # its window: from the first spoken paragraph after it to the first paragraph after the next picture cue
        # (footage, face cam, end screen; an on-screen text card sits on top and ends nothing), else the scene's end
        j_say = next((j for j in range(ii + 1, len(items)) if items[j].get("t0") is not None), None)
        if j_say is None:
            cue["window"] = None; cue["note"] = "no spoken words matched after this cue"; continue
        start, end = items[j_say]["t0"], s["t1"]
        k = next((j for j in range(j_say + 1, len(items)) if "cue" in items[j] and items[j]["cue"]["kind"] != "text"), None)
        if k is not None:
            j2 = next((j for j in range(k + 1, len(items)) if items[j].get("t0") is not None), None)
            end = items[j2]["t0"] if j2 is not None else s["t1"]
        nxt_say = items[j_say]
        cue["window"] = [round(start, 3), round(max(start, end), 3)]
        cue["anchor"] = nxt_say.get("anchor") if nxt_say else None
        plan, t = [], max(0.0, start - a.lead)
        win_end = max(start, end)
        if cue["kind"] == "footage":
            for r in cue["source"]:
                if t >= win_end - 0.5:
                    plan.append({"skip": r, "why": "the window is used up"}); continue
                dur = min(r["t1"] - r["t0"], win_end - t)
                if dur < 1.5:                 # too short to read: the clip before takes the time when its range has it
                    prev = plan[-1] if plan and "id" in plan[-1] else None
                    if prev and prev["range"]["t1"] - prev["media_start"] >= prev["dur"] + dur:
                        prev["dur"] = round(prev["dur"] + dur, 2); prev["out"] = round(prev["out"] + dur, 3); t += dur
                        prev["trimmed"] = prev["range"]["t1"] - prev["media_start"] - prev["dur"] > 0.5
                        plan.append({"skip": r, "why": "%.2f s left, given to %s" % (dur, prev["id"])})
                    else:
                        plan.append({"skip": r, "why": "only %.2f s of words left: too short to read" % dur})
                    continue
                n += 1
                clip = {"id": "ls%d" % n, "src": "broll/ls%d.mp4" % n, "in": round(t, 3), "out": round(t + dur, 3),
                        "media_start": r["t0"], "dur": round(dur, 2), "range": r,
                        "trimmed": (r["t1"] - r["t0"]) - dur > 0.5, "scene": s["title"]}
                plan.append(clip); clips.append(clip); t += dur
            if t < win_end - 0.5 and cue["source"]:
                plan.append({"recording": [round(t, 3), round(win_end, 3)], "why": "the footage is shorter than its words"})
        elif cue["kind"] == "face":
            for r in cue["cutaways"]:
                n += 1
                dur = min(r["t1"] - r["t0"], 4.0)
                clip = {"id": "ls%d" % n, "src": "broll/ls%d.mp4" % n, "in": None, "out": None, "media_start": r["t0"],
                        "dur": round(dur, 2), "range": r, "trimmed": (r["t1"] - r["t0"]) > dur, "scene": s["title"],
                        "place": "on the words that match \"%s\" inside %.2f-%.2f" % (r["label"], start, win_end)}
                plan.append(clip); clips.append(clip)
        cue["plan"] = plan

doc = {"script": os.path.abspath(a.script), "transcript": os.path.abspath(a.transcript), "scenes": scenes,
       "clips": clips, "unscripted": unscripted}
json.dump(doc, open(a.out, "w"), indent=1)

low = [(s["title"], it) for s in scenes for it in s["items"] if "say" in it and it["coverage"] < 0.6]
print("scenes %d, spoken paragraphs %d, footage clips %d, unscripted runs %d, low-coverage paragraphs %d -> %s" % (
    len(scenes), sum(1 for s in scenes for it in s["items"] if "say" in it), len(clips), len(unscripted), len(low), a.out))

if a.md:
    L = ["# Script map", "", "Script: `%s`. Transcript: `%s`. Times are the recording's." % (a.script, a.transcript), ""]
    for s in scenes:
        L.append("## %s  (%s to %s)" % (s["title"] or "(untitled)", "%.2f" % s["t0"] if s["t0"] is not None else "?",
                                         "%.2f" % s["t1"] if s["t1"] is not None else "?"))
        for it in s["items"]:
            if "say" in it:
                flag = "" if it["coverage"] >= 0.6 else "  **LOW: not found in the recording, check it**"
                L.append("- said %s-%s (%d%% of %d words)%s: %s" % (
                    "%.2f" % it["t0"] if it.get("t0") is not None else "?", "%.2f" % it["t1"] if it.get("t1") is not None else "?",
                    it["coverage"] * 100, it["words"], flag, it["say"][:90] + ("..." if len(it["say"]) > 90 else "")))
            else:
                c = it["cue"]
                L.append("- **[%s]** %s, window %s" % (c["kind"], c["what"][:80], c.get("window")))
                for p in c.get("plan", []):
                    if "id" in p:
                        L.append("  - `%s` %s: stream %s + %.2f s%s" % (p["id"], p.get("place") or "%.2f-%.2f" % (p["in"], p["out"]),
                                 p["range"]["t0"], p["dur"], " (TRIMMED: read its sheet, move media_start to the action)" if p["trimmed"] else ""))
                    elif "recording" in p:
                        L.append("  - back to the recording %.2f-%.2f (%s)" % (p["recording"][0], p["recording"][1], p["why"]))
                    else:
                        L.append("  - skipped %s (%s)" % (p["skip"], p["why"]))
                for r in c.get("alternates", []):
                    L.append("  - alternate: %s %d-%d s" % (r["label"], r["t0"], r["t1"]))
        L.append("")
    L += ["## Conform commands", "", "```bash"]
    L += ['python3 "$SK/scripts/broll-conform.py" --in %s --start %s --dur %.2f --out "$W/public/broll/%s.mp4"' % (
        a.stream, c["media_start"], c["dur"], c["id"]) for c in clips]
    L += ["```", "", "## Unscripted (cut candidates: retakes, false starts, asides; keep a deliberate ad-lib)", ""]
    L += ["- %.2f-%.2f: %s" % (u["t0"], u["t1"], u["text"]) for u in unscripted] or ["- none"]
    open(a.md, "w").write("\n".join(L) + "\n")
