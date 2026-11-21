"""Generate every anYTrim brand asset from this one script.

Run it after changing a colour or a shape; the outputs are committed so
contributors never *need* to run it, but nothing is hand-edited either.

    .venv\\Scripts\\python.exe assets\\brand\\make_brand.py

Outputs (all written relative to the repository root):

    anytrim/ui/assets/anytrim.ico     app + installer icon, 16..256 px
    anytrim/ui/assets/mark-256.png    the mark alone, for the window header
    assets/icon-512.png               store/readme use
    assets/logo-dark.png              mark + wordmark on transparent (light text)
    assets/logo-light.png             same, dark text for light backgrounds
    docs/images/banner.png            wide hero image for the README

Design notes
------------
The mark is a play triangle with a vertical slice taken out of it: "press
play" plus "cut here", which is the whole product in one glyph. The slice is
erased rather than painted, so the tile's gradient shows through it.

Everything is drawn at 4x and downsampled with LANCZOS — cheaper than
hinting each size by hand, and sharp enough at 16 px.

The wordmark is "an-YT-rim" with YT in the brand red, because YT is the
point. It is rendered from Segoe UI Semibold, which ships with Windows.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
UI_ASSETS = ROOT / "anytrim" / "ui" / "assets"
ASSETS = ROOT / "assets"
DOC_IMAGES = ROOT / "docs" / "images"

# --- palette ---------------------------------------------------------------
# Deliberately close to the app's dark theme so the icon does not look like a
# different product from the window it opens.
TILE_TOP = (28, 33, 46)
TILE_BOT = (14, 17, 24)
RED_TOP = (255, 61, 90)
RED_BOT = (214, 18, 48)
INK_LIGHT = (244, 246, 250)
INK_DARK = (22, 26, 35)
MUTED_LIGHT = (150, 160, 178)
MUTED_DARK = (104, 114, 132)

SS = 4  # supersampling factor


def _vertical_gradient(size: tuple[int, int], top: tuple[int, int, int],
                       bottom: tuple[int, int, int]) -> Image.Image:
    """A w x h image fading from *top* to *bottom*."""
    w, h = size
    grad = Image.new("RGB", (1, h))
    px = grad.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(round(a + (b - a) * t) for a, b in zip(top, bottom))
    return grad.resize((w, h), Image.NEAREST)


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    """Segoe UI, with a couple of fallbacks so this runs off-Windows too."""
    names = (["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf"] if bold
             else ["segoeui.ttf", "arial.ttf"])
    for name in names:
        for folder in (Path("C:/Windows/Fonts"), Path("/usr/share/fonts")):
            hit = folder / name
            if hit.is_file():
                return ImageFont.truetype(str(hit), size)
    return ImageFont.load_default()


def draw_mark(size: int, *, tile: bool = True) -> Image.Image:
    """The icon: rounded tile, play triangle, one slice removed.

    With ``tile=False`` the triangle is returned on transparency, which is
    what the wordmark lockup uses.
    """
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))

    if tile:
        mask = Image.new("L", (n, n), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, n - 1, n - 1], radius=int(n * 0.225), fill=255)
        img.paste(_vertical_gradient((n, n), TILE_TOP, TILE_BOT), (0, 0), mask)

        # A one-pixel inner highlight stops the tile dissolving into a dark
        # background (the Windows taskbar, mostly).
        ImageDraw.Draw(img).rounded_rectangle(
            [0, 0, n - 1, n - 1], radius=int(n * 0.225),
            outline=(255, 255, 255, 28), width=max(1, int(n * 0.008)))

    # --- the play triangle, as a red gradient through a polygon mask ------
    cx = n * 0.47 if tile else n * 0.5
    half_h = n * (0.228 if tile else 0.30)
    left = n * (0.355 if tile else 0.22)
    right = n * (0.745 if tile else 0.80)
    tri = [(left, n * 0.5 - half_h), (left, n * 0.5 + half_h), (right, n * 0.5)]

    tri_mask = Image.new("L", (n, n), 0)
    tdraw = ImageDraw.Draw(tri_mask)
    tdraw.polygon(tri, fill=255)
    # Round the corners a touch: a stroke of the same polygon with a wide,
    # round-joined pen is the cheap way to do it in Pillow.
    tdraw.line(tri + [tri[0]], fill=255, width=int(n * 0.045), joint="curve")

    red = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    red.paste(_vertical_gradient((n, n), RED_TOP, RED_BOT), (0, 0), tri_mask)

    # --- the cut ----------------------------------------------------------
    # Erased, not painted, so whatever is behind the triangle shows through.
    slice_x = cx + n * (0.055 if tile else 0.06)
    slice_w = n * 0.052
    lean = n * 0.035                      # a slight lean reads as a blade
    ImageDraw.Draw(red).polygon(
        [(slice_x + lean, 0), (slice_x + slice_w + lean, 0),
         (slice_x + slice_w - lean, n), (slice_x - lean, n)],
        fill=(0, 0, 0, 0))

    img.alpha_composite(red)
    return img.resize((size, size), Image.LANCZOS)


def wordmark(height: int, ink: tuple[int, int, int],
             *, tagline: str | None = None,
             muted: tuple[int, int, int] = MUTED_LIGHT) -> Image.Image:
    """`an` + `YT` + `rim` lockup with the mark on the left."""
    mark_px = height
    gap = int(height * 0.28)
    fsize = int(height * 0.62)
    font = _font(fsize)
    tag_font = _font(int(height * 0.215), bold=False)

    parts = [("an", ink), ("YT", RED_TOP), ("rim", ink)]
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    widths = [probe.textlength(text, font=font) for text, _ in parts]
    text_w = int(sum(widths))
    tag_w = int(probe.textlength(tagline, font=tag_font)) if tagline else 0

    w = mark_px + gap + max(text_w, tag_w) + int(height * 0.1)
    h = int(height * 1.08)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.alpha_composite(draw_mark(mark_px), (0, (h - mark_px) // 2))

    draw = ImageDraw.Draw(img)
    # Optical centring: the wordmark sits a hair above true centre when a
    # tagline is present, so the pair reads as one block.
    baseline_y = (h - fsize * 1.32) / 2 - (height * 0.1 if tagline else 0)
    x = mark_px + gap
    for text, colour in parts:
        draw.text((x, baseline_y), text, font=font, fill=colour)
        x += probe.textlength(text, font=font)

    if tagline:
        draw.text((mark_px + gap + int(height * 0.02),
                   baseline_y + fsize * 1.28),
                  tagline, font=tag_font, fill=muted)
    return img


def banner(width: int = 1280, height: int = 400) -> Image.Image:
    """README hero: the lockup centred on the app's dark background."""
    img = Image.new("RGB", (width, height))
    img.paste(_vertical_gradient((width, height), (23, 28, 39), (12, 15, 21)))

    # A soft red glow behind the lockup so the panel is not flat. Drawn hard
    # and then blurred — stacked translucent ellipses band visibly.
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        [width * 0.5 - 330, height * 0.5 - 150,
         width * 0.5 + 330, height * 0.5 + 150],
        fill=(255, 61, 90, 46))
    img.paste(Image.alpha_composite(
        img.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(110))
    ).convert("RGB"))

    draw = ImageDraw.Draw(img, "RGBA")

    lock = wordmark(150, INK_LIGHT,
                    tagline="Download and losslessly clip video. For Windows.")
    img.paste(lock, ((width - lock.width) // 2,
                     (height - lock.height) // 2 - 10), lock)

    chip = _font(26, bold=False)
    note = "yt-dlp  +  FFmpeg  +  Qt     ·     no re-encoding, ever"
    tw = draw.textlength(note, font=chip)
    draw.text(((width - tw) / 2, height - 72), note, font=chip,
              fill=(132, 143, 163))
    return img


def main() -> None:
    for folder in (UI_ASSETS, ASSETS, DOC_IMAGES):
        folder.mkdir(parents=True, exist_ok=True)

    # --- the icon, every size Windows asks for ---------------------------
    sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [draw_mark(s) for s in sizes]
    frames[-1].save(UI_ASSETS / "anytrim.ico", format="ICO",
                    sizes=[(s, s) for s in sizes],
                    append_images=frames[:-1])
    draw_mark(256).save(UI_ASSETS / "mark-256.png")
    draw_mark(512).save(ASSETS / "icon-512.png")

    # --- wordmarks --------------------------------------------------------
    wordmark(128, INK_LIGHT).save(ASSETS / "logo-dark.png")
    wordmark(128, INK_DARK, muted=MUTED_DARK).save(ASSETS / "logo-light.png")

    banner().save(DOC_IMAGES / "banner.png")

    for path in (UI_ASSETS / "anytrim.ico", UI_ASSETS / "mark-256.png",
                 ASSETS / "icon-512.png", ASSETS / "logo-dark.png",
                 ASSETS / "logo-light.png", DOC_IMAGES / "banner.png"):
        print(f"  {path.relative_to(ROOT)}  "
              f"{path.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
