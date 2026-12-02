#!/usr/bin/env python3
"""Cut a person out of a video stretch with BiRefNet, loaded with the repo's own model code (never trust_remote_code).

  .venv/bin/python matte_video.py --in clip.mp4 --start 20 --dur 5 --out out_dir [--crop W:H:X:Y] [--model ZhengPeng7/BiRefNet-matting]

Writes out_dir/matte.mp4 (white = you, black = background, same size and fps as the stretch), out_dir/cutout.webm (VP9
with alpha: you on transparency, for a HyperFrames layer over a title) and out_dir/check.png (frame | matte | cutout
over magenta) to look at. Runs on Apple's GPU (MPS) when it is there, else CPU.
"""
import argparse, json, os, subprocess, sys
import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from models.birefnet import BiRefNet  # noqa: E402  the repo's own code

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--in", dest="inp", required=True)
ap.add_argument("--start", type=float, default=0.0)
ap.add_argument("--dur", type=float, default=5.0)
ap.add_argument("--out", required=True)
ap.add_argument("--crop", default="", help="ffmpeg crop W:H:X:Y applied first")
ap.add_argument("--model", default="ZhengPeng7/BiRefNet-matting")
ap.add_argument("--size", type=int, default=1024, help="the model's input size (square)")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

vf = ("crop=%s," % a.crop if a.crop else "") + "format=rgb24"
probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                                   "-of", "json", a.inp], capture_output=True, text=True, check=True).stdout)["streams"][0]
fps = probe["r_frame_rate"]
if a.crop:
    W, H = [int(v) for v in a.crop.split(":")[:2]]
else:
    W, H = probe["width"], probe["height"]
raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a.start), "-t", str(a.dur), "-i", a.inp, "-vf", vf, "-f", "rawvideo", "-"],
                     capture_output=True, check=True).stdout
frames = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
print("frames: %d at %dx%d" % (len(frames), W, H))

dev = "mps" if torch.backends.mps.is_available() else "cpu"
model = BiRefNet.from_pretrained(a.model, bb_pretrained=False).to(dev).eval()
mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 3, 1, 1)
std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 3, 1, 1)

mattes = np.zeros((len(frames), H, W), np.uint8)
with torch.no_grad():
    for i, fr in enumerate(frames):
        x = torch.from_numpy(fr).to(dev).permute(2, 0, 1)[None].float() / 255.0
        x = torch.nn.functional.interpolate(x, size=(a.size, a.size), mode="bilinear", align_corners=False)
        pred = model((x - mean) / std)[-1].sigmoid()
        pred = torch.nn.functional.interpolate(pred, size=(H, W), mode="bilinear", align_corners=False)
        mattes[i] = (pred[0, 0].clamp(0, 1) * 255).byte().cpu().numpy()
        if i % 30 == 0:
            print("frame %d/%d" % (i + 1, len(frames)), flush=True)

def encode(cmd, data):
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    p.stdin.write(data.tobytes()); p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg failed: %s" % " ".join(cmd))

encode(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "%dx%d" % (W, H), "-r", fps, "-i", "-",
        "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", os.path.join(a.out, "matte.mp4")], mattes)
rgba = np.concatenate([frames, mattes[..., None]], axis=3)
encode(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "%dx%d" % (W, H), "-r", fps, "-i", "-",
        "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "20", "-auto-alt-ref", "0", os.path.join(a.out, "cutout.webm")], rgba)

mid = len(frames) // 2
al = mattes[mid][..., None] / 255.0
over = (frames[mid] * al + np.array([255, 0, 255]) * (1 - al)).astype(np.uint8)
sheet = np.concatenate([frames[mid], np.repeat(mattes[mid][..., None], 3, 2), over], axis=1)
encode(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (sheet.shape[1], sheet.shape[0]), "-i", "-",
        "-frames:v", "1", os.path.join(a.out, "check.png")], sheet)
print("wrote", a.out, "(matte.mp4, cutout.webm, check.png) on", dev)
