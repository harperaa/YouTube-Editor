"""paper-cut.py: a removed sentence that shares a speech chunk with the kept line before it is cut out of the audio,
not only struck through in PAPER-CUT.md (issue #4). Synthetic transcript.json + auto-editor speech.v1 (30/1), no ffmpeg."""
import os, unittest
from .helpers import load, run, scratch, write

FPS = 30
DURATION = 8.0
GUARD = 0.02   # the acceptance floor: a kept segment ends at least this far before the first removed word


def words(*spec):
    """spec: (text, start, end) triples."""
    return {"words": [{"text": t, "start": s, "end": e} for t, s, e in spec]}


KEPT_1 = [("Welcome", 0.50, 0.80), ("back", 0.80, 1.10), ("to", 1.10, 1.25), ("the", 1.25, 1.40), ("channel.", 1.40, 1.90)]
KEPT_2 = [("Let's", 5.00, 5.30), ("talk", 5.30, 5.60), ("about", 5.60, 5.90), ("cameras.", 5.90, 6.50)]
# no pause after KEPT_1: a flub and its "cut that." marker run straight on in the same breath
FLUB = [("Today", 1.90, 2.20), ("we", 2.20, 2.35), ("cover", 2.35, 2.70), ("nothing.", 2.70, 3.10),
        ("Wait", 3.10, 3.35), ("cut", 3.35, 3.60), ("that.", 3.60, 3.95)]
# a retake that only adds a leading filler: the clean earlier take is kept, this one removed
TAKE = [("We", 0.50, 0.75), ("ship", 0.75, 1.05), ("on", 1.05, 1.20), ("Friday.", 1.20, 1.90)]
FILLER_RETAKE = [("So", 1.90, 2.10), ("we", 2.10, 2.35), ("ship", 2.35, 2.65), ("on", 2.65, 2.80), ("Friday.", 2.80, 3.40)]


def speech(*spans):
    """spans: (start_s, end_s) speech chunks; the gaps between them become silence chunks (99999)."""
    chunks, t = [], 0
    for a, b in spans:
        fa, fb = round(a * FPS), round(b * FPS)
        if fa > t: chunks.append([t, fa, 99999])
        chunks.append([fa, fb, 1]); t = fb
    end = round(DURATION * FPS)
    if end > t: chunks.append([t, end, 99999])
    return {"version": "1", "source": "raw.mp4", "timebase": "%d/1" % FPS, "chunks": chunks}


class PaperCut(unittest.TestCase):
    def cut(self, transcript, speech_chunks=None):
        d = scratch(self)
        args = ["--transcript", write(os.path.join(d, "transcript.json"), transcript), "--duration", DURATION, "--out-dir", d]
        if speech_chunks is not None:
            args += ["--speech", write(os.path.join(d, "speech.json"), speech(*speech_chunks))]
        r = run("paper-cut.py", *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return load(os.path.join(d, "cut-list.json"))

    def assert_removed_words_not_kept(self, cl, removed_words):
        lo, hi = removed_words[0][1], removed_words[-1][2]
        struck = [r for r in cl["removed"] if not r["reason"].startswith("silence")]
        for t, s, e in removed_words:   # struck in the paper cut...
            self.assertTrue(any(r["start"] <= s + 1e-6 and r["end"] >= e - 1e-6 for r in struck), (t, struck))
        for seg in cl["kept"]:   # ...and gone from the audio
            overlap = seg["start"] < hi and seg["end"] > lo - GUARD
            self.assertFalse(overlap, "kept %s overlaps removed words %.2f-%.2f" % (seg, lo, hi))
        before = [s for s in cl["kept"] if s["end"] <= lo]
        self.assertTrue(before, cl["kept"])
        self.assertLessEqual(before[-1]["end"], lo - GUARD + 1e-9)

    # --- the bug: a removed "... cut that." sentence in the same speech chunk as the kept line before it ---
    def test_speech_flub_in_same_chunk_is_cut_from_audio(self):
        cl = self.cut(words(*KEPT_1, *FLUB, *KEPT_2), [(0.4, 4.2), (4.9, 6.9)])
        self.assert_removed_words_not_kept(cl, FLUB)
        self.assertTrue(any(abs(s["end"] - 6.9) < 1e-6 for s in cl["kept"]), cl["kept"])   # the kept line after still plays

    def test_transcript_only_flub_is_cut_from_audio(self):
        cl = self.cut(words(*KEPT_1, *FLUB, *KEPT_2))
        self.assert_removed_words_not_kept(cl, FLUB)

    def test_speech_filler_retake_in_same_chunk_is_cut_from_audio(self):
        cl = self.cut(words(*TAKE, *FILLER_RETAKE, *KEPT_2), [(0.4, 3.7), (4.9, 6.9)])
        self.assert_removed_words_not_kept(cl, FILLER_RETAKE)

    def test_transcript_only_filler_retake_is_cut_from_audio(self):
        cl = self.cut(words(*TAKE, *FILLER_RETAKE, *KEPT_2))
        self.assert_removed_words_not_kept(cl, FILLER_RETAKE)

    # --- current behaviour kept: with no removed sentence after it, a run ends where the audio says speech ends ---
    def test_speech_without_removed_sentence_ends_on_chunk_end(self):
        cl = self.cut(words(*KEPT_1, *KEPT_2), [(0.4, 2.4), (4.9, 6.9)])
        self.assertEqual([r for r in cl["removed"] if not r["reason"].startswith("silence")], [])
        self.assertEqual([s["end"] for s in cl["kept"]], [2.4, 6.9])

    def test_transcript_only_without_removed_sentence_keeps_after_pad(self):
        cl = self.cut(words(*KEPT_1, *KEPT_2))
        self.assertAlmostEqual(cl["kept"][0]["end"], 1.90 + 0.45, places=3)   # last word end + --after


if __name__ == "__main__":
    unittest.main()
