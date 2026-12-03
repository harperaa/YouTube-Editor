#!/usr/bin/env python3
"""finish-master.py: a composited 4K master in, the two delivery masters out (voice-only and with the music bed).

The finish that was typed by hand on "Daily Leads", as one command:
  1. chapters: from the storyboard's chapter tags (each starts at floor(tag in - 0.5), the first at 0:00), titles from
     --chapters ("m:ss Title" lines, in order) or the tag labels; or --chapters as-is without a storyboard.
     Checked: first at 0:00, at least 3, each at least 10 s (YouTube's rules). Written as NAME-chapters.txt + ffmetadata.
  2. NAME-nomusic-4k.mp4: the audio alone, peak-limited, then one measured gain to -14 LUFS (true peak <= -1) on a 24-bit WAV, the video
     stream-copied, the chapters embedded. (A one-pass limiter before AAC measured +0.1 dBFS true peak afterwards.)
  3. NAME-4k.mp4 (with --music): the bed looped, faded in 1 s and out over the last --fade-out s. With --hook-music (the
     house setup: a random track from videos/_shared/music/hook/ under the hook, a random one from music/lofi/ under the
     rest; a folder given to --music or --hook-music means "pick one at random", --seed repeats a pick) the hook track
     plays alone under the hook, quieter than the main bed and rising --hook-rise dB to its end, then crossfades
     (--xfade s) into the main track; without it one bed plays, louder under the hook (a 2 s ramp at --hook-end). The bed is ducked under the voice (sidechaincompress), mixed to WAV, the same
     measured gain again, video copied, chapters kept. The bed is set by what it MEASURES under the voice, not by a fixed gain:
     the ducking took a bed at -18.5 / -21.5 dB to ~30 dB under the voice, where the creator could not hear it. A first mix
     at --hook-db / --body-db is measured (energy of the ducked bed vs the voice over the frames where the voice speaks),
     the gains are corrected by the miss (the ducking follows the voice, so the bed's gain passes through linearly), the
     bed is mixed again and measured again: --hook-under / --body-under dB under the voice, within --bed-tol.
  4. measures both (ebur128, true peak) and exits 1 when loudness is off by more than 0.5 LU, the true peak is above -1 dB
     or the bed misses its level.

Usage: python3 finish-master.py --in W/final/composite-4k.mp4 --out-dir W/final --name daily-leads-v3
         [--storyboard W/final/storyboard.json] [--chapters W/final/chapters.txt] [--title "Video title"]
         [--music videos/_shared/music/lofi] [--hook-music videos/_shared/music/hook] [--seed N] [--hook-end 19]
         [--hook-under 21.2 | 16.2 without --hook-music] [--hook-rise 3] [--body-under 19.2] [--fade-out 4]
         [--lufs -14] [--tp -1.5] [--intro "Intro"]
"""
import argparse, json, math, os, random, re, subprocess, sys, tempfile
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--in", dest="inp", required=True); ap.add_argument("--out-dir", required=True); ap.add_argument("--name", required=True)
ap.add_argument("--storyboard"); ap.add_argument("--chapters"); ap.add_argument("--title", default="")
ap.add_argument("--intro", default="Intro", help="first chapter's title when the tags give none for 0:00")
ap.add_argument("--music", help="the main bed: a file, or a folder to pick one from at random")
ap.add_argument("--hook-music", help="the hook's own track: a file, or a folder to pick one from at random")
ap.add_argument("--seed", type=int, help="repeat a random pick"); ap.add_argument("--hook-end", type=float, default=19.0)
ap.add_argument("--hook-rise", type=float, default=3.0, help="dB the hook track rises from the open to the hook's end")
ap.add_argument("--xfade", type=float, default=1.5, help="s the hook track crossfades into the main bed")
ap.add_argument("--hook-db", type=float, default=-18.5, help="first-pass bed gain under the hook (corrected by measurement)")
ap.add_argument("--body-db", type=float, default=-21.5, help="first-pass bed gain under the body (corrected by measurement)")
ap.add_argument("--hook-under", type=float, help="dB the ducked bed sits under the voice in the hook, measured (default 21.2 with "
                "--hook-music: under the main bed, the creator's note; 16.2 for a single bed)")
ap.add_argument("--body-under", type=float, default=19.2, help="dB the ducked bed sits under the voice in the body, measured")
ap.add_argument("--bed-tol", type=float, default=1.5, help="dB the measured bed may miss its target")
ap.add_argument("--fade-out", type=float, default=4.0)
ap.add_argument("--lufs", type=float, default=-14.0); ap.add_argument("--tp", type=float, default=-1.5)
a = ap.parse_args()
if a.hook_under is None: a.hook_under = 21.2 if a.hook_music else 16.2
rng = random.Random(a.seed)


