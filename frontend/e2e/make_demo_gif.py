"""Turn the frames captured by demo-gif.spec.ts into an optimized GIF.

Usage: python make_demo_gif.py <frames_dir> <out.gif>

Each frame is a PNG named by its capture time in milliseconds, so frame durations follow real time.
The frames are scaled down, identical neighbours are merged, and every frame is mapped to one shared
palette without dithering: the UI is flat colour, so this stays sharp and compresses well. If the
result is over the size budget, it is rebuilt smaller with fewer colours.
"""
import io
import sys
from pathlib import Path

from PIL import Image

BUDGET = 8 * 1024 * 1024          # bytes; GitHub shows larger GIFs, but they load slowly
ATTEMPTS = [(960, 128), (880, 96), (800, 64)]   # (width, colours), tried in order
LAST_FRAME_MS = 2500


def load(frames_dir: Path) -> list[tuple[Image.Image, int]]:
    files = sorted(frames_dir.glob("*.png"))
    if len(files) < 2:
        raise SystemExit(f"no frames in {frames_dir}")
    times = [int(f.stem) for f in files]
    out = []
    for i, f in enumerate(files):
        ms = times[i + 1] - times[i] if i + 1 < len(files) else LAST_FRAME_MS
        out.append((Image.open(f).convert("RGB"), ms))
    return out


def build(frames: list[tuple[Image.Image, int]], width: int, colours: int) -> tuple[bytes, int, float]:
    w0, h0 = frames[0][0].size
    size = (width, round(h0 * width / w0))
    scaled: list[list] = []
    for img, ms in frames:
        small = img.resize(size, Image.Resampling.LANCZOS)
        if scaled and small.tobytes() == scaled[-1][0].tobytes():
            scaled[-1][1] += ms                      # unchanged screen: extend the previous frame
        else:
            scaled.append([small, ms])

    # One palette for the whole animation, from a sample of frames across it.
    step = max(1, len(scaled) // 12)
    sample = [f[0] for f in scaled[::step]]
    sheet = Image.new("RGB", (size[0], size[1] * len(sample)))
    for i, img in enumerate(sample):
        sheet.paste(img, (0, i * size[1]))
    palette = sheet.quantize(colors=colours, method=Image.Quantize.MEDIANCUT)

    images = [img.quantize(palette=palette, dither=Image.Dither.NONE) for img, _ in scaled]
    # Browsers treat GIF delays under 20 ms as 100 ms, so keep every delay at 40 ms or more.
    durations = [max(40, round(ms / 10) * 10) for _, ms in scaled]
    buf = io.BytesIO()
    images[0].save(buf, format="GIF", save_all=True, append_images=images[1:], duration=durations,
                   loop=0, optimize=False, disposal=1)
    return buf.getvalue(), len(images), sum(durations) / 1000


def main() -> None:
    frames_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    frames = load(frames_dir)
    for width, colours in ATTEMPTS:
        data, n, seconds = build(frames, width, colours)
        print(f"{width}px, {colours} colours: {len(data) / 1e6:.2f} MB, {n} frames, {seconds:.1f} s")
        if len(data) <= BUDGET:
            break
    out.write_bytes(data)
    print(f"wrote {out} ({len(data) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
