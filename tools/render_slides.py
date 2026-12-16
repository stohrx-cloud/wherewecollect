"""Render Instagram carousel slides from a slides file to PNGs with headless Chrome.

usage: python render_slides.py <slides.py> <out_dir> [font: pirata (default) | anton | gothic | rubik]
A slides file defines SLIDES = [dict(kind=..., ...), ...]; see posts/*.py.
Slide keys: kind (cover|text|light|end), kicker, title, text, items, meta,
            img (path relative to the project folder, e.g. "assets/img/zxc_artist.jpg"),
            layout ("full" = photo fills the slide; default for photo slides is photo on top, text below),
            pos (CSS object-position for the photo, e.g. "50% 20%").
"""
import shutil, html, json, os, random, runpy, subprocess, sys, tempfile

W, H = 1080, 1440          # 3:4, Instagram's current grid ratio
_WIN = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
CHROME = _WIN if os.path.exists(_WIN) else next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "chrome"))), "chrome")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "tools", "fonts").replace("\\", "/")
GREY, INK, PAPER = "#c7c7c7", "#0d0d0d", "#f4f4f1"

# title font, size multiplier, uppercase?, letter-spacing
FONTS = {
    "gothic": ("UnifrakturCook-Bold.ttf", 1.0, False, "0"),
    "pirata": ("PirataOne-Regular.ttf", 1.05, False, "0"),
    "anton": ("Anton-Regular.ttf", 0.95, True, "-.005em"),
    "rubik": ("RubikMonoOne-Regular.ttf", 0.6, True, "-.04em"),
}
BODY = "SpaceMono"  # Space Mono for kickers, body, lists


def crowd_svg(width, height, fill, bg, seed=7, hero=False):
    """Instagram-default-style silhouettes in rows, back to front (same motif as the profile picture)."""
    random.seed(seed)
    out = []
    def person(x, hy, r, op, gap):
        bx, top, bh = 2.0 * r, hy + 1.3 * r, 1.9 * r
        shape = (f'<circle cx="{x:.1f}" cy="{hy:.1f}" r="{r:.1f}"/>'
                 f'<ellipse cx="{x:.1f}" cy="{top + bh:.1f}" rx="{bx:.1f}" ry="{bh:.1f}"/>')
        out.append(f'<g fill="{bg}" stroke="{bg}" stroke-width="{gap * 2:.1f}">{shape}</g>')
        out.append(f'<g fill="{fill}" fill-opacity="{op}">{shape}</g>')
    for fy, fr, n, op in [(0.30, 0.040, 9, 0.80), (0.50, 0.055, 7, 0.88), (0.70, 0.075, 5, 0.95)]:
        r, step = fr * width, width / (n - 1)
        off = random.uniform(-step / 3, step / 3)
        for i in range(n):
            person(i * step + off + random.uniform(-8, 8), fy * height + random.uniform(-10, 10), r, op, r * 0.14)
    if hero:  # the profile picture's layout: two flankers and the main figure front and centre
        for x, fy, fr in ((0.28, 0.60, 0.085), (0.72, 0.60, 0.085), (0.5, 0.52, 0.115)):
            person(x * width, fy * height, fr * width, 1, fr * width * 0.14)
    return f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">{"".join(out)}</svg>'


GRAIN = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'>"
         "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/>"
         "<feColorMatrix values='0 0 0 0 .5  0 0 0 0 .5  0 0 0 0 .5  0 0 0 .9 0'/></filter>"
         "<rect width='100%' height='100%' filter='url(%23n)'/></svg>")


