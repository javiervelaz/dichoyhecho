"""Genera el kit de marca de Dicho y Hecho: SVG con el texto convertido a trazos + PNG por red.
Uso: python3 brand/make_brand.py <fuente-inter-900.woff> <carpeta-salida>
Requiere fonttools y rsvg-convert, más ImageMagick para el favicon.ico."""
import subprocess, sys, os
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

BLK, RED, WHT, LIGHT = "#0a0a0a", "#e30613", "#ffffff", "#f5f5f5"
font = TTFont(sys.argv[1]); OUT = sys.argv[2]
os.makedirs(f"{OUT}/svg", exist_ok=True); os.makedirs(f"{OUT}/png", exist_ok=True)
gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
CAP = font["OS/2"].sCapHeight  # 1490 en Inter
TRACK = -0.02 * font["head"].unitsPerEm

def word(text, x0, fill):
    """Trazos de una palabra con la base en y=CAP (coordenadas SVG, y hacia abajo)."""
    out, x = [], x0
    for ch in text:
        g = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (1, 0, 0, -1, x, CAP)))
        out.append(f'<path d="{pen.getCommands()}" fill="{fill}"/>')
        x += hmtx[g][0] + TRACK
    return "".join(out), x - TRACK

def bolt(x, h, cy):
    s = h / 100; w = 50 * s; y = cy - h / 2
    d = "M32 0 L4 58 H24 L16 100 L46 38 H26 Z"
    return f'<g transform="translate({x:.1f} {y:.1f}) scale({s:.3f})"><path d="{d}" fill="{RED}"/></g>', w

def wordmark(fg):
    """DICHO ⚡ HECHO. Devuelve (markup, ancho, alto, desborde) en unidades de fuente."""
    gap = 0.12 * 2048
    a, x = word("DICHO", 0, fg)
    bh = CAP * 1.35
    b, bw = bolt(x + gap, bh, CAP / 2)
    c, x2 = word("HECHO", x + gap + bw + gap, fg)
    over = (bh - CAP) / 2
    return a + b + c, x2, CAP, over

def svg(w, h, body, bg=None, vb=None):
    vb = vb or f"0 0 {w} {h}"
    rect = f'<rect width="100%" height="100%" fill="{bg}"/>' if bg else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="{w}" height="{h}">{rect}{body}</svg>'

def place_wordmark(W, H, width_frac, fg, bg):
    m, mw, mh, over = wordmark(fg)
    s = W * width_frac / mw
    tx, ty = (W - mw * s) / 2, (H - mh * s) / 2
    return svg(W, H, f'<g transform="translate({tx:.1f} {ty:.1f}) scale({s:.5f})">{m}</g>', bg)

def icon_body(ring=WHT, accent=RED):
    # lupa blanca (aro + mango) con rayo rojo; centrada ópticamente en 0..100
    return (f'<g transform="translate(-0.75 -0.75)"><circle cx="43" cy="43" r="29" fill="none" stroke="{ring}" stroke-width="10"/>'
            f'<line x1="62" y1="62" x2="86" y2="86" stroke="{ring}" stroke-width="13"/><circle cx="86" cy="86" r="6.5" fill="{ring}"/>'
            f'<path d="M48 22 L33 47 H43 L38 64 L54 39 H44 Z" fill="{accent}"/></g>')

def icon(size, bg=BLK, scale=0.78, ring=WHT):
    pad = (1 - scale) / 2 * 100
    vb = f"{-pad:.2f} {-pad:.2f} {100 + 2 * pad:.2f} {100 + 2 * pad:.2f}"
    return svg(size, size, icon_body(ring), None, vb).replace(">", f'><rect x="{-pad}" y="{-pad}" width="{100+2*pad}" height="{100+2*pad}" fill="{bg}"/>', 1) if bg else svg(size, size, icon_body(ring), None, vb)

def write(name, content):
    p = f"{OUT}/svg/{name}.svg"; open(p, "w").write(content); return p

def png(svgpath, name, w, h=None):
    h = h or w
    subprocess.run(["rsvg-convert", "-w", str(w), "-h", str(h), "-o", f"{OUT}/png/{name}.png", svgpath], check=True)

# --- Logo horizontal ---
m, mw, mh, over = wordmark(WHT)
pad = 0.06 * mw
for nm, fg, bg in [("logo-horizontal-negro", WHT, BLK), ("logo-horizontal-claro", BLK, LIGHT),
                   ("logo-horizontal-transparente-blanco", WHT, None), ("logo-horizontal-transparente-negro", BLK, None)]:
    mm, *_ = wordmark(fg)
    W, H = mw + 2 * pad, mh + 2 * over + 2 * pad
    body = f'<g transform="translate({pad:.1f} {pad + over:.1f})">{mm}</g>'
    p = write(nm, svg(W, H, body, bg).replace(f'width="{W}" height="{H}"', f'width="{W/10:.0f}" height="{H/10:.0f}"'))
    png(p, f"{nm}-2000", 2000, round(2000 * H / W))

# --- Ícono ---
write("icono-negro", icon(512))
write("icono-transparente", icon(512, bg=None, scale=1.0))
write("favicon", icon(64, scale=0.9))
perfiles = {"perfil-1080": 1080, "youtube-perfil-800": 800, "tiktok-perfil-720": 720, "instagram-perfil-320": 320}
for nm, s in perfiles.items(): png(f"{OUT}/svg/icono-negro.svg", nm, s)
png(f"{OUT}/svg/icono-transparente.svg", "youtube-marca-de-agua-150", 150)

# --- Web ---
for nm, s in {"favicon-16": 16, "favicon-32": 32, "favicon-48": 48, "apple-touch-icon-180": 180, "web-icono-192": 192, "web-icono-512": 512}.items():
    png(f"{OUT}/svg/favicon.svg" if s <= 48 else f"{OUT}/svg/icono-negro.svg", nm, s)
subprocess.run(["convert", f"{OUT}/png/favicon-16.png", f"{OUT}/png/favicon-32.png", f"{OUT}/png/favicon-48.png", f"{OUT}/png/favicon.ico"], check=True)
png(write("og-image", place_wordmark(1200, 630, 0.72, WHT, BLK)), "web-og-image-1200x630", 1200, 630)

# --- YouTube banner: 2560x1440; la zona segura (todo dispositivo) es 1546x423 al centro ---
png(write("youtube-banner", place_wordmark(2560, 1440, 1546 * 0.82 / 2560, WHT, BLK)), "youtube-banner-2560x1440", 2560, 1440)
print("Kit generado en", OUT)
