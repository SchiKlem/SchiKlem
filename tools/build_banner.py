import base64
import io
import math
from pathlib import Path

import numpy as np
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageDraw, ImageFilter, ImageFont

NAME = "SchiKlem"
SPRUCH = "Non scholae sed vitae discimus"

W, H = 1200, 420
SONNE = (905, 188)
RADIUS = 112
NAME_X, NAME_Y, NAME_SIZE = 64, 232, 186
SPRUCH_X, SPRUCH_Y, SPRUCH_SIZE = 70, 298, 39

# Das K der Gotisch ist gespalten und liest sich wie "lK", deshalb kommt es aus der Schwesterschrift.
NAME_FONTS = {None: ("GrenzeGotisch.ttf", 600), "K": ("Grenze.ttf", 700)}

TOOLS = Path(__file__).resolve().parent
FONTS = TOOLS / "fonts"
ZIEL = TOOLS.parent / "assets" / "banner.svg"
rng = np.random.default_rng(1612)


# ---------- Rauschen ----------

def noise(h, w, beta, stretch=(1.0, 1.0)):
    """Nahtlos kachelbares Rauschen, Werte 0..1. Größeres beta = weicher."""
    fy = np.fft.fftfreq(h)[:, None] * h * stretch[0]
    fx = np.fft.rfftfreq(w)[None, :] * w * stretch[1]
    f = np.hypot(fy, fx)
    f[0, 0] = 1
    spectrum = np.fft.rfft2(rng.standard_normal((h, w))) / f ** (beta / 2)
    spectrum[0, 0] = 0
    n = np.fft.irfft2(spectrum, s=(h, w))
    lo, hi = np.percentile(n, [1, 99])
    return np.clip((n - lo) / (hi - lo), 0, 1)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def ramp(t, stops):
    pos = [p for p, _ in stops]
    return np.stack([np.interp(t, pos, [c[i] for _, c in stops]) for i in range(3)], -1)


def to_uri(rgb, alpha, quality):
    rgba = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 1) * 255]).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "WEBP", quality=quality, alpha_quality=80, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------- Bilder ----------

def fog(height, color, density, top):
    """Nebelstreifen: verwirbelt, seitlich kachelbar, nach oben auslaufend."""
    base = noise(height, W, 3.4, (1.6, 1.0))
    wx, wy = noise(height, W, 3.6), noise(height, W, 3.6)
    yy, xx = np.mgrid[0:height, 0:W]
    sx = (xx + (wx - 0.5) * 150).astype(int) % W
    sy = (yy + (wy - 0.5) * 70).astype(int) % height
    n = base[sy, sx]
    y = np.linspace(0, 1, height)[:, None]
    alpha = smooth(0.28, 0.95, n + (y - 0.5) * 0.55) * smooth(0, top, y) * density
    shade = (0.55 + 0.6 * n)[..., None]
    return to_uri(np.array(color)[None, None, :] * shade, alpha, 60)


def corona(size, reach, strength):
    """Strahlenkranz: Rauschen in Polarkoordinaten, stark radial gestreckt."""
    yy, xx = np.mgrid[0:size, 0:size] - (size - 1) / 2
    r = np.hypot(xx, yy) / RADIUS
    theta = (np.arctan2(yy, xx) / (2 * math.pi)) % 1

    ah, rw = 2048, 256
    fine, broad = noise(ah, rw, 2.0, (1.0, 14.0)), noise(ah, rw, 4.2, (1.0, 5.0))
    ti = (theta * ah).astype(int) % ah
    ri = np.clip((np.log(np.maximum(r, 1)) * 90).astype(int), 0, rw - 1)
    streak = 0.45 * fine[ti, ri] + 0.75 * broad[ti, ri]

    d = np.maximum(r - 1, 0)
    length = 0.10 + reach * streak ** 2.2
    light = np.exp(-d / length) * (0.35 + 0.9 * streak) + 0.55 * np.exp(-d / 0.05)
    light *= smooth(size / 2 / RADIUS, size / 2 / RADIUS * 0.72, r) * strength
    color = ramp(np.clip(light, 0, 1), [
        (0.0, (110, 10, 8)), (0.25, (178, 28, 14)), (0.5, (236, 88, 28)),
        (0.78, (255, 176, 92)), (1.0, (255, 240, 214)),
    ])
    return to_uri(color, np.clip(light, 0, 1) ** 0.85, 72)