def pick(p):
    """a file as is; a folder: one of its audio files at random"""
    if not p or not os.path.isdir(p): return p
    fs = sorted(f for f in os.listdir(p) if f.lower().endswith((".mp3", ".wav", ".m4a", ".aac", ".flac")))
    if not fs: sys.exit("no audio files in %s" % p)
    return os.path.join(p, rng.choice(fs))


a.music, a.hook_music = pick(a.music), pick(a.hook_music)
if a.music: print("music: main bed %s" % os.path.basename(a.music) + ("; hook %s" % os.path.basename(a.hook_music) if a.hook_music else ""))


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


dur = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.inp]).stdout.strip())

# ---- 1. chapters
def parse_lines(p):
    out = []
    for line in open(p):
        m = re.match(r"\s*(?:(\d+):)?(\d+):(\d\d)\s+(.+?)\s*$", line)
        if m:
            h, mi, se, t = m.groups(); out.append((int(h or 0) * 3600 + int(mi) * 60 + int(se), t))
    return out

chapters = []
if a.storyboard:
    tags = sorted((json.load(open(a.storyboard)).get("tags") or []), key=lambda t: float(t["in"]))
    starts = [0] + [max(0, int(math.floor(float(t["in"]) - 0.5))) for t in tags]
    names = [a.intro] + [t.get("chapter") or t["label"] for t in tags]
    if a.chapters:
        given = parse_lines(a.chapters)
        if len(given) == len(starts): names = [t for _, t in given]
        else: sys.exit("--chapters has %d lines, the storyboard %d chapters (tags + the opening)" % (len(given), len(starts)))
    if len(starts) > 1 and starts[1] == 0: starts, names = starts[1:], names[1:]     # a tag at 0:00 opens the video itself
    chapters = list(zip(starts, names))
elif a.chapters:
    chapters = parse_lines(a.chapters)
problems = []
if chapters:
    if chapters[0][0] != 0: problems.append("first chapter must start at 0:00")
    if len(chapters) < 3: problems.append("YouTube needs at least 3 chapters")
    for (s0, t0), (s1, _) in zip(chapters, chapters[1:]):
        if s1 - s0 < 10: problems.append("%r is %d s long (10 s minimum)" % (t0, s1 - s0))
    if problems: sys.exit("chapters: " + "; ".join(problems))
os.makedirs(a.out_dir, exist_ok=True)
tmp = tempfile.mkdtemp(prefix="finish-")
meta = os.path.join(tmp, "chapters.ffmeta")
with open(meta, "w") as f:
    f.write(";FFMETADATA1\n" + ("title=%s\n" % a.title if a.title else ""))
    for i, (s0, t) in enumerate(chapters):
        e = chapters[i + 1][0] if i + 1 < len(chapters) else dur
        f.write("[CHAPTER]\nTIMEBASE=1/1000\nSTART=%d\nEND=%d\ntitle=%s\n" % (s0 * 1000, int(e * 1000), t.replace("=", "\\=")))
