"""Zine / show-flyer renderer: photocopied photos, torn edges, taped prints, one red accent, Pirata headlines.

usage: python tools/render_zine.py posts/<post>.py out/<post>
Slide keys:
  layout  poster | print | art | type | sheet
  title   headline (Pirata One, auto-fit to width; `size` = max px)
  text    body copy (Archivo Narrow Bold)
  red     one short line in the accent colour (date, handle, link to the previous artist)
  items   list of (left, right) rows, for tracklists / lineups
  img     photo (poster/print) or cover art (art); `pos` = object-position; `imgs` = list for sheet
  flip    poster: photo at the bottom, title on top. print: tilt the other way
  mark    one vector element: wire | star | arrow | underline
  wave    False = plain ink/paper background (default True: house wavy gradient, forces dark)
  dark    print/type: dark background instead of paper
"""
import html, os, random, runpy, subprocess, sys, tempfile

from render_slides import W, H, CHROME, ROOT, FONT_DIR, GRAIN

INK, PAPER, RED = "#111111", "#e6e6e3", "#d63a2b"
M = 76  # outer margin

CSS = f"""
@font-face{{font-family:T;src:url("file:///{FONT_DIR}/PirataOne-Regular.ttf")}}
@font-face{{font-family:B;font-weight:100 900;src:url("file:///{FONT_DIR}/ArchivoNarrow.ttf")}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{W}px;height:{H}px;overflow:hidden;font-family:B,"Arial Narrow",Arial,sans-serif;font-weight:700}}
.s{{position:relative;width:{W}px;height:{H}px;overflow:hidden}}
.brand{{position:absolute;left:{M}px;top:58px;z-index:5;font-family:T;font-size:46px;line-height:1}}
.body{{position:absolute;left:{M}px;right:{M}px;z-index:3}}
h2{{font-family:T;font-weight:400;line-height:.84;white-space:pre;width:100%}}
h2 span{{-webkit-box-decoration-break:clone;box-decoration-break:clone}}
p{{font-size:46px;line-height:1.16;margin-top:30px;max-width:880px}}
.red{{color:{RED};font-size:46px;line-height:1.1;margin-top:26px}}
.red:first-child{{margin:0 0 18px}}
table{{width:100%;border-collapse:collapse;margin-top:34px}}
td{{font-size:50px;line-height:1.08;padding:9px 0;vertical-align:baseline}}
td+td{{text-align:right;color:{RED};white-space:nowrap;padding-left:30px}}
.bw{{filter:grayscale(1) contrast(1.3) brightness(1.03)}}
.ul{{background:UL no-repeat left 92%/100% .16em;padding-bottom:.08em}}
td.big{{font-size:66px;line-height:1}}
.grain{{position:absolute;inset:0;z-index:6;background:url("{GRAIN}");opacity:.3;mix-blend-mode:overlay;pointer-events:none}}
.tape{{position:absolute;width:230px;height:62px;background:rgba(236,232,214,.78);z-index:4;
       box-shadow:0 1px 3px rgba(40,40,40,.25)}}
.wv .red,.wv td+td{{color:#f4b9ad}}
.wv h2,.wv .brand{{text-shadow:0 7px 0 rgba(0,0,0,.5),0 12px 34px rgba(0,0,0,.7)}}
.wv p,.wv .red,.wv td{{text-shadow:0 3px 0 rgba(0,0,0,.55),0 5px 20px rgba(0,0,0,.65)}}
.mark{{position:absolute;z-index:2;pointer-events:none}}
"""

FIT_JS = """document.fonts.ready.then(() => document.querySelectorAll('h2[data-fit]').forEach(el => {
  let s = +el.dataset.fit; el.style.fontSize = s + 'px';
  while (el.scrollWidth > el.clientWidth + 1 && s > 60) { s -= 4; el.style.fontSize = s + 'px'; }
})).then(() => { const f = document.querySelector('img.flip'); if (!f) return;
  const top = document.querySelector('.body').getBoundingClientRect().bottom + 50;
  f.style.top = top + 'px'; f.style.height = (innerHeight - top) + 'px'; });"""

UNDERLINE = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 30' "
             "preserveAspectRatio='none'><path d='M4 20 C80 8 170 26 250 14 S360 10 396 16' fill='none' "
             "stroke='%23d63a2b' stroke-width='9' stroke-linecap='round'/></svg>\")")


