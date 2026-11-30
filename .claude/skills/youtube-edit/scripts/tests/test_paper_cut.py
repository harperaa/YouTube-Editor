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

    # --- PR #10 review: an earlier kept line must not reach over a short kept line into the removed words ---
    def test_speech_flub_after_a_short_kept_line_is_cut_from_audio(self):
        # "Oh." is kept but its own segment is under 0.2 s and dropped; "...channel." must still stop before the flub
        line = [("Welcome", 0.50, 0.75), ("back", 0.75, 0.95), ("to", 0.95, 1.05), ("the", 1.05, 1.15), ("channel.", 1.15, 1.40)]
        flub = [(t, round(s - 0.44, 3), round(e - 0.44, 3)) for t, s, e in FLUB]   # starts at 1.46 s
        cl = self.cut(words(*line, ("Oh.", 1.40, 1.46), *flub, *KEPT_2), [(0.4, 4.2), (4.9, 6.9)])
        self.assert_removed_words_not_kept(cl, flub)

    def test_transcript_only_flub_after_a_short_kept_line_is_cut_from_audio(self):
        line = [("Welcome", 0.50, 0.75), ("back", 0.75, 0.95), ("to", 0.95, 1.05), ("the", 1.05, 1.15), ("channel.", 1.15, 1.40)]
        flub = [(t, round(s - 0.44, 3), round(e - 0.44, 3)) for t, s, e in FLUB]
        cl = self.cut(words(*line, ("Oh.", 1.40, 1.46), *flub, *KEPT_2))
        self.assert_removed_words_not_kept(cl, flub)

    # --- PR #10 review: the final merge of near segments must not join back a short removed sentence ---
    SHORT = [("We", 0.50, 0.80), ("ship.", 0.80, 1.20)]
    SHORT_RETAKE = [("So", 1.20, 1.27), ("we", 1.27, 1.33), ("ship.", 1.33, 1.40)]   # 0.20 s, removed (filler retake)
    AFTER = [("Let's", 1.40, 1.70), ("talk", 1.70, 2.00), ("about", 2.00, 2.20), ("cameras.", 2.20, 2.50)]

    def test_speech_short_removed_sentence_is_not_merged_back(self):
        cl = self.cut(words(*self.SHORT, *self.SHORT_RETAKE, *self.AFTER), [(0.4, 2.8)])
        self.assert_removed_words_not_kept(cl, self.SHORT_RETAKE)
        self.assertEqual(len(cl["kept"]), 2, cl["kept"])

    def test_transcript_only_short_removed_sentence_is_not_merged_back(self):
        cl = self.cut(words(*self.SHORT, *self.SHORT_RETAKE, *self.AFTER))
        self.assert_removed_words_not_kept(cl, self.SHORT_RETAKE)
        self.assertEqual(len(cl["kept"]), 2, cl["kept"])

    # a 2-word flub + "cut that." said fast: 0.22 s in all, under what the old 0.12 s merge would bridge
    FAST_FLUB = [("Oh", 1.20, 1.26), ("no.", 1.26, 1.31), ("cut", 1.31, 1.36), ("that.", 1.36, 1.42)]
    AFTER_FAST = [(t, round(s + 0.02, 3), round(e + 0.02, 3)) for t, s, e in AFTER]   # starts at 1.42 s, no pause

    def test_speech_short_flub_and_marker_are_not_merged_back(self):
        cl = self.cut(words(*self.SHORT, *self.FAST_FLUB, *self.AFTER_FAST), [(0.4, 2.8)])
        self.assert_removed_words_not_kept(cl, self.FAST_FLUB)
        self.assertEqual(len(cl["kept"]), 2, cl["kept"])

    def test_transcript_only_short_flub_and_marker_are_not_merged_back(self):
        cl = self.cut(words(*self.SHORT, *self.FAST_FLUB, *self.AFTER_FAST))
        self.assert_removed_words_not_kept(cl, self.FAST_FLUB)
        self.assertEqual(len(cl["kept"]), 2, cl["kept"])

    # --- a mid-sentence restart is still cut from the audio (the older clamp this change generalises) ---
    RESTART = [("Okay", 0.50, 0.70), ("so", 0.70, 0.85), ("this", 0.85, 1.00), ("week", 1.00, 1.30),
               ("today", 1.30, 1.60), ("ChatGPT", 1.60, 2.00), ("made", 2.00, 2.20), ("the,", 2.20, 2.40),   # the restart
               ("today", 2.40, 2.70), ("ChatGPT", 2.70, 3.10), ("made", 3.10, 3.30), ("the", 3.30, 3.40),
               ("craziest", 3.40, 3.90), ("thing.", 3.90, 4.10)]

    def test_restart_is_still_cut_in_both_modes(self):
        for chunks in ([(0.4, 4.3), (4.9, 6.9)], None):
            cl = self.cut(words(*self.RESTART, *KEPT_2), chunks)
            self.assertEqual([r["text"] for r in cl["removed"] if r["reason"] == "restart"], ["today ChatGPT made the,"])
            self.assert_removed_words_not_kept(cl, self.RESTART[4:8])
            self.assertTrue(any(s["start"] <= 0.5 for s in cl["kept"]), cl["kept"])        # "Okay so this week" plays
            self.assertTrue(any(s["start"] <= 2.40 and s["end"] >= 4.10 for s in cl["kept"]), cl["kept"])   # so does the final take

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