if chapters:
    txt = os.path.join(a.out_dir, a.name + "-chapters.txt")
    open(txt, "w").write("".join("%d:%02d %s\n" % (s0 // 60, s0 % 60, t) if s0 < 3600 else
                                 "%d:%02d:%02d %s\n" % (s0 // 3600, s0 % 3600 // 60, s0 % 60, t) for s0, t in chapters))
    print("chapters: %d -> %s" % (len(chapters), txt))


# ---- 2/3. a measured gain on a WAV to the loudness target, then the video copied
def loudnorm_filter(wav, ceil_db=None):
    """one linear gain: the target minus the WAV's measured integrated loudness (linear two-pass loudnorm landed 0.3 to
    0.8 dB under -14). The incoming track is already peak-limited (see voice.wav), so the gain keeps the true peak under
    the target; a 4x-oversampled limiter at TP - 0.5 dB stays as a guard and almost never touches anything."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", wav, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    i_db = float(re.search(r"I:\s+(-?[\d.]+) LUFS", r[r.rindex("Summary:"):]).group(1))
    return ("volume=%.3fdB,aresample=192000,alimiter=limit=%.5f:level=false:attack=1:release=60:latency=1,aresample=48000"
            % (a.lufs - i_db, 10 ** ((a.tp - 0.5 if ceil_db is None else ceil_db) / 20)))


def true_peak(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", r[r.rindex("Summary:"):]).group(1))


def mux(video_src, wav, out):
    """the AAC encode overshoots the limiter on a sharp transient over music (+1.2 dB at a UI sound once): measure the
    true peak of what was written and, while it is over -1.0, encode again with the ceiling lowered by the overshoot"""
    ceil_db = a.tp - 0.5
    for _ in range(3):
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", video_src, "-i", wav, "-i", meta, "-map", "0:v", "-map", "1:a",
               "-map_metadata", "2", "-map_chapters", "2" if chapters else "-1", "-c:v", "copy", "-af", loudnorm_filter(wav, ceil_db),
               "-ar", "48000", "-c:a", "aac", "-b:a", "256k", "-movflags", "+write_colr+faststart", out]
        sh(cmd)
        tp = true_peak(out)
        if tp <= -1.0: return
        ceil_db -= tp - a.tp + 0.2


voice = os.path.join(tmp, "voice.wav")
# UI clicks (tick, key, thock, pop) are quiet to the ear but hot sample-wise: after the loudnorm gain they read over
# -1 dBTP (+1.1 once). Bring the incoming voice + sounds track to the target loudness and limit it there, 4x oversampled,
# 1.5 dB under the true-peak target (room for the bed on top, so the guard limiter after the mix never engages: when it
# did, the master stopped being voice + bed and the bed measurement missed by 4 dB), BEFORE anything else.
# A Tella voice track has a ~19 dB crest (I -25, peak -5.8): at -14 LUFS its plosives reach +5 dBTP, so the limit takes
# real gain off and the loudness is corrected after it (gain, limit, measure, correct; it settles in 2 to 3 rounds).
def integrated(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(re.search(r"I:\s+(-?[\d.]+) LUFS", r[r.rindex("Summary:"):]).group(1))
pre_gain = a.lufs - integrated(a.inp)
for _ in range(4):
    sh(["ffmpeg", "-y", "-v", "error", "-i", a.inp, "-vn", "-af",
        "volume=%.3fdB,aresample=192000,alimiter=limit=%.5f:level=false:attack=1:release=60:latency=1,aresample=48000"
        % (pre_gain, 10 ** ((a.tp - 1.5) / 20)), "-c:a", "pcm_s24le", "-ar", "48000", voice])
    miss = a.lufs - integrated(voice)
    if abs(miss) <= 0.1: break
    pre_gain += miss
nomusic = os.path.join(a.out_dir, a.name + "-nomusic-4k.mp4")
mux(a.inp, voice, nomusic)
outs = [nomusic]
bed_ok, bed_lines = True, []
if a.music:
    g = lambda db: 10 ** (db / 20)
    he = a.hook_end

    def pcm(path):
        """16 kHz mono float samples of an audio file, for the bed measurement"""
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, dtype=np.int16).astype(float)

    def under(v, b, t0, t1):
        """dB the bed sits under the voice over [t0, t1): energy over the 100 ms frames where the voice speaks"""
        i0, i1 = int(t0 * 10), int(t1 * 10)
        n = min(len(v), len(b)) // 1600
        if i1 > n: i1 = n
        if i1 - i0 < 5: return None
        fv = (v[: n * 1600].reshape(n, 1600) ** 2).mean(axis=1)[i0:i1]
        fb = (b[: n * 1600].reshape(n, 1600) ** 2).mean(axis=1)[i0:i1]
        sp = fv > fv.max() * 10 ** (-30 / 10)                       # speaking frames: within 30 dB of the loudest
        if sp.sum() < 3 or fb[sp].mean() <= 0: return None
        return 10 * math.log10(fv[sp].mean() / fb[sp].mean())

    def bed_mix(hdb, bdb):
        hg, bg = g(hdb), g(bdb)
        fmt = "aformat=sample_rates=48000:channel_layouts=stereo"
        tail = ("afade=t=out:st=%.3f:d=%.3f[bed];[bed][sc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350,asplit=2[duck][bout];"
                "[voice][duck]amix=inputs=2:duration=first:normalize=0[a]" % (max(0.0, dur - a.fade_out), a.fade_out))
        ins = ["-stream_loop", "-1", "-i", a.music]
        if a.hook_music:      # the hook track alone under the hook, rising hook-rise dB to its end, then crossfading into the main bed
            hv = "%.6f*pow(10,(-%.3f*(1-min(t,%.3f)/%.3f))/20)" % (hg, a.hook_rise, he, he)
            fc = ("[0:a]asplit=2[voice][sc];[2:a]%s,volume='%s':eval=frame,afade=t=in:d=1,afade=t=out:st=%.3f:d=%.3f,atrim=0:%.3f[hk];"
                  "[1:a]%s,volume=%.6f,afade=t=in:d=%.3f,adelay=%d:all=1[mn];[hk][mn]amix=inputs=2:duration=longest:normalize=0,%s"
                  % (fmt, hv, he, a.xfade, he + a.xfade, fmt, bg, a.xfade, int(he * 1000), tail))
            ins += ["-stream_loop", "-1", "-i", a.hook_music]
        else:
            vol = "if(lt(t,%.3f),%.5f,if(lt(t,%.3f),%.5f+(%.5f-%.5f)*(t-%.3f)/2,%.5f))" % (he, hg, he + 2, hg, bg, hg, he, bg)
            fc = "[0:a]asplit=2[voice][sc];[1:a]%s,volume='%s':eval=frame,afade=t=in:d=1,%s" % (fmt, vol, tail)
        mix, bedw = os.path.join(tmp, "mix.wav"), os.path.join(tmp, "bed.wav")
        sh(["ffmpeg", "-y", "-v", "error", "-i", nomusic] + ins + ["-filter_complex", fc,
            "-map", "[a]", "-t", "%.3f" % dur, "-c:a", "pcm_s24le", "-ar", "48000", mix,
            "-map", "[bout]", "-t", "%.3f" % dur, "-c:a", "pcm_s24le", "-ar", "48000", bedw])
        b = pcm(bedw)
        return mix, under(V, b, 1.0, he), under(V, b, he + 2, dur - a.fade_out - 1)

    V = pcm(nomusic)                                       # the voice exactly as it enters the mix
    withmusic = os.path.join(a.out_dir, a.name + "-4k.mp4")

    def in_master():
        """the bed as it plays in the finished master: master minus the no-music master, the voice gain-matched first
        (each master has its own loudnorm gain, and loudnorm can turn dynamic and squeeze the bed)"""
        m = pcm(withmusic); n = min(len(m), len(V)); m, v = m[:n], V[:n]
        gm = float(np.dot(m, v) / np.dot(v, v)); v = gm * v; b = m - v
        return under(v, b, 1.0, he), under(v, b, he + 2, dur - a.fade_out - 1)

    def step(hist, want):
        """next gain: one-for-one on the first miss, then the secant through the last two (under steady speech the
        ducking compresses hard: +4.9 dB of gain moved a hook bed only 0.9 dB), each step capped at 12 dB, gain <= +12"""
        g, u = hist[-1]
        if len(hist) > 1 and abs(u - hist[-2][1]) > 0.05:
            slope = (u - hist[-2][1]) / (g - hist[-2][0])          # dB under per dB of gain (negative)
            d = (want - u) / slope if slope < -0.02 else u - want
        else:
            d = u - want
        return min(12.0, g + max(-12.0, min(12.0, d)))

    hdb, bdb = a.hook_db, a.body_db
    hh, bh = [], []
    for rnd in range(6):                                   # mix, measure in the master, correct by the miss
        mix, _, _ = bed_mix(hdb, bdb)
        mux(nomusic, mix, withmusic)
        uh, ub = in_master()
        miss = [abs(u - w) for u, w in ((uh, a.hook_under), (ub, a.body_under)) if u is not None]
        if not miss or max(miss) <= a.bed_tol / 2: break
        if uh is not None and abs(uh - a.hook_under) > a.bed_tol / 2: hh.append((hdb, uh)); hdb = step(hh, a.hook_under)
        if ub is not None and abs(ub - a.body_under) > a.bed_tol / 2: bh.append((bdb, ub)); bdb = step(bh, a.body_under)
    for lab, u, want, gain in (("hook", uh, a.hook_under, hdb), ("body", ub, a.body_under, bdb)):
        if u is None:
            bed_lines.append("bed  %s: no speech to measure" % lab); continue
        ok = abs(u - want) <= a.bed_tol
        bed_ok &= ok
        bed_lines.append("%-4s bed %s %.1f dB under the voice in the master (target %.1f, gain %.1f dB)" % ("OK" if ok else "FAIL", lab, u, want, gain))
    outs.append(withmusic)

# ---- 4. measure
bad = False
for o in outs:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", o, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    summ = r[r.rindex("Summary:"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summ).group(1)); tp = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summ).group(1))
    nch = len(json.loads(sh(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", o]).stdout).get("chapters", []))
    ok_ch = nch == len(chapters)
    ok = abs(i - a.lufs) <= 0.5 and tp <= -1.0 and ok_ch
    bad |= not ok
    print("%-4s %s  %.1f LUFS, true peak %.1f dBFS, %d chapters" % ("OK" if ok else "FAIL", os.path.basename(o), i, tp, nch))
for line in bed_lines: print(line)
sys.exit(1 if bad or not bed_ok else 0)