def torn(h, seed, top=False):
    """CSS clip-path polygon for a box of height h with one ripped edge (bottom, or top if top=True)."""
    rnd = random.Random(seed)
    edge, x = [], 0
    while x < W:
        d = rnd.uniform(0, 26)
        edge.append((x, d if top else h - d))
        x += rnd.uniform(10, 34)
    edge.append((W, rnd.uniform(0, 26) if top else h - rnd.uniform(0, 26)))
    pts = edge + [(W, 4000), (0, 4000)] if top else [(0, 0), (W, 0)] + edge[::-1]
    return "polygon(" + ",".join(f"{a:.0f}px {b:.0f}px" for a, b in pts) + ")"


def wire_svg(width, seed):
    rnd = random.Random(seed)
    strand = lambda ph: "M0 {:.1f}".format(30 + 6 * ph) + "".join(
        f" Q{k * 30 - 15} {30 + (-8 if k % 2 else 8) * ph} {k * 30} {30 + 6 * ph * (-1 if k % 2 else 1)}"
        for k in range(1, width // 30 + 2))
    barbs = "".join(f"M{x - 12} {14 + rnd.uniform(-3, 3):.0f}L{x + 12} 46M{x + 12} 14L{x - 12} 46"
                    for x in range(45, width, 140))
    return (f'<svg width="{width}" height="60" viewBox="0 0 {width} 60"><g fill="none" stroke="currentColor" '
            f'stroke-linecap="round"><path stroke-width="3.2" d="{strand(1)}"/><path stroke-width="3.2" d="{strand(-1)}"/>'
            f'<path stroke-width="4" d="{barbs}"/></g></svg>')


def star_svg(size, n=14):
    import math
    p = []
    for k in range(n * 2):
        r = 50 if k % 2 == 0 else 31
        t = math.pi * k / n
        p.append(f"{50 + r * math.cos(t):.1f},{50 + r * math.sin(t):.1f}")
    return f'<svg width="{size}" height="{size}" viewBox="0 0 100 100"><polygon fill="{RED}" points="{" ".join(p)}"/></svg>'


CSS = CSS.replace("UL", UNDERLINE)

ARROW = (f'<svg width="190" height="220" viewBox="0 0 190 220"><g fill="none" stroke="{RED}" stroke-width="9" '
         'stroke-linecap="round" stroke-linejoin="round"><path d="M40 10 C150 30 170 110 100 190"/>'
         '<path d="M62 160 L100 192 L126 148"/></g></svg>')


def wave_svg(seed):
    """Background: a diagonal ink/red gradient warped into liquid waves (turbulence + displacement)."""
    stops = [(0, INK), (.16, "#1a0a08"), (.24, "#9b271d"), (.3, "#1a0a08"), (.46, INK), (.55, RED), (.62, "#3a0f0b"),
             (.74, INK), (.82, "#7a1d15"), (.88, "#1a0a08"), (1, INK)]
    g = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return (f'<svg class="wave" width="{W}" height="{H}" style="position:absolute;left:0;top:0;z-index:0">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">{g}</linearGradient>'
            f'<filter id="w" x="-20%" y="-20%" width="140%" height="140%">'
            f'<feTurbulence type="fractalNoise" baseFrequency=".0022 .006" numOctaves="2" seed="{seed}"/>'
            f'<feDisplacementMap in="SourceGraphic" scale="380" xChannelSelector="R" yChannelSelector="G"/></filter></defs>'
            f'<rect x="-300" y="-300" width="{W + 600}" height="{H + 600}" fill="url(#g)" filter="url(#w)"/></svg>')


def slide_html(s, i):
    e = lambda t: html.escape(t).replace("\n", "<br>")
    url = lambda p: "file:///" + os.path.join(ROOT, p).replace("\\", "/")
    lay, mark, seed = s["layout"], s.get("mark"), i * 31 + len(s.get("title", ""))
    wave = s.get("wave", True)  # house style: wavy ink/red background on every slide unless wave=False
    dark = True if wave else s.get("dark", lay in ("poster", "art", "sheet"))
    bg, fg = (INK, PAPER) if dark else (PAPER, INK)
    size = s.get("size", 300)

    title = ""
    if s.get("title"):
        t = html.escape(s["title"])
        if mark == "underline":
            t = f'<span class="ul">{t}</span>'
        title = f'<h2 data-fit="{size}">{t}</h2>'
    red = f'<div class="red">{e(s["red"])}</div>' if s.get("red") else ""
    text = f'<p>{e(s["text"])}</p>' if s.get("text") else ""
    td = "<td class=\"big\">" if s.get("big") else "<td>"
    rows = ("<table>" + "".join(f"<tr>{td}{e(a)}</td><td>{e(b)}</td></tr>" for a, b in s["items"]) + "</table>"
            if s.get("items") else "")
    redtop = s.get("redtop")  # red line above the title instead of below
    body_inner = (red if redtop else "") + title + ("" if redtop else red) + rows + text

    layer, body_pos, brand_col = "", "bottom:84px", fg
    pos = s.get("pos", "50% 30%")
    if lay == "poster":  # photocopied photo with a torn edge, headline on the ink below/above it
        ph = s.get("ph", 930)
        if s.get("flip"):
            layer = (f'<img class="bw flip" src="{url(s["img"])}" style="position:absolute;left:0;top:{H - ph}px;width:{W}px;'
                     f'height:{ph}px;object-fit:cover;object-position:{pos};clip-path:{torn(ph, seed, top=True)}">')
            body_pos = "top:150px"
        else:
            layer = (f'<img class="bw" src="{url(s["img"])}" style="position:absolute;left:0;top:0;width:{W}px;'
                     f'height:{ph}px;object-fit:cover;object-position:{pos};clip-path:{torn(ph, seed)}">')
            brand_col = "#fff"
    elif lay == "print":  # photo as a taped print
        ang = -2.6 if s.get("flip") else 2.2
        side = s.get("pw", 800)
        left = M - 10 if s.get("flip") else W - M - side + 10
        layer = (f'<div style="position:absolute;left:{left}px;top:150px;width:{side}px;height:{side}px;padding:18px;'
                 f'background:#f7f7f5;transform:rotate({ang}deg);z-index:1;box-shadow:0 18px 40px rgba(30,30,30,.28)">'
                 f'<img class="{"" if s.get("color") else "bw"}" src="{url(s["img"])}" style="width:100%;height:100%;'
                 f'object-fit:cover;object-position:{pos}"></div>'
                 f'<div class="tape" style="left:{left + side / 2 - 115}px;top:126px;transform:rotate({-ang * 1.6}deg)"></div>')
    elif lay == "art":  # cover art in colour, untouched
        side = s.get("side", 840)
        layer = (f'<img src="{url(s["img"])}" style="position:absolute;left:{W - M - side}px;top:140px;width:{side}px;'
                 f'height:{side}px;object-fit:cover;z-index:1;box-shadow:0 20px 50px rgba(0,0,0,.5)">')
    elif lay == "sheet":  # 2x2 photocopied frames pasted down
        frames = ""
        for k, p in enumerate(s["imgs"]):
            x, y = M - 10 + (k % 2) * 480, 140 + (k // 2) * 385
            r = random.Random(seed + k).uniform(-2.2, 2.2)
            frames += (f'<div style="position:absolute;left:{x}px;top:{y}px;width:440px;height:365px;padding:12px;'
                       f'background:#f7f7f5;transform:rotate({r:.1f}deg);z-index:1">'
                       f'<img class="bw" src="{url(p)}" style="width:100%;height:100%;object-fit:cover;object-position:50% 28%"></div>')
        layer = frames

    marks = ""
    if mark == "wire":
        y = s.get("wire_y", 560)
        marks = (f'<div class="mark" style="left:-40px;top:{y}px;color:{fg};opacity:.85;transform:rotate({s.get("wire_rot", -4)}deg)">'
                 f'{wire_svg(W + 80, seed)}</div>')
    elif mark == "star":
        star = star_svg(560).replace(RED, INK) if wave else star_svg(560)
        marks = f'<div class="mark" style="right:-150px;top:-130px;z-index:1">{star}</div>'
    elif mark == "arrow":
        marks = f'<div class="mark" style="right:60px;top:{s.get("arrow_y", 980)}px;z-index:4">{ARROW}</div>'

    brand = f'<div class="brand" style="color:{brand_col}">wherewecollect</div>' if not s.get("nobrand") else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body style="background:{bg};color:{fg}"{' class="wv"' if wave else ""}><div class="s">{wave_svg(i * 7 + 3) if wave else ""}{layer}{marks}{brand}
<div class="body" style="{body_pos}">{body_inner}</div><div class="grain"></div></div>
<script>{FIT_JS}</script></body></html>"""


def main(slides_file, out_dir):
    slides = runpy.run_path(slides_file)["SLIDES"]
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.startswith("slide_"): os.remove(os.path.join(out_dir, f))
    tmp = tempfile.mkdtemp()
    for i, s in enumerate(slides, 1):
        page = os.path.join(tmp, f"{i}.html")
        open(page, "w", encoding="utf-8").write(slide_html(s, i))
        png = os.path.abspath(os.path.join(out_dir, f"slide_{i:02d}.png"))
        subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--allow-file-access-from-files", "--virtual-time-budget=5000", f"--window-size={W},{H}",
                        f"--screenshot={png}", "file:///" + page.replace("\\", "/")], check=True, capture_output=True)
        print(png)


if __name__ == "__main__":
    main(*sys.argv[1:3])