def css(font):
    f, k, upper, ls = FONTS[font]
    tt = "uppercase" if upper else "none"
    return f"""
@font-face{{font-family:T;src:url("file:///{FONT_DIR}/{f}")}}
@font-face{{font-family:{BODY};src:url("file:///{FONT_DIR}/SpaceMono-Regular.ttf")}}
@font-face{{font-family:{BODY};font-weight:700;src:url("file:///{FONT_DIR}/SpaceMono-Bold.ttf")}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{W}px;height:{H}px;overflow:hidden;font-family:{BODY},monospace}}
.s{{position:relative;width:{W}px;height:{H}px;padding:76px 76px 0;display:flex;flex-direction:column}}
.top{{position:relative;z-index:3;display:flex;justify-content:space-between;font-size:26px;letter-spacing:.08em;
      font-weight:700;text-transform:uppercase}}
.kicker{{margin-top:96px;font-size:28px;letter-spacing:.06em;text-transform:uppercase;font-weight:700}}
.kicker span{{padding:6px 12px 4px;background:currentColor}}
.kicker span i{{font-style:normal;color:var(--bg)}}
h1,h2{{font-family:T;font-weight:400;text-transform:{tt};letter-spacing:{ls};margin-top:22px}}
h1{{font-size:{int(200*k)}px;line-height:.86}}
h2{{font-size:{int(118*k)}px;line-height:.92}}
p{{font-size:37px;line-height:1.38;margin-top:40px;max-width:900px}}
ul{{list-style:none;margin-top:44px}}
li{{font-size:37px;line-height:1.25;padding:22px 0;border-top:3px solid currentColor;display:flex;gap:26px}}
ul.dense li{{font-size:31px;padding:13px 0}}
li b{{min-width:60px;opacity:.45}}
.meta{{font-size:34px;line-height:1.45;margin-top:34px}}
.crowd{{position:absolute;left:0;bottom:0;z-index:1}}
.photo{{position:absolute;left:0;top:0;width:{W}px;object-fit:cover;z-index:0;filter:contrast(1.08) saturate(1.05)}}
.shade{{position:absolute;left:0;width:{W}px;z-index:1}}
.body{{position:relative;z-index:2}}
.grain{{position:absolute;inset:0;z-index:4;background:url("{GRAIN}");opacity:.22;mix-blend-mode:overlay;pointer-events:none}}
.credit{{position:absolute;right:76px;z-index:3;font-size:18px;letter-spacing:.06em;opacity:.75;text-transform:uppercase}}
"""