def text_glow(starts):
    """Vorberechneter Schein hinter dem Namen, spart einen teuren Live-Filter."""
    mask = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(mask)
    for char, x in zip(NAME, starts):
        file, weight = NAME_FONTS.get(char, NAME_FONTS[None])
        font = ImageFont.truetype(str(FONTS / file), NAME_SIZE, layout_engine=ImageFont.Layout.BASIC)
        font.set_variation_by_axes([weight])
        draw.text((x, NAME_Y), char, font=font, fill=255, anchor="ls")
    wide = np.asarray(mask.filter(ImageFilter.GaussianBlur(26)), float) / 255
    near = np.asarray(mask.filter(ImageFilter.GaussianBlur(7)), float) / 255
    alpha = np.clip(wide * 0.75 + near * 0.4, 0, 0.8)
    rgb = np.broadcast_to(np.array([214, 46, 18], float), (H, W, 3))
    return to_uri(rgb, alpha, 50)


# ---------- Schrift als Pfade ----------

def load_font(file, weight):
    return instancer.instantiateVariableFont(TTFont(FONTS / file), {"wght": weight})


def glyphs(fonts, text, x, y, size):
    """Pfade der sichtbaren Zeichen, Startpositionen und Textende. fonts[None] ist der Standard."""
    result, starts = [], []
    for char in text:
        font = fonts.get(char, fonts[None])
        glyph_set = font.getGlyphSet()
        scale = size / font["head"].unitsPerEm
        g = font.getBestCmap()[ord(char)]
        starts.append(x)
        bounds = BoundsPen(glyph_set)
        glyph_set[g].draw(bounds)
        if bounds.bounds:
            pen = SVGPathPen(glyph_set, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
            glyph_set[g].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
            result.append(pen.getCommands())
        x += glyph_set[g].width * scale
    return result, starts, x


# ---------- Szene ----------

def ridge(base, height, beta):
    """Zerklüftete Bergkante als Silhouette."""
    n = noise(1, 512, beta)[0]
    pts = " ".join(f"L{i * W / 160:.0f} {base - n[i * 3] * height:.1f}" for i in range(161))
    return f"M0 {H} {pts} L{W} {H}Z"


def embers(count):
    out = []
    for _ in range(count):
        x, y = rng.uniform(380, 1190), rng.uniform(330, 425)
        dur = rng.uniform(9, 20)
        out.append(
            f'<circle class="e" cx="{x:.0f}" cy="{y:.0f}" r="{rng.uniform(0.9, 2.3):.1f}" '
            f'style="--x:{rng.uniform(-110, 40):.0f}px;--y:{-rng.uniform(170, 380):.0f}px;'
            f'animation-duration:{dur:.1f}s;animation-delay:{-rng.uniform(0, dur):.1f}s"/>'
        )
    return "".join(out)


def stars(count):
    out = []
    while len(out) < count:
        x, y = rng.uniform(0, W), rng.uniform(0, 250)
        if math.dist((x, y), SONNE) > RADIUS * 1.9:
            out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rng.uniform(0.5, 1.2):.1f}" opacity="{rng.uniform(0.15, 0.6):.2f}"/>')
    return "".join(out)


def fog_layer(uri, y, height, seconds, direction):
    images = "".join(f'<image href="{uri}" x="{x}" y="{y}" width="{W + 1}" height="{height}"/>' for x in (0, W))
    return (
        f'<g class="f" style="animation-duration:{seconds}s;animation-direction:{direction}">'
        f'{images}</g>'
    )


