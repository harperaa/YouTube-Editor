"""script-align.py: the livestream-summary route's key. A promo script (scenes, bracketed cues with livestream source
times) is matched to the recording's words: every paragraph gets its time, the LAST take of a line said twice wins,
unscripted words are listed as cut candidates, and each footage cue becomes clips at 1x inside its window."""
import os, unittest
from .helpers import run, scratch, write, load, read

SCRIPT = """# Night School Session 1: 5-Minute Promo Script

## At a glance

About 40 spoken words.

## The script

On-screen cues are in brackets. Everything else is spoken.

### Hook (0:00–0:25)

[Cold open, screen recording: editing the banner in DevTools. Source: 18:55–19:50.]

Anyone can change the price on a website in ten seconds.

[On-screen text: Never trust the client. Source: 23:40–23:52.]

So never trust the client with a security decision.

### Lesson 1: Hack yourself first (0:25–0:55)

[Face cam. Cutaways: "hack yourself first" 41:10–41:16, the whiteboard 52:03–52:20.]

I always tell my students to hack yourself first before anyone else does.

[Screen recording: two demos. Source: restaurant 4:28–4:31, website 6:45–9:00. Alternate: Bank of America edit, 34:53–35:09.]

Here is a restaurant site and then a website with the same bug, and both of them trusted the browser to set the price.

## Production notes

- 18:55–19:50: cold open (Hook)
"""


def words(text, t0=0.0, step=0.3):
    out = []
    for w in text.split():
        out.append({"text": w, "start": round(t0, 3), "end": round(t0 + step * 0.8, 3)})
        t0 += step
    return out, t0


class ScriptAlign(unittest.TestCase):
    def setUp(self):
        d = scratch(self)
        self.d = d
        ws, t = [], 0.5
        for chunk in ["Anyone can change the price on a website",          # a false start, then the full take
                      "um wait let me start over",                          # an aside: unscripted
                      "Anyone can change the price on a website in ten seconds.",
                      "So never trust the client with a security decision.",
                      "I always tell my students to hack yourself first before anyone else does.",
                      "Here is a restaurant site and then a website with the same bug, and both of them trusted the browser to set the price."]:
            w, t = words(chunk, t)
            ws += w
            t += 0.6
        self.tr = write(os.path.join(d, "transcript.json"), {"words": ws})
        self.sc = write(os.path.join(d, "script.md"), SCRIPT)
        self.out = os.path.join(d, "script-map.json")
        self.md = os.path.join(d, "SCRIPT-MAP.md")
        r = run("script-align.py", "--script", self.sc, "--transcript", self.tr, "--out", self.out, "--md", self.md,
                "--stream", "stream.mp4")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.m = load(self.out)
        self.ws = ws

    def test_scenes_and_cues_parsed(self):
        sc = self.m["scenes"]
        self.assertEqual([s["title"] for s in sc], ["Hook (0:00–0:25)", "Lesson 1: Hack yourself first (0:25–0:55)"])
        cues = [it["cue"] for s in sc for it in s["items"] if "cue" in it]
        self.assertEqual([c["kind"] for c in cues], ["footage", "text", "face", "footage"])
        self.assertEqual(cues[0]["source"], [{"label": "", "t0": 1135, "t1": 1190}])
        self.assertEqual(cues[1]["source"], [])                              # a text card's Source is where it is said
        self.assertEqual(cues[1]["what"], "Never trust the client")
        self.assertEqual([r["label"] for r in cues[2]["cutaways"]], ["hack yourself first", "the whiteboard"])
        self.assertEqual([(r["label"], r["t0"], r["t1"]) for r in cues[3]["source"]], [("restaurant", 268, 271), ("website", 405, 540)])
        self.assertEqual(cues[3]["alternates"][0]["t0"], 2093)
        said = [it for s in sc for it in s["items"] if "say" in it]
        self.assertEqual(len(said), 4)                                       # headings, notes and the cue line are not speech
        self.assertTrue(all(it["coverage"] == 1.0 for it in said))

    def test_last_take_wins_and_asides_listed(self):
        first = self.m["scenes"][0]["items"][1]
        full_take = [w for w in self.ws if w["text"] == "Anyone"][1]
        self.assertEqual(first["t0"], full_take["start"])                    # the full take, not the false start
        texts = [u["text"] for u in self.m["unscripted"]]
        self.assertEqual(texts, ["Anyone can change the price on a website um wait let me start over"])   # one run to cut

    def test_footage_at_1x_inside_its_window(self):
        hook = self.m["scenes"][0]["items"][0]["cue"]
        w0, w1 = hook["window"]
        self.assertEqual(w0, self.m["scenes"][0]["items"][1]["t0"])
        self.assertEqual(w1, self.m["scenes"][0]["t1"])                     # the text card on top ends nothing
        c = hook["plan"][0]
        self.assertAlmostEqual(c["in"], w0 - 0.25, places=3)
        self.assertAlmostEqual(c["out"] - c["in"], c["dur"], places=2)       # 1x: footage length = screen time
        self.assertTrue(c["trimmed"])                                       # 55 s of stream for a few seconds of words
        two = self.m["scenes"][1]["items"][2]["cue"]["plan"]
        self.assertEqual([p["media_start"] for p in two if "id" in p], [268, 405])
        self.assertEqual(two[0]["dur"], 3)                                  # the short range plays whole
        self.assertAlmostEqual(two[1]["in"], two[0]["out"], places=3)      # the next range follows it

    def test_too_short_remainder_not_a_flash(self):
        sc = SCRIPT.replace("restaurant 4:28–4:31, website 6:45–9:00", "restaurant 4:28–4:36, website 6:45–9:00")
        p = write(os.path.join(self.d, "s2.md"), sc.replace(", and both of them trusted the browser to set the price", ""))
        out = os.path.join(self.d, "m2.json")
        r = run("script-align.py", "--script", p, "--transcript", self.tr, "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        plan = load(out)["scenes"][1]["items"][2]["cue"]["plan"]
        clips = [x for x in plan if "id" in x]
        self.assertTrue(all(c["dur"] >= 1.5 for c in clips), plan)
        self.assertTrue(any("skip" in x for x in plan), plan)

    def test_face_cutaways_and_commands(self):
        face = self.m["scenes"][1]["items"][0]["cue"]["plan"]
        self.assertEqual([p["media_start"] for p in face], [2470, 3123])
        self.assertLessEqual(face[1]["dur"], 4.0)
        md = read(self.md)
        self.assertIn('broll-conform.py" --in stream.mp4 --start 1135 --dur', md)
        self.assertIn("TRIMMED", md)
        self.assertEqual(len(self.m["clips"]), 5)
        self.assertEqual(len({c["id"] for c in self.m["clips"]}), 5)        # unique ids: they become beat ids

    def test_no_script_text_fails(self):
        empty = write(os.path.join(self.d, "empty.md"), "\n\n")
        r = run("script-align.py", "--script", empty, "--transcript", self.tr, "--out", os.path.join(self.d, "x.json"))
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