# Vector decorations. Placed in the browser after fonts load: every text line box (+ padding), the faces zone of
# photos and the crowd strip are blocked, then shapes are dropped at random (seeded) free spots.
# Shapes are drawn in a 100-unit-wide box; ar = height / width.
DECO_JS = r"""
(async () => {
  await document.fonts.ready;
  const W = %(W)d, H = %(H)d, cfg = %(cfg)s;
  let a = cfg.seed >>> 0;
  const rnd = () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const block = [], PAD = 36;
  document.querySelectorAll('.top span, .body > *').forEach(el => {
    const r = document.createRange(); r.selectNodeContents(el);
    for (const b of r.getClientRects()) if (b.width > 0)
      block.push({x0: b.left - PAD, y0: b.top - PAD, x1: b.right + PAD, y1: b.bottom + PAD});
  });
  if (cfg.mode === 'split') block.push({x0: 210, y0: 70, x1: 870, y1: cfg.split - 20});
  if (cfg.mode === 'full') block.push({x0: 190, y0: 70, x1: 890, y1: H * 0.6});
  if (cfg.crowdTop) block.push({x0: 0, y0: cfg.crowdTop - 30, x1: W, y1: H});
  const spikes = (n, ro, ri) => { let p = ''; for (let k = 0; k < n * 2; k++) {
      const r = k %% 2 ? ri : ro, t = Math.PI * k / n - Math.PI / 2;
      p += (k ? 'L' : 'M') + (50 + r * Math.cos(t)).toFixed(1) + ' ' + (50 + r * Math.sin(t)).toFixed(1); } return p + 'Z'; };
  const S = [
    {min: 50, max: 140, ar: 1, svg: () => '<path fill="currentColor" d="M50 0C54 38 62 46 100 50C62 54 54 62 50 100C46 62 38 54 0 50C38 46 46 38 50 0Z"/>'},
    {min: 70, max: 180, ar: 1, svg: () => `<path fill="currentColor" d="${spikes(8, 50, 16)}"/>`},
    {min: 90, max: 190, ar: 1, svg: () => `<path fill="none" stroke="currentColor" stroke-width="2.4" d="${spikes(16, 50, 34)}"/>`},
    {min: 380, max: 640, ar: .2, rot: 12, svg: () => {  // barbed wire: two twisted strands + barbs
        const strand = ph => { let d = `M0 ${10 + 2 * ph}`; for (let k = 1; k <= 10; k++) d += ` Q${k * 10 - 5} ${10 + (k %% 2 ? -2.6 : 2.6) * ph} ${k * 10} ${10 + 2 * ph * (k %% 2 ? -1 : 1)}`; return d; };
        let x = ''; for (let k = 10; k < 100; k += 20) x += `M${k - 4} 3L${k + 4} 17M${k + 4} 3L${k - 4} 17`;
        return `<g fill="none" stroke="currentColor" stroke-linecap="round"><path stroke-width="1.1" d="${strand(1)}"/><path stroke-width="1.1" d="${strand(-1)}"/><path stroke-width="1.3" d="${x}"/></g>`; }},
    {min: 90, max: 180, ar: 1, svg: () => { let c = ''; for (let i = 0; i < 7; i++) for (let j = 0; j < 7; j++) {
        const r = 6.2 * (1 - (i + j) / 13); if (r > .6) c += `<circle cx="${7 + i * 14.3}" cy="${7 + j * 14.3}" r="${r.toFixed(2)}" fill="currentColor"/>`; } return c; }},
    {min: 80, max: 170, ar: 1, svg: () => [48, 36, 24, 12].map(r => `<circle cx="50" cy="50" r="${r}" fill="none" stroke="currentColor" stroke-width="2.2"/>`).join('') + '<circle cx="50" cy="50" r="4" fill="currentColor"/>'},
    {min: 200, max: 340, ar: .3, rot: 20, svg: () => [0, 1, 2, 3].map(k => `<rect x="${k * 23 + 2}" y="${k %% 2 ? 9 : 3}" width="28" height="${k %% 2 ? 12 : 24}" rx="${k %% 2 ? 6 : 12}" fill="none" stroke="currentColor" stroke-width="3"/>`).join('')},
    {min: 150, max: 300, ar: .25, rot: 10, svg: () => '<polyline fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="miter" points="2,20 14,4 26,20 38,4 50,20 62,4 74,20 86,4 98,20"/>'},
    {min: 30, max: 70, ar: 1, svg: () => '<path fill="currentColor" d="M42 0H58V42H100V58H58V100H42V58H0V42H42Z"/>'},
  ];
  const svg = document.getElementById('deco'), NS = 'http://www.w3.org/2000/svg';
  const hit = b => b.x0 < 10 || b.y0 < 10 || b.x1 > W - 10 || b.y1 > H - 10 || block.some(r => b.x0 < r.x1 && b.x1 > r.x0 && b.y0 < r.y1 && b.y1 > r.y0);
  for (let t = 0, placed = 0; t < 1500 && placed < cfg.count; t++) {
    const k = S[Math.floor(rnd() * S.length)], w = k.min + rnd() * (k.max - k.min), h = w * k.ar;
    const x = rnd() * (W - w), y = rnd() * (H - h), m = k.rot ? w * .12 : 0;
    const b = {x0: x - m, y0: y - m, x1: x + w + m, y1: y + h + m};
    if (hit(b)) continue;
    const onPhoto = cfg.mode === 'full' || (cfg.mode === 'split' && y + h < cfg.split);
    const g = document.createElementNS(NS, 'g');
    g.setAttribute('transform', `translate(${x} ${y}) scale(${w / 100})` + (k.rot ? ` rotate(${((rnd() - .5) * 2 * k.rot).toFixed(1)} 50 ${50 * k.ar})` : ''));
    g.setAttribute('color', onPhoto ? '#ffffff' : cfg.fg);
    g.setAttribute('opacity', (onPhoto ? .9 : .45 + rnd() * .45).toFixed(2));
    if (onPhoto) g.setAttribute('style', 'filter:drop-shadow(0 0 5px rgba(0,0,0,.45))');
    g.innerHTML = k.svg();
    svg.appendChild(g); block.push({x0: b.x0 - 30, y0: b.y0 - 30, x1: b.x1 + 30, y1: b.y1 + 30}); placed++;
  }
})();
"""

THEMES = {  # kind -> (background, text, crowd colour, crowd height share)
    "cover": (GREY, INK, PAPER, 0.46),
    "text": (INK, PAPER, "#262626", 0.22),
    "light": (PAPER, INK, "#e2e2de", 0.22),
    "end": (GREY, INK, PAPER, 0.40),
}
SPLIT = 800  # photo height on photo-on-top slides


