#!/usr/bin/env python3
"""tella-pull-source.py: download a Tella raw recording (camera+mic or screen) from the signed HLS URL
that the Tella MCP's `list_sources` returns, into a local MP4 (and optionally a 16 kHz mono WAV).

Tella's master playlist points at relative audio/video playlists and segments; the signed query string
has to travel with every one of them, which ffmpeg's HLS demuxer does not do (hence the "no stream" error).
This script fetches playlists and segments itself, appends the query, concatenates the fragments and
remuxes with ffmpeg (stream copy, so the 720p HEVC camera or the screen capture arrive untouched).

Usage:
  python3 tella-pull-source.py --url "<m3u8 url>" --out videos/<project>/tella/camera.mp4 [--wav audio-raw.wav]
  python3 tella-pull-source.py --url-file cam-url.txt --out camera.mp4     # URL read from a file (safer than pasting)
"""
import argparse, os, re, subprocess, sys, tempfile, urllib.parse, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--url"); ap.add_argument("--url-file")
ap.add_argument("--out", required=True, help="output .mp4 (stream copy)")
ap.add_argument("--wav", help="also write a 16 kHz mono WAV for the cut stage / Parakeet")
ap.add_argument("--audio-only", action="store_true", help="skip the video rendition (faster when only the WAV is needed)")
ap.add_argument("--allow-host", action="append", default=[], help="also accept this https host (and its subdomains) for this run")
args = ap.parse_args()
url = args.url or open(args.url_file).read().strip()
if not url: sys.exit("no URL")
split = urllib.parse.urlsplit(url)
base = split.scheme + "://" + split.netloc + split.path.rsplit("/", 1)[0] + "/"
query = split.query

class WebOnlyRedirect(urllib.request.HTTPRedirectHandler):
    # the default handler also follows a redirect to ftp://, which would get past get()'s scheme check
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme not in ("https", "http"):
            sys.exit("refusing redirect to non-http(s) URL: %s" % newurl.split("?")[0][:120])
        return super().redirect_request(req, fp, code, msg, headers, newurl)
web = urllib.request.build_opener(WebOnlyRedirect)
def get(u):
    # playlists may name any URI; urlopen would also read file:// (a local file spliced into the MP4), so web only
    if urllib.parse.urlsplit(u).scheme not in ("https", "http"): sys.exit("refusing non-http(s) URL in playlist: %s" % u.split("?")[0][:120])
    with web.open(u, timeout=120) as r: return r.read()
def signed(rel):
    if rel.startswith("http"): full = rel
    else: full = urllib.parse.urljoin(base, rel)
    return full + ("&" if "?" in full else "?") + query

# The signed query string rides on every playlist and segment request, so a playlist naming another host would hand it
# the token. Only https on Tella's own domains (tella.tv, and tella.com where Tella's docs live) is fetched. Tella's docs
# do not name the HLS media host: if it is a CDN domain, the refusal names it and --allow-host accepts it for a run.
TELLA_HOSTS = ("tella.tv", "tella.com")

def tella_url_ok(u, extra=()):
    p = urllib.parse.urlsplit(u)
    h = (p.hostname or "").lower().rstrip(".")
    return p.scheme == "https" and any(h == d or h.endswith("." + d) for d in TELLA_HOSTS + tuple(x.lower() for x in extra))

def refuse(u, what=""):
    sys.exit("refusing %s%s: not https on a Tella host (%s); --allow-host adds one" % (what, u.split("?")[0][:120], ", ".join(TELLA_HOSTS)))

class TellaRedirects(urllib.request.HTTPRedirectHandler):     # a redirect is checked like any other URL before it is followed
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        if not tella_url_ok(newurl, args.allow_host): refuse(newurl, "redirect to ")
        return super().redirect_request(req, fp, code, msg, hdrs, newurl)
urllib.request.install_opener(urllib.request.build_opener(TellaRedirects))

_fetch = get
def get(u):
    if not tella_url_ok(u, args.allow_host): refuse(u)
    return _fetch(u)

master = get(url).decode()
audio_uri, video_uri = None, None
lines = master.splitlines()
for i, ln in enumerate(lines):
    if ln.startswith("#EXT-X-MEDIA") and "TYPE=AUDIO" in ln:
        m = re.search(r'URI="([^"]+)"', ln); audio_uri = m.group(1) if m else audio_uri
    if ln.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines) and not lines[i + 1].startswith("#"):
        video_uri = video_uri or lines[i + 1].strip()
if not audio_uri and not video_uri:   # a media playlist, not a master
    video_uri = url

def pull(rel, dest):
    pl = get(signed(rel)).decode()
    pbase = urllib.parse.urljoin(base, rel).rsplit("/", 1)[0] + "/"
    parts = []
    for ln in pl.splitlines():
        if ln.startswith("#EXT-X-MAP"):
            m = re.search(r'URI="([^"]+)"', ln); parts.append(urllib.parse.urljoin(pbase, m.group(1)))
        elif ln and not ln.startswith("#"):
            parts.append(urllib.parse.urljoin(pbase, ln.strip()))
    with open(dest, "wb") as f:
        for n, p in enumerate(parts):
            f.write(get(p + ("&" if "?" in p else "?") + query))
            if n % 20 == 0: print("  %s: %d/%d" % (os.path.basename(dest), n + 1, len(parts)), file=sys.stderr)
    return dest

tmp = tempfile.mkdtemp(prefix="tella-pull-")
import atexit, shutil; atexit.register(shutil.rmtree, tmp, True)   # the fragments are the recording: never leave them in the temp folder
inputs = []
if audio_uri: inputs.append(pull(audio_uri, os.path.join(tmp, "audio.bin")))
if video_uri and not args.audio_only: inputs.append(pull(video_uri, os.path.join(tmp, "video.bin")))
os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
cmd = ["ffmpeg", "-y", "-v", "error"]
for i in inputs: cmd += ["-i", i]
cmd += ["-map", "0:a:0?"] if audio_uri else []
if video_uri and not args.audio_only: cmd += ["-map", "%d:v:0" % (len(inputs) - 1)]
cmd += ["-c", "copy", "-movflags", "+faststart", args.out]
subprocess.run(cmd, check=True)
if args.wav:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", args.out, "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", args.wav], check=True)
probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", args.out], capture_output=True, text=True).stdout.strip()
print("-> %s (%s s)%s" % (args.out, probe, (" + " + args.wav) if args.wav else ""))
