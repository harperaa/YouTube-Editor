"""Security guards from the 2026-11-18 audit (issues #1 and #9):
- compose.py (and the concept / stage formats) treat storyboard text as data: HTML-escaped into the page, JSON-escaped
  inside the inline <script>, while raw_html / raw_js stay raw on purpose;
- HyperFrames is pinned (package.json + lockfile) and every call goes through `npx --no-install --prefix <skill>`;
- tella-pull-source.py only fetches https URLs on Tella's hosts, so the signed token never leaves for another host."""
import json, os, re, runpy, subprocess, sys, unittest
from .helpers import SCRIPTS, run, scratch, write, read

SKILL = os.path.dirname(SCRIPTS)
X = "<script>alert(1)</script>"                 # a text field that would run if it went into the page as markup
XQ = 'x.png" onerror="alert(2)'                  # a path that would break out of its attribute
XJ = "</script><script>alert(3)</script>"        # text that ends up inside the inline <script> (typing, labels, prefixes)


class ComposeEscapesText(unittest.TestCase):
    def build(self, beats, sid="t", **extra):
        d = scratch(self)
        sp = write(os.path.join(d, "storyboard.json"), dict({"id": sid, "duration": 40.0, "beats": beats}, **extra))
        r = run("compose.py", "--spec", sp, "--out", os.path.join(d, "public"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return read(os.path.join(d, "public", "index.html"))

    def test_anchor_with_gt_still_reaches_beat_check(self):
        # a list item's text is its default anchor; a raw ">" in data-anchor ended beat-check's tag parse at that
        # character, so the item's timing went unchecked without a word
        page = self.build([{"type": "list", "id": "ls", "in": 1.0, "out": 9.0, "anchor": "-",
                            "items": [["Candles > soap", 6.24]]}])
        d = scratch(self)
        index = write(os.path.join(d, "index.html"), page)
        tr = write(os.path.join(d, "transcript.json"), {"words": [{"text": "Candles", "start": 6.45, "end": 6.9},
                                                                  {"text": "soap", "start": 7.12, "end": 7.5}]})
        r = run("beat-check.py", "--index", index, "--transcript", tr)
        self.assertNotIn('data-anchor="Candles > soap"', page)
        self.assertRegex(r.stdout, r"ls-i0 .*Candles > soap", r.stdout + r.stderr)   # the item was checked

    def assertNoPayload(self, page):
        for bad in ("<script>alert(", 'onerror="alert'):
            self.assertNotIn(bad, page)

    def test_text_fields_come_out_escaped(self):
        page = self.build([
            {"type": "line", "id": "ln", "text": X, "in": 1.0, "out": 3.0, "anchor": "-"},
            {"type": "list", "id": "ls", "eyebrow": X, "in": 3.2, "out": 5.0, "anchor": "-", "items": [[X, 3.4, "-"]]},
            {"type": "chip", "id": "cp", "text": X, "in": 5.2, "out": 6.0, "anchor": "-"},
            {"type": "logo", "id": "lg", "src": XQ, "in": 6.2, "out": 7.0, "anchor": "-"},
            {"type": "stats", "id": "st", "title": X, "in": 7.2, "out": 9.0, "anchor": "-",
             "items": [{"label": X, "value": 5, "prefix": XJ, "at": 7.5}]},
            {"type": "search", "id": "sr", "query": XJ, "placeholder": X, "in": 9.2, "out": 12.0, "anchor": "-",
             "results": [{"title": X, "sub": X, "logo": XQ}, {"title": "b", "color": 'cyan"><script>alert(4)</script><b x="'}]},
            {"type": "pills", "id": "pl", "in": 12.2, "out": 13.0, "anchor": "-", "items": [[X, 12.4, "-"]]},
            {"type": "chat", "id": "ch", "frame": "window", "name": X, "in": 13.2, "out": 15.0, "anchor": "-",
             "messages": [["me", X, 13.5]]},
            {"type": "clip", "id": "cl", "src": XQ, "label": X, "in": 15.2, "out": 17.0, "anchor": "-"},
            {"type": "concept", "id": "cn", "in": 17.2, "out": 20.0, "anchor": "-", "title": X,
             "els": [{"k": "text", "id": "t", "x": 960, "y": 900, "text": X, "at": 17.5},
                     {"k": "count", "id": "c", "x": 1600, "y": 200, "to": 10, "prefix": XJ, "at": 17.6},
                     {"k": "term", "id": "tm", "x": 200, "y": 820, "w": 800, "h": 160, "lines": [[X, 17.8]]}]},
            {"type": "stage", "id": "sg", "in": 20.2, "out": 24.0, "anchor": "-",
             "els": [{"k": "type", "id": "ty", "text": XJ, "at": 20.5},
                     {"k": "rows", "id": "rw", "at": 20.6, "items": [{"text": "row", "value": X, "at": 20.7}]},
                     {"k": "bars", "id": "br", "title": X, "data": [["a", 1], ["b", 2]], "at": 21.0}]},
        ], sid='t"><img src=x onerror="alert(5)', raw_html='<div id="raw-ok"><b>kept</b></div>', raw_js="window.rawOk = '<b>' + 1;")
        self.assertNoPayload(page)
        self.assertNotIn(XJ, page)                                          # never closes the inline <script>
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)       # the text still shows, as text
        self.assertIn('data-text="&lt;script&gt;alert(1)&lt;/script&gt;"', page)
        self.assertIn('src="x.png&quot; onerror=&quot;alert(2)"', page)
        self.assertIn('data-composition-id="t&quot;&gt;&lt;img src=x onerror=&quot;alert(5)"', page)   # the storyboard id, both places
        self.assertIn('window.__timelines["t\\"\\u003e\\u003cimg src=x onerror=\\"alert(5)"] = tl;', page)
        self.assertIn('style="background:cyan&quot;&gt;&lt;script&gt;alert(4)', page)                  # an unknown search colour
        self.assertIn('<span class="val">&lt;script&gt;alert(1)&lt;/script&gt;</span>', page)           # a stage row value
        self.assertIn("\\u003c/script\\u003e", page)                        # the search query / prefixes, JSON-escaped
        # the escape hatches are raw on purpose
        self.assertIn('<div id="raw-ok"><b>kept</b></div>', page)
        self.assertIn("window.rawOk = '<b>' + 1;", page)
        # exactly the page's own script blocks: the GSAP tag and the timeline
        self.assertEqual(page.count("</script>"), 2)

    def test_plain_id_keeps_its_timeline_key(self):
        page = self.build([{"type": "line", "id": "ln", "text": "hi", "in": 1.0, "out": 2.0, "anchor": "-"}], sid="my-video")
        self.assertIn('data-composition-id="my-video"', page)
        self.assertIn('window.__timelines["my-video"] = tl;', page)

    def test_plain_text_is_unchanged(self):
        page = self.build([{"type": "list", "id": "ls", "in": 1.0, "out": 3.0, "anchor": "-",
                            "items": [["Q&A, don't stop", 1.2, "-"], ["Plain words", 1.6, "-"]]}])
        self.assertIn('<div class="t">Q&amp;A, don\'t stop</div>', page)   # renders as "Q&A, don't stop"
        self.assertIn('<div class="t">Plain words</div>', page)


class HyperFramesPinned(unittest.TestCase):
    def test_exact_version_in_package_and_lock(self):
        pkg = json.loads(read(os.path.join(SKILL, "package.json")))
        lock = json.loads(read(os.path.join(SKILL, "package-lock.json")))
        v = pkg["dependencies"]["hyperframes"]
        self.assertRegex(v, r"^\d+\.\d+\.\d+$", "pin one exact version, never a range")
        self.assertEqual(lock["packages"]["node_modules/hyperframes"]["version"], v)
        self.assertEqual(lock["packages"][""]["dependencies"]["hyperframes"], v)

    def test_no_bare_npx_hyperframes(self):
        bare = re.compile(r'npx\s+hyperframes|"npx",\s*"hyperframes"|npx\s+@puppeteer/browsers\s+install\s+\S*@stable')
        files = [os.path.join(SKILL, "SKILL.md")] + [os.path.join(SCRIPTS, f) for f in os.listdir(SCRIPTS) if f.endswith((".py", ".mjs"))]
        hits = [(os.path.basename(f), n + 1) for f in files for n, ln in enumerate(read(f).splitlines()) if bare.search(ln)]
        self.assertEqual(hits, [], "call the pinned copy: npx --no-install --prefix \"$SK\" hyperframes ...")

    def test_scripts_call_the_pinned_copy(self):
        for f in ("join-check.py", "transcribe-windows.py", "layout-check.py", "snap-beats.py", "overlay-patches.py"):
            src = read(os.path.join(SCRIPTS, f))
            self.assertIn('return ["npx", "--no-install", "--prefix", SKILL, "hyperframes", *args]', src, f)
            self.assertIn('"node_modules", ".bin", "hyperframes"', src, f)   # stops when `npm ci` has not run

    def test_docs_call_the_skill_local_binary(self):
        # npx on the package name falls back to its cache (or a parent node_modules) when `npm ci` has not run
        # the repo root: three up from the installed copy (.claude/skills/youtube-edit), one up from the kit copy
        up = 3 if os.path.basename(os.path.dirname(SKILL)) == "skills" else 1
        root = SKILL
        for _ in range(up): root = os.path.dirname(root)
        docs = [os.path.join(SKILL, "SKILL.md")] + [os.path.join(root, f) for f in ("README.md", "SETUP.md", "CLAUDE.md", "PROMPTS.md")]
        for f in docs: self.assertTrue(os.path.exists(f), f)                 # a missing doc fails, never skips the scan
        hits = [(os.path.basename(f), n + 1) for f in docs
                for n, ln in enumerate(read(f).splitlines()) if re.search(r"npx[^`\n]*hyperframes", ln)]
        self.assertEqual(hits, [])
        self.assertIn('`"$SK/node_modules/.bin/hyperframes" --version`', read(os.path.join(SKILL, "SKILL.md")))

    def test_hf_runs_only_the_pinned_version(self):
        # each script's hf(), run in a subprocess against a fake skill folder: right version, stale version, no install
        for installed, want in (("0.9.65", "ARGV ['npx', '--no-install', '--prefix', SKILLDIR, 'hyperframes', '--version']"),
                                ("0.10.2", "HyperFrames 0.10.2 is installed but 0.9.65 is pinned: run `npm ci`"),
                                (None, "pinned HyperFrames is not installed: run `npm ci`")):
            d = scratch(self)
            write(os.path.join(d, "package.json"), {"dependencies": {"hyperframes": "0.9.65"}})
            if installed:
                write(os.path.join(d, "node_modules", ".bin", "hyperframes"), "")
                write(os.path.join(d, "node_modules", "hyperframes", "package.json"), {"version": installed})
            for f in ("join-check.py", "transcribe-windows.py", "layout-check.py", "snap-beats.py", "overlay-patches.py"):
                r = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "hf_probe.py"), os.path.join(SCRIPTS, f), d],
                                   capture_output=True, text=True)
                self.assertIn(want.replace("SKILLDIR", repr(d)), r.stdout + r.stderr, (f, installed))

    def test_registry_is_not_a_moving_branch(self):
        src = read(os.path.join(SCRIPTS, "compose.py"))
        self.assertNotIn("hyperframes/main/registry", src)
        self.assertRegex(src, r"heygen-com/hyperframes/[0-9a-f]{40}/registry")


