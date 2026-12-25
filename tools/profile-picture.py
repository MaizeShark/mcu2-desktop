#!/usr/bin/env python3
"""profile-picture.py SRC OUT: the driver profile picture the car shows in its top bar.

Without a Tesla account the car shows the local profile's picture,
usr/tesla/UI/assets/{day,night}/profile/local_profile_pic.png (40x40). This turns any picture
into that: a centered square, round (transparent corners, like the account pictures), 40x40.
Pillow if it's there, else ImageMagick. ./tesla build-image --profile-picture installs it.
"""
import os
import shutil
import subprocess
import sys

SIZE = 40
SCALE = 4  # draw the circle bigger, then shrink: smooth edge


def with_pillow(src, out):
    from PIL import Image, ImageDraw, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
    side = min(im.size)
    left, top = (im.width - side) // 2, (im.height - side) // 2
    big = im.crop((left, top, left + side, top + side)).resize((SIZE * SCALE,) * 2, Image.LANCZOS)
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big.width - 1, big.height - 1), fill=255)
    big.putalpha(Image.composite(big.getchannel("A"), mask, mask))
    big.resize((SIZE, SIZE), Image.LANCZOS).save(out, "PNG")


def with_magick(src, out):
    tool = shutil.which("magick") or shutil.which("convert")
    if not tool:
        sys.exit("profile-picture: needs Pillow (python3-pillow) or ImageMagick")
    b = SIZE * SCALE
    subprocess.run([tool, src + "[0]", "-auto-orient", "-resize", "%dx%d^" % (b, b), "-gravity", "center",
                    "-extent", "%dx%d" % (b, b),
                    "(", "+clone", "-alpha", "off", "-fill", "black", "-colorize", "100", "-fill", "white",
                    "-draw", "circle %d,%d %d,0" % (b // 2, b // 2, b // 2), ")",
                    "-alpha", "off", "-compose", "CopyOpacity", "-composite", "-resize", "%dx%d" % (SIZE, SIZE),
                    "PNG32:" + out], check=True)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__.strip().splitlines()[0])
    src, out = sys.argv[1:]
    if not os.path.isfile(src):
        sys.exit("profile-picture: no such file: %s" % src)
    try:
        import PIL  # noqa: F401
    except ImportError:
        with_magick(src, out)
    else:
        try:
            with_pillow(src, out)
        except OSError as e:
            sys.exit("profile-picture: can't read %s: %s" % (src, e))


if __name__ == "__main__":
    main()