def build():
    name_fonts = {char: load_font(*spec) for char, spec in NAME_FONTS.items()}
    name, starts, name_end = glyphs(name_fonts, NAME, NAME_X, NAME_Y, NAME_SIZE)
    spruch, _, spruch_end = glyphs({None: load_font("Grenze-Italic.ttf", 400)}, SPRUCH, SPRUCH_X, SPRUCH_Y, SPRUCH_SIZE)
    print(f"Name endet bei x={name_end:.0f}, Spruch bei x={spruch_end:.0f}, Korona beginnt bei x={SONNE[0] - RADIUS}")

    # Das Licht kommt von der Sonne rechts, also glüht der letzte Buchstabe zuerst auf.
    n = len(name)
    name_svg = "".join(f'<path class="n" style="animation-delay:{1.3 + (n - 1 - i) * 0.17:.2f}s" d="{d}"/>' for i, d in enumerate(name))
    spruch_svg = "".join(f'<path class="s" style="animation-delay:{3.5 + i * 0.065:.2f}s" d="{d}"/>' for i, d in enumerate(spruch))

    cx, cy = SONNE
    size = 660
    box = f'x="{cx - size / 2:.0f}" y="{cy - size / 2:.0f}" width="{size}" height="{size}"'
    bead = (cx + RADIUS * math.cos(math.radians(-38)), cy + RADIUS * math.sin(math.radians(-38)))

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{NAME}. {SPRUCH}">
<title>{NAME}. {SPRUCH}</title>
<style>
.c{{transform-origin:{cx}px {cy}px;animation:spin 260s linear infinite}}
.c2{{animation-duration:190s;animation-direction:reverse}}
.k{{animation:show 2.6s ease-out backwards}}
.b{{transform-origin:{bead[0]:.0f}px {bead[1]:.0f}px;animation:flare 7s ease-in-out infinite}}
.f{{animation:drift linear infinite}}
.e{{fill:#ff7a32;animation:rise linear infinite}}
.n{{fill:#f2e4d5;animation:ignite 1.9s ease-out backwards}}
.g{{animation:show 2.4s 1.8s ease-out backwards,breathe 8s 4.2s ease-in-out infinite}}
.s{{fill:#d9b8a2;animation:show .5s ease-out backwards}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
@keyframes show{{from{{opacity:0}}}}
@keyframes flare{{0%,100%{{opacity:.75;transform:scale(.88)}}50%{{opacity:1;transform:scale(1.12)}}}}
@keyframes drift{{to{{transform:translateX(-{W}px)}}}}
@keyframes rise{{0%{{opacity:0;transform:none}}12%{{opacity:.95}}60%{{opacity:.6}}100%{{opacity:0;transform:translate(var(--x),var(--y))}}}}
@keyframes ignite{{0%{{fill:#1c0807}}45%{{fill:#e2481c}}70%{{fill:#ffc58a}}}}
@keyframes breathe{{50%{{opacity:.62}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.e{{opacity:.5}}}}
</style>
<defs>
<clipPath id="r"><rect width="{W}" height="{H}" rx="14"/></clipPath>
<radialGradient id="sky" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy}" r="820"><stop offset="0" stop-color="#5a120c"/><stop offset=".3" stop-color="#330a09"/><stop offset=".65" stop-color="#170606"/><stop offset="1" stop-color="#0b0405"/></radialGradient>
<radialGradient id="lit" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy + 250}" r="360"><stop offset="0" stop-color="#ff5a24" stop-opacity=".26"/><stop offset="1" stop-color="#ff5a24" stop-opacity="0"/></radialGradient>
<radialGradient id="bead"><stop offset="0" stop-color="#fff"/><stop offset=".14" stop-color="#fff6e6"/><stop offset=".26" stop-color="#ffd09a" stop-opacity=".62"/><stop offset=".5" stop-color="#ff9a55" stop-opacity=".2"/><stop offset="1" stop-color="#ff6a2a" stop-opacity="0"/></radialGradient>
</defs>
<g clip-path="url(#r)">
<rect width="{W}" height="{H}" fill="url(#sky)"/>
<g fill="#ffd9c0">{stars(46)}</g>
<g class="k"><image class="c" href="{corona(size, 1.15, 1.0)}" {box}/><image class="c c2" href="{corona(size, 0.8, 0.75)}" {box}/></g>
<circle cx="{cx}" cy="{cy}" r="{RADIUS}" fill="#070304"/>
<g class="k"><circle class="b" cx="{bead[0]:.1f}" cy="{bead[1]:.1f}" r="64" fill="url(#bead)"/></g>
<path d="{ridge(372, 62, 2.6)}" fill="#1a0707"/>
{fog_layer(fog(230, (176, 46, 30), 0.62, 0.6), 190, 230, 95, "normal")}
<path d="{ridge(412, 58, 2.4)}" fill="#0d0405"/>
<rect width="{W}" height="{H}" fill="url(#lit)"/>
{embers(26)}
<image class="g" href="{text_glow(starts)}" width="{W}" height="{H}"/>
{name_svg}
{spruch_svg}
{fog_layer(fog(150, (120, 26, 20), 0.6, 0.75), 270, 150, 58, "reverse")}
</g>
</svg>
"""
    ZIEL.parent.mkdir(exist_ok=True)
    ZIEL.write_text(svg, encoding="utf-8")
    print(f"{ZIEL} geschrieben, {ZIEL.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    build()