TELLA_HARNESS = r"""
import io, runpy, sys, urllib.request
pages, asked = %r, []
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def fake(u, timeout=None):
    asked.append(u.split("?")[0])
    return R(pages[u.split("?")[0]].encode())
urllib.request.urlopen = fake
class O:                                        # the script fetches through its own opener (build_opener), not urlopen
    def open(self, u, timeout=None): return fake(u, timeout)
urllib.request.build_opener = lambda *h: O()
sys.argv = ["tella-pull-source.py"] + %r
try:
    runpy.run_path(%r, run_name="__main__")
finally:
    print("ASKED", asked, file=sys.stderr)
"""


# the real urlopen and opener (so the script's redirect handler runs), with the network swapped for canned responses:
# pages[url] is a body, or ("redirect", location)
TELLA_NET = r"""
import email.message, io, runpy, sys, urllib.request, urllib.response
pages, asked = %r, []
class Net(urllib.request.BaseHandler):
    def _open(self, req):
        u = req.full_url; asked.append(u.split("?")[0]); p = pages.get(u.split("?")[0], "")
        h = email.message.Message()
        if isinstance(p, (list, tuple)):
            h["Location"] = p[1]; r = urllib.response.addinfourl(io.BytesIO(b""), h, u, 302); r.msg = "Found"; return r
        r = urllib.response.addinfourl(io.BytesIO(p.encode()), h, u, 200); r.msg = "OK"; return r
    https_open = http_open = _open
urllib.request.HTTPSHandler = urllib.request.HTTPHandler = Net
sys.argv = ["tella-pull-source.py"] + %r
try:
    runpy.run_path(%r, run_name="__main__")
finally:
    print("ASKED", asked, file=sys.stderr)
"""