def slide_html(s, i, n, font):
    bg, fg, crowd, share = THEMES[s.get("theme", s["kind"])]
    e = lambda t: html.escape(t).replace("\n", "<br>")
    mosaic = s.get("mosaic")  # list of image paths shown as a grid behind the text
    img = s.get("img") or (mosaic and "mosaic")
    full = bool(mosaic) or s.get("layout") == "full" or (img and s["kind"] in ("cover", "end"))
    if full:
        bg, fg = INK, "#ffffff"
    body = ""
    if s.get("kicker"): body += f'<div class="kicker"><span><i>{e(s["kicker"])}</i></span></div>'
    if s.get("title"):
        tag = "h1" if s["kind"] == "cover" else "h2"
        body += f'<{tag}>{e(s["title"])}</{tag}>'
    if s.get("text"): body += f'<p>{e(s["text"])}</p>'
    if s.get("items"):
        body += (f'<ul class="{"dense" if len(s["items"]) > 5 else ""}">'
                 + "".join(f"<li><b>{k+1:02d}</b><span>{e(t)}</span></li>" for k, t in enumerate(s["items"])) + "</ul>")
    if s.get("meta"): body += f'<div class="meta">{e(s["meta"])}</div>'

    layer, body_style, top_style = "", "", ""
    if img:
        url = lambda p: "file:///" + os.path.join(ROOT, p).replace("\\", "/")
        pos = s.get("pos", "50% 30%")
        if mosaic:
            cols = 2 if len(mosaic) <= 4 else 3
            rows = -(-len(mosaic) // cols)
            cells = "".join(f'<img src="{url(p)}" style="width:100%;height:100%;object-fit:cover;object-position:50% 30%">'
                            for p in mosaic)
            layer = (f'<div class="photo" style="height:{H}px;display:grid;gap:6px;background:#000;'
                     f'grid-template-columns:repeat({cols},1fr);grid-template-rows:repeat({rows},1fr)">{cells}</div>')
        else:
            layer = ""
        if full:  # photo fills the slide, text sits on a dark fade at the bottom
            layer = (layer or f'<img class="photo" src="{url(img)}" style="height:{H}px;object-position:{pos}">') + (
                     f'<div class="shade" style="top:0;height:{H}px;background:linear-gradient(180deg,rgba(0,0,0,.8) 0,'
                     f'rgba(0,0,0,0) 22%,rgba(0,0,0,0) 38%,rgba(0,0,0,.9) 78%,#000 100%)"></div>')
            body_style = "margin-top:auto;padding-bottom:96px"
        else:     # photo on top, text below
            layer = (f'<img class="photo" src="{url(img)}" style="height:{SPLIT}px;object-position:{pos}">'
                     f'<div class="shade" style="top:0;height:200px;background:linear-gradient(180deg,rgba(0,0,0,.55),rgba(0,0,0,0))"></div>')
            body_style = f"margin-top:{SPLIT - 76 - 60 - 96 + 40}px"
            top_style = "color:#fff"
        if s.get("credit"):
            y = (H - 60) if full else (SPLIT - 40)
            layer += f'<div class="credit" style="top:{y}px;color:#fff">{e(s["credit"])}</div>'
    hero = s["kind"] in ("cover", "end")
    crowd_html = "" if img else f'<div class="crowd">{crowd_svg(W, int(H * share), crowd, bg, s.get("seed", i), hero)}</div>'
    mode = "full" if full else ("split" if img else "plain")
    cfg = {"seed": s.get("seed", i * 7919 + sum(map(ord, s.get("title", "")))), "fg": fg, "mode": mode, "split": SPLIT,
           "crowdTop": 0 if img else H - int(H * share), "count": s.get("deco", {"plain": 7, "split": 5, "full": 4}[mode])}
    deco = (f'<svg id="deco" width="{W}" height="{H}" style="position:absolute;left:0;top:0;z-index:2;pointer-events:none"></svg>'
            f'<script>{DECO_JS % {"W": W, "H": H, "cfg": json.dumps(cfg)}}</script>')
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css(font)}</style></head>
<body style="background:{bg};color:{fg};--bg:{bg}"><div class="s">{layer}
<div class="top" style="{top_style}"><span>wherewecollect</span></div>
<div class="body" style="{body_style}">{body}</div>{crowd_html}<div class="grain"></div>
{deco}</div></body></html>"""


def main(slides_file, out_dir, font="pirata"):
    slides = runpy.run_path(slides_file)["SLIDES"]
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp()
    for i, s in enumerate(slides, 1):
        page = os.path.join(tmp, f"{i}.html")
        open(page, "w", encoding="utf-8").write(slide_html(s, i, len(slides), font))
        png = os.path.abspath(os.path.join(out_dir, f"slide_{i:02d}.png"))
        subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--allow-file-access-from-files", "--virtual-time-budget=5000", f"--window-size={W},{H}", f"--screenshot={png}",
                        "file:///" + page.replace("\\", "/")], check=True, capture_output=True)
        print(png)


if __name__ == "__main__":
    main(*sys.argv[1:4])
