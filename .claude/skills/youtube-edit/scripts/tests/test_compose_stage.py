"""compose.py, the stage scene (formats/stage.py): every element kind builds, lands on its own time, stays seek-safe, and
each on-screen event gets one sound: an <audio> tag in the page and a line in public/sfx-cues.json (overlay-patches mixes
those into a Tella export). Unknown kinds fail loudly."""
import os, re, struct, unittest, wave
from .helpers import run, scratch, write, read, load

KINDS = ["window", "rows", "cards", "toggle", "checks", "grid", "count", "big", "keys", "timeline", "vs", "type", "text",
         "pill", "tweet", "page", "bars", "logo", "icon", "wire", "chat", "progress"]

STAGE = {"type": "stage", "id": "sg", "in": 2.0, "out": 30.0, "anchor": "-", "src": "The record station", "domain": "tella.tv",
         "cam": [[1.08, -40, 20, 20.0, 2.0]],
         "els": [
             {"k": "window", "id": "win", "app": "claude-code", "x": 560, "y": 180, "w": 800, "h": 560, "at": 2.4,
              "badge": {"text": "Tella connected", "at": 3.0}},
             {"k": "rows", "id": "rw", "x": 100, "y": 100, "skel": 4, "show": 3.2, "numbered": True,
              "items": [{"text": "Hook", "at": 3.6}, {"text": "Body", "at": 4.0, "sub": "the lesson", "value": "$1,250"}]},
             {"k": "cards", "id": "cd", "x": 200, "y": 600, "show": 4.2, "items": [{"title": "Record", "at": 4.5}, {"title": "Edit", "at": 5.0}]},
             {"k": "toggle", "id": "tg", "x": 500, "y": 300, "label": "Auto edit", "sub": "on save", "sub_at": 5.5, "at": 5.2, "on": 5.8, "hl": 5.9},
             {"k": "checks", "id": "ck", "x": 300, "y": 800, "n": 5, "at": 6.0, "from": 6.2, "every": 0.09, "count": 5},
             {"k": "grid", "id": "gd", "x": 200, "y": 200, "cols": 4, "rows": 2, "label": "Script {n}", "at": 7.0,
              "scan": [7.4, 0.8], "pick": [[2, 8.4], [5, 8.4]], "values": {"2": "$900"}},
             {"k": "count", "id": "ct", "x": 500, "y": 400, "from": 0, "to": 30, "suffix": " min", "of": "of 40", "at": 9.0, "dur": 1.0},
             {"k": "big", "id": "bg", "x": 500, "y": 400, "text": "10x", "sub": "for a short video", "sub_em": [2], "at": 10.5},
             {"k": "keys", "id": "ky", "x": 500, "y": 500, "keys": ["Ctrl", "O"], "at": 11.0},
             {"k": "timeline", "id": "tl", "x": 200, "y": 700, "end": "Today", "at": 12.0,
              "nodes": [{"pos": 0.3, "label": "2023", "at": 12.4, "pill": "Launch"}, {"pos": 0.8, "label": "2025", "at": 13.0}]},
             {"k": "vs", "id": "vs", "x": 400, "y": 300, "left": {"title": "Old"}, "right": {"title": "New"}, "at": 13.5, "right_at": 14.0},
             {"k": "type", "id": "ty", "x": 300, "y": 900, "text": "claude edit my-video", "at": 14.5, "hl": 15.6},
             {"k": "text", "id": "tx", "x": 160, "y": 920, "text": "for a 10 to 15 minute video", "em": [2, 3, 4], "at": 16.0},
             {"k": "pill", "id": "pl", "x": 1500, "y": 60, "text": "MCP", "at": 16.2, "lit": True},
             {"k": "tweet", "id": "tw", "x": 400, "y": 200, "name": "Anthropic", "handle": "@AnthropicAI",
              "text": "Claude can now edit your videos.", "at": 17.0, "marks": [["edit your videos", 17.5, 18.1]]},
             {"k": "page", "id": "pg", "x": 300, "y": 120, "kicker": "DOCS", "title": "Tella MCP", "byline": "tella.tv",
              "paras": ["Connect Tella to Claude through the MCP server."], "at": 18.5,
              "marks": [["through the MCP server", 19.0, 19.8]], "scroll": [[120, 20.0, 0.6]]},
             {"k": "bars", "id": "br", "x": 300, "y": 300, "data": [["Mon", 3], ["Tue", 7, "peak"]], "at": 21.0, "hl": [[1, 21.6]]},
             {"k": "logo", "id": "lg", "x": 100, "y": 100, "src": "img/tella.png", "label": "Tella", "at": 22.0},
             {"k": "icon", "id": "ic", "x": 900, "y": 400, "name": "claude", "label": "AI", "at": 22.5},
             {"k": "wire", "id": "wr", "pts": [[100, 100], [400, 100]], "at": 23.0, "run": 23.5, "run_sfx": True},
             {"k": "chat", "id": "cht", "x": 600, "y": 300, "msgs": [{"who": "user", "text": "Edit my latest video", "at": 24.0},
                                                                       {"who": "ai", "text": "Editing it now", "at": 25.0}]},
             {"k": "progress", "id": "pr", "x": 600, "y": 700, "label": "Editing", "at": 25.5, "steps": [[0.4, 25.8], [1.0, 26.6]],
              "out": 28.0, "dim": 27.0, "glow": 26.8, "moves": [[20, 0, 27.2, 0.4]]}]}