class TellaPullSourceHosts(unittest.TestCase):
    def pull(self, pages, *args, harness=TELLA_HARNESS, env=None):
        code = harness % (pages, list(args) + ["--out", os.path.join(scratch(self), "o.mp4")], os.path.join(SCRIPTS, "tella-pull-source.py"))
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)

    def test_refuses_a_redirect_off_tella(self):
        base = "https://media.tella.tv/v/"
        for target in ("https://evil.example/steal.m3u8?sig=abc", "http://media.tella.tv/v/video.m3u8?sig=abc",
                       "ftp://media.tella.tv/v/video.m3u8?sig=abc"):
            pages = {base + "master.m3u8": ("redirect", target)}
            r = self.pull(pages, "--url", base + "master.m3u8?sig=abc", harness=TELLA_NET)
            self.assertNotEqual(r.returncode, 0, target)
            self.assertIn("refusing redirect to %s" % target.split("?")[0], r.stderr)
            self.assertIn("ASKED ['%smaster.m3u8']\n" % base, r.stderr)                         # the target was never asked

    def test_follows_a_redirect_inside_tella(self):
        base = "https://media.tella.tv/v/"
        pages = {base + "master.m3u8": ("redirect", "https://cdn.tella.tv/v/master.m3u8?sig=abc"),
                 "https://cdn.tella.tv/v/master.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nhttps://evil.example/v.m3u8\n"}
        r = self.pull(pages, "--url", base + "master.m3u8?sig=abc", harness=TELLA_NET)
        self.assertIn("ASKED ['%smaster.m3u8', 'https://cdn.tella.tv/v/master.m3u8']" % base, r.stderr)   # followed in-host
        self.assertIn("refusing https://evil.example/v.m3u8", r.stderr)                            # then checked as usual

    def test_refuses_a_master_url_off_tella(self):
        for u in ("https://evil.example/master.m3u8?sig=abc", "http://media.tella.tv/master.m3u8?sig=abc",
                  "https://tella.tv.evil.example/m.m3u8?sig=abc", "https://tella.tv@evil.example/m.m3u8?sig=abc",
                  "https://eviltella.tv/m.m3u8?sig=abc", "file:///etc/hosts"):
            r = self.pull({}, "--url", u)
            self.assertNotEqual(r.returncode, 0, u)
            self.assertIn("not https on a Tella host", r.stderr, u)
            self.assertIn("ASKED []", r.stderr, u)                           # nothing was fetched, the token went nowhere

    def test_refuses_a_segment_on_another_host(self):
        base = "https://media.tella.tv/v/"
        pages = {base + "master.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8\n",
                 base + "video.m3u8": "#EXTM3U\n#EXTINF:1,\n%sok.ts\n#EXTINF:1,\nhttps://evil.example/steal.ts\n#EXT-X-ENDLIST\n" % base,
                 base + "ok.ts": "fragment"}
        tmp = scratch(self)
        r = self.pull(pages, "--url", base + "master.m3u8?sig=abc", env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(os.listdir(tmp), [])          # the fragments already written do not stay in the temp folder
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing https://evil.example/steal.ts", r.stderr)
        self.assertNotIn("evil.example/steal.ts'", r.stderr.split("ASKED", 1)[1])   # never requested
        self.assertNotIn("sig=abc", r.stderr)                                        # the token is not printed

    def test_allow_host_adds_one_host(self):
        base = "https://cdn.example.net/v/"
        pages = {base + "master.m3u8": "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nhttp://cdn.example.net/v/video.m3u8\n"}
        r = self.pull(pages, "--url", base + "master.m3u8?sig=abc", "--allow-host", "example.net")
        self.assertIn("ASKED ['%smaster.m3u8']" % base, r.stderr)                    # the allowed host was fetched
        self.assertIn("refusing http://cdn.example.net/v/video.m3u8", r.stderr)       # still https only


if __name__ == "__main__":
    unittest.main()
