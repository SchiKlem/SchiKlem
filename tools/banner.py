import base64
import io
from pathlib import Path

import numpy as np
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image

NAME = "SchiKlem"
HERE = Path(__file__).resolve().parent
W, H = 1200, 440

LOOP = 14.0
DIVE, OUT, NAMED = 1.5, 2.3, 3.9  # ins Auge tauchen, aus dem Buchstaben heraus, Name steht
BACK, EYE = 11.8, 13.2            # zurück in den Buchstaben, wieder nur das Auge

EYE_R = 610
SMALL = 0.34  # so passt das ganze Auge ins Banner
BIG = 46      # so weit herangezoomt füllt der Stamm des „l“ das Bild


def uri(image, quality):
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=quality, method=6)
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode()


def eye():
    """auge.png mit sauberem runden Rand, die Pupille liegt danach genau im Nullpunkt."""
    image = Image.open(HERE / "auge.png").convert("RGBA")
    yy, xx = np.mgrid[0:image.height, 0:image.width]
    pixels = np.array(image)
    edge = np.clip((594 - np.hypot(xx - 622, yy - 621)) / 3, 0, 1) * 255
    pixels[..., 3] = np.minimum(pixels[..., 3], edge)
    s = EYE_R / 594
    href = uri(Image.fromarray(pixels, "RGBA").resize((1080, 1080), Image.LANCZOS), 80)
    return f'<image href="{href}" x="{-617 * s:.1f}" y="{-617 * s:.1f}" width="{image.width * s:.1f}" height="{image.height * s:.1f}"/>'


def lettering(width, center):
    font = TTFont(HERE / "DelaGothicOne-Regular.ttf")
    glyphs, cmap = font.getGlyphSet(), font.getBestCmap()
    x, placed = 0, []
    for char in NAME:
        glyph = glyphs[cmap[ord(char)]]
        placed.append((char, glyph, x))
        x += glyph.width - 14
    box = BoundsPen(glyphs)
    for _, glyph, gx in placed:
        glyph.draw(TransformPen(box, (1, 0, 0, 1, gx, 0)))
    x0, y0, x1, y1 = box.bounds
    s = width / (x1 - x0)
    ox, oy = center[0] - s * (x0 + x1) / 2, center[1] + s * (y0 + y1) / 2
    path, door = "", None
    for char, glyph, gx in placed:
        pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.1f}")
        glyph.draw(TransformPen(pen, (s, 0, 0, -s, ox + s * gx, oy)))
        path += pen.getCommands()
        if char == "l":
            own = BoundsPen(glyphs)
            glyph.draw(own)
            a, b, c, d = own.bounds
            door = (ox + s * (gx + (a + c) / 2), oy - s * (b + d) / 2)
    return path, door


def keyframes(name, steps):
    return f"@keyframes {name}{{" + "".join(f"{t / LOOP * 100:.4f}%{{{css}}}" for t, css in steps) + "}"


def ramp(t, start, end):
    return min(1, max(0, (t - start) / (end - start)))


def smooth(t, start, end):
    x = ramp(t, start, end)
    return x * x * (3 - 2 * x)


def turning():
    """Dreht immer langsam weiter und bei jeder Kamerafahrt schneller, pro Schleife genau zweimal herum."""
    n = 140
    speed = [1 + 5 * (smooth(t, DIVE - 0.3, OUT) - smooth(t, OUT, NAMED + 0.4) + smooth(t, BACK - 0.2, EYE - 0.2) - smooth(t, EYE - 0.2, LOOP)) for t in np.linspace(0, LOOP, n + 1)]
    angle = np.concatenate([[0], np.cumsum((np.array(speed[1:]) + speed[:-1]) / 2)])
    return [(LOOP * i / n, f"transform:rotate({angle[i] / angle[-1] * 720:.1f}deg)") for i in range(n + 1)]


def build():
    path, (dx, dy) = lettering(1096, (W / 2, H / 2))
    size, zoom = [(0, f"transform:scale({SMALL})")], [(0, f"transform:scale({BIG})")]
    for i in range(25):
        x = i / 24
        near = SMALL ** (1 - x * x * (3 - 2 * x))
        size.append((DIVE + (OUT + 0.1 - DIVE) * x, near))
        zoom.append((OUT + (NAMED - OUT) * x, BIG ** ((1 - x) ** 2.6)))
    for i in range(25):
        x = i / 24
        zoom.append((BACK + (EYE - BACK) * x, BIG ** (x ** 2.6)))
        size.append((EYE - 0.1 + (LOOP - EYE + 0.1) * x, SMALL ** (x * x * (3 - 2 * x))))
    size, zoom = ([step if isinstance(step[1], str) else (step[0], f"transform:scale({step[1]:.4f})") for step in steps] for steps in (size, zoom))
    css = [
        keyframes("size", size),
        keyframes("turn", turning()),
        keyframes("letters", zoom + [(LOOP, f"transform:scale({BIG})")]),
        # Im Namen wird das Schwarz zu dunklem Rot, sonst fehlen halbe Buchstaben.
        keyframes("lift", [(0, "opacity:0"), (OUT + 0.7, "opacity:0"), (NAMED, "opacity:1"), (BACK, "opacity:1"), (BACK + 0.9, "opacity:0"), (LOOP, "opacity:0")]),
    ]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{NAME}">
<title>{NAME}</title>
<style>{"".join(css)}
.size{{animation:size {LOOP}s linear infinite}}
.turn{{animation:turn {LOOP}s linear infinite}}
.lift{{mix-blend-mode:screen;animation:lift {LOOP}s linear infinite}}
.letters{{transform-origin:{dx:.1f}px {dy:.1f}px;animation:letters {LOOP}s linear infinite}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>
<defs><clipPath id="view"><rect width="{W}" height="{H}" rx="14"/></clipPath></defs>
<g clip-path="url(#view)"><rect width="{W}" height="{H}" fill="#0a0708"/>
<g transform="translate({W / 2} {H / 2})"><g class="size"><g class="turn">{eye()}<circle class="lift" r="{EYE_R}" fill="#4a0605"/></g></g></g>
<path class="letters" d="M-1200 -900V1300H2400V-900Z{path}" fill="#0a0708" stroke="#d81a12" stroke-width="2.5" vector-effect="non-scaling-stroke"/>
</g></svg>
"""
    target = HERE.parent / "assets" / "schiklem.svg"
    target.write_text(svg, encoding="utf-8")
    print(f"{target.name} {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    build()