def _wav(path, secs=0.1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes(struct.pack("<h", 0) * int(48000 * secs))


class ComposeStage(unittest.TestCase):
    def build(self, beats, sounds=True):
        d = scratch(self)
        args = []
        if sounds:
            sh = os.path.join(d, "shared")
            for n in ("whoosh", "pop", "tick", "select", "toggle", "key", "scan", "thock", "count", "swoosh-out"):
                _wav(os.path.join(sh, "sfx", "ui-%s.wav" % n), 0.3 if n == "whoosh" else 0.1)
            write(os.path.join(sh, "sfx", "typing.mp3"), "x")
            args = ["--shared", sh]
        sp = write(os.path.join(d, "storyboard.json"), {"id": "t", "duration": 32.0, "beats": beats})
        r = run("compose.py", "--spec", sp, "--out", os.path.join(d, "public"), *args)
        pub = os.path.join(d, "public")
        page = read(os.path.join(pub, "index.html")) if r.returncode == 0 else ""
        cues = load(os.path.join(pub, "sfx-cues.json")) if r.returncode == 0 else []
        return r, page, cues

    def test_kind_list_is_complete(self):
        self.assertEqual(sorted({e["k"] for e in STAGE["els"]}), sorted(KINDS))

    def test_every_kind_builds_on_its_time(self):
        r, page, _ = self.build([STAGE])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(".stg", page)                                       # the CSS goes in once a stage is present
        for e in STAGE["els"]:
            self.assertIn('id="sg-%s"' % e["id"], page)
        for needle in ('id="sg-src"', 'id="sg-cam"', 'id="sg-win-bd"', 'id="sg-rw-r3"', 'id="sg-rw-r1-f"', 'id="sg-cd-c1-gl"',
                       'id="sg-ck-k4"', 'id="sg-gd-sc"', 'id="sg-gd-v2"', 'id="sg-ct-n"', 'id="sg-ky-k1"', 'id="sg-tl-q0"',
                       'id="sg-vs-b"', 'id="sg-ty-hl"', 'id="sg-tx-w4"', 'id="sg-tw-m0-0"', 'id="sg-pg-sc"', 'id="sg-br-b1"',
                       'id="sg-wr-r"', 'id="sg-cht-m1"', 'id="sg-pr-f"', 'class="spark"'):
            self.assertIn(needle, page)
        self.assertRegex(page, r"tl\.fromTo\('#sg-win', \{ opacity: 0.*2\.400\)")       # the window lands on its word
        self.assertRegex(page, r"tl\.fromTo\('#sg-rw-r1-f'.*4\.050\)")                   # the row fills as it is said
        self.assertRegex(page, r"tl\.fromTo\('#sg-cam', \{ opacity: 0.*2\.000\)")        # the scene cuts in at its in
        self.assertRegex(page, r"tl\.to\('#sg-cam', \{ opacity: 0.*29\.720\)")           # and blurs out before its out

    def test_seek_safety(self):
        r, page, _ = self.build([STAGE])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotRegex(page, r"className\s*:")                        # GSAP 3 has no className tween: attr only
        self.assertIn("attr: { class: 'mk on' }", page)
        self.assertIn("s.slice(0, Math.floor(p.n))", page)                 # typing from one proxy tween
        self.assertIn("p.n.toLocaleString", page)                          # counting from one proxy tween
        # every revealed element is hidden again just before the scene's in (1 ms early, so an element entering ON the
        # scene's first frame is not hidden by a later-added set at the same time), so a seek back shows the unbuilt state
        for sel in ("#sg-win", "#sg-rw", "#sg-gd", "#sg-ty", "#sg-wr", "#sg-cht"):
            self.assertIn("tl.set('%s', { opacity: 0 }, 1.999);" % sel, page)
        # a fromTo that reveals a hidden thing carries opacity in its destination (HyperFrames StaticGuard)
        for m in re.finditer(r"tl\.fromTo\('[^']+', \{ ([^}]*)\}, \{ ([^}]*)\}", page):
            if "opacity: 0" in m.group(1):
                self.assertIn("opacity", m.group(2), m.group(0))

    def test_one_sound_per_event(self):
        r, page, cues = self.build([STAGE])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("sounds missing", r.stdout)
        ats = [c["at"] for c in cues]
        self.assertEqual(ats, sorted(ats))
        self.assertEqual(cues[0], {"src": "sfx/ui-whoosh.wav", "at": 2.0, "volume": 0.45})   # the scene enters on a whoosh
        hits = {(c["src"], c["at"]) for c in cues}
        for want in (("sfx/ui-select.wav", 3.0), ("sfx/ui-tick.wav", 3.6), ("sfx/ui-toggle.wav", 5.8), ("sfx/ui-scan.wav", 7.4),
                     ("sfx/ui-count.wav", 9.0), ("sfx/ui-thock.wav", 9.95), ("sfx/ui-key.wav", 11.3), ("sfx/ui-swoosh-out.wav", 23.5),
                     ("sfx/ui-pop.wav", 24.0), ("sfx/ui-pop.wav", 25.0)):
            self.assertIn(want, hits)
        typing = [c for c in cues if c["src"] == "sfx/typing.mp3"]
        self.assertEqual(len(typing), 1)
        self.assertAlmostEqual(typing[0]["dur"], len("claude edit my-video") / 28.0, places=2)
        plain = [c["at"] for c in cues if c["src"] != "sfx/typing.mp3"]
        self.assertTrue(all(b - a >= 0.119 for a, b in zip(plain, plain[1:])), plain)        # never a pile-up
        self.assertEqual(page.count('id="sfx-stage-'), len(cues))                             # page and JSON agree

    def test_fast_ticks_thin_to_audible_spacing(self):
        r, _, cues = self.build([dict(STAGE, els=[STAGE["els"][4]])])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ticks = [c["at"] for c in cues if c["src"] == "sfx/ui-tick.wav"]
        self.assertEqual(ticks, [6.2, 6.38, 6.56])                         # five boxes 0.09 s apart, a tick every other one

    def test_silent_scene_and_silent_element(self):
        r, page, cues = self.build([dict(STAGE, sfx=False)])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(cues, [])
        self.assertNotIn('id="sfx-stage-', page)
        quiet = dict(STAGE, els=[dict(STAGE["els"][0], sfx=False, badge=None)], enter_sfx=False)
        r, _, cues = self.build([quiet])
        self.assertEqual(cues, [])
        loud = dict(STAGE, els=[dict(STAGE["els"][0], sfx="thock", badge=None)], enter_sfx=False)
        r, _, cues = self.build([loud])
        self.assertEqual([c["src"] for c in cues], ["sfx/ui-thock.wav"])

    def test_missing_sounds_noted_not_fatal(self):
        r, _, cues = self.build([STAGE], sounds=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(cues, [])
        self.assertIn("stage sounds missing", r.stdout)

    def test_device_is_the_lead_element(self):
        a = dict(STAGE, id="a", **{"in": 2.0, "out": 6.0}, els=[STAGE["els"][19], STAGE["els"][1]])   # wire first: skipped
        b = dict(STAGE, id="b", **{"in": 7.0, "out": 11.0}, els=[STAGE["els"][0]])
        r, _, _ = self.build([a, b])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("stage:rows 1", r.stdout)
        self.assertIn("stage:window 1", r.stdout)

    def test_gsap_plugins_staged_and_registered(self):
        d = scratch(self)
        sp = write(os.path.join(d, "storyboard.json"), {"id": "t", "duration": 10.0, "beats": [], "gsap_plugins": ["SplitText", "DrawSVGPlugin"]})
        r = run("compose.py", "--spec", sp, "--out", os.path.join(d, "public"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        page = read(os.path.join(d, "public", "index.html"))
        self.assertIn("window.gsap.registerPlugin(SplitText, DrawSVGPlugin);", page)
        self.assertLess(page.index("gsap.min.js"), page.index("SplitText.min.js"))         # core first, then the plugins
        self.assertLess(page.index("registerPlugin"), page.index("window.gsap.timeline"))  # registered before the timeline
        self.assertTrue(os.path.exists(os.path.join(d, "public", "vendor", "SplitText.min.js")))
        bad = write(os.path.join(d, "bad.json"), {"id": "t", "duration": 10.0, "beats": [], "gsap_plugins": ["ScrollSmoother"]})
        r = run("compose.py", "--spec", bad, "--out", os.path.join(d, "public2"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("gsap_plugins", r.stdout + r.stderr)

    def test_unknown_kind_fails(self):
        r, _, _ = self.build([dict(STAGE, els=[{"k": "spiral", "at": 2.5}])])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("stage element kind", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
