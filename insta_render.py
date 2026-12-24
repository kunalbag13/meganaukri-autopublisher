"""Renders the Instagram carousels and posts in content/insta/ (HTML -> 1080x1350 slides, animated cover).

Five carousel looks, modelled on what worked in the Dec 2026 research (see content/insta/README.md):
  story  Hinglish mini story, one city skyline running through all slides, night -> sunrise
  say    "mat bolo / ye bolo" with a drawn character
  tweet  plain text card with our logo
  guide  cream page, serif headline, yellow marker
  chat   phone chat between HR / dost / papa and the fresher
Single posts: tweet, dark, notif, note.

    python insta_render.py carousel 1        -> insta_out/ (day 1 of the bank)
    python insta_render.py post 1
    python insta_render.py check             -> renders nothing, only validates the banks
"""
import base64
import html
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(HERE, "content", "insta", "carousels.txt")
POSTS = os.path.join(HERE, "content", "insta", "posts.txt")
W, H = 1080, 1350
FPS, SECS = 25, 4
HANDLE = "@offcampusjob"
TYPES = ("story", "say", "tweet", "guide", "chat")
STYLES = ("tweet", "dark", "notif", "note")


# ---------------------------------------------------------------- banks
def parse(path):
    """'=== kind | title' blocks with 'key: value' lines and '- slide' lines. Returns a list of dicts."""
    items = []
    for n, line in enumerate(open(path, encoding="utf-8").read().splitlines(), 1):
        if line.startswith("=== "):
            kind, _, title = line[4:].partition("|")
            items.append({"kind": kind.strip(), "title": title.strip(), "slides": [], "line": n})
        elif not line.strip() or line.startswith("#") or not items:
            continue
        elif line.startswith("- "):
            items[-1]["slides"].append(line[2:].strip())
        else:
            key, sep, val = line.partition(":")
            if not sep or not re.fullmatch(r"[a-z]+", key):
                raise ValueError(f"{os.path.basename(path)} line {n}: cannot read {line!r}")
            items[-1][key] = val.strip()
    return items


def check():
    """Problems in the banks (empty list = fine)."""
    bad, seen = [], set()
    for c in parse(BANK):
        at = f"carousel line {c['line']} ({c['title']})"
        if c["kind"] not in TYPES:
            bad.append(f"{at}: unknown kind {c['kind']}")
        for k in ("cover", "cap", "ask", "end"):
            if not c.get(k):
                bad.append(f"{at}: no {k}")
        if not 4 <= len(c["slides"]) <= 8:
            bad.append(f"{at}: {len(c['slides'])} slides (4-8 allowed, cover and end are added)")
        if c["kind"] == "say" and any("=>" not in s for s in c["slides"]):
            bad.append(f"{at}: say slides need 'galat => sahi'")
        if c["title"] in seen:
            bad.append(f"{at}: title used twice")
        seen.add(c["title"])
    for p in parse(POSTS):
        if p["kind"] not in STYLES or not p.get("text") or not p.get("cap"):
            bad.append(f"post line {p['line']}: needs a known style, text and cap")
    return bad


# ---------------------------------------------------------------- html helpers
def data_uri(path, mime):
    with open(os.path.join(HERE, path), "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode()


def rich(text):
    """*word* = accent, | = new line."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)
    return t.replace("|", "<br>")


def words(text):
    """Cover text with each word in its own span, so the words can pop one after another."""
    text = re.sub(r'"\*([^*]+)\*', r'*"\1*', text)            # keep quotes and ?! on the same line as their word
    text = re.sub(r'\*([^*]+)\*(["?!.,:]+)', r'*\1\2*', text)
    out, i = [], 0
    for part in re.split(r"(<[^>]+>|\s+)", rich(text)):
        if not part or part.isspace() or part.startswith("<"):
            out.append(part)
        else:
            out.append(f'<span class="w" style="animation-delay:{0.35 + i * 0.12:.2f}s">{part}</span>')
            i += 1
    return "".join(out)


FONTS = [("Disp", "InterDisplay-Black.otf", 900), ("Disp", "InterDisplay-ExtraBold.otf", 800),
         ("Inter", "Inter-Medium.otf", 500), ("Inter", "Inter-SemiBold.otf", 600), ("Inter", "Inter-Bold.otf", 700),
         ("Pop", "Poppins-Bold.ttf", 700), ("Pop", "Poppins-Medium.ttf", 500),
         ("Anton", "anton-latin-400-normal.woff2", 400), ("Dms", "dm-serif-display-latin-400-normal.woff2", 400),
         ("Hand", "kalam-latin-400-normal.woff2", 400), ("Hand", "kalam-latin-700-normal.woff2", 700)]

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#777}
.s{position:relative;width:1080px;height:1350px;overflow:hidden;font-family:Inter,'Noto Color Emoji',sans-serif}
.s em{font-style:normal}
.fit{position:absolute;left:90px;right:90px;display:flex;flex-direction:column;justify-content:center}
.fit>div{width:100%}.big,.mid{text-wrap:balance}
.w{display:inline-block;animation:pop 4s infinite both}
@keyframes pop{0%{transform:none}4%{transform:translateY(-14px) scale(1.07)}9%,100%{transform:none}}
.go{position:absolute;right:84px;bottom:74px;font:800 36px Disp;display:flex;align-items:center;gap:16px}
.go b{display:inline-block;animation:nudge 1s infinite}
@keyframes nudge{0%,100%{transform:translateX(0)}50%{transform:translateX(16px)}}
.foot{position:absolute;left:90px;bottom:78px;font:700 28px Inter;opacity:.75}
.logo{border-radius:50%;background:#14264d 50% 12%/138% no-repeat;flex:none}
.who{display:flex;align-items:center;gap:22px}
.who .logo{width:92px;height:92px}
.who b{display:block;font:800 36px Disp}
.who i{font:500 29px Inter;opacity:.6}
.endbox{border-radius:34px;padding:38px 44px;font:600 34px/1.4 Inter}
.endbox b{font:800 40px/1.25 Disp;display:block;margin-bottom:8px}
.acts{display:flex;gap:18px;margin-top:44px}
.acts span{flex:1;text-align:center;border-radius:24px;padding:24px 8px;font:700 30px Inter}
"""


def endbox(css, dark=True):
    act = "rgba(40,20,60,.82)" if dark == "story" else "rgba(255,255,255,.14)" if dark else "rgba(15,23,42,.07)"
    return (f'<div class="acts">' + "".join(f'<span style="background:{act}">{t}</span>' for t in
                                             ("📤 Dost ko bhejo", "🔖 Save karo", "💬 Comment")) + "</div>"
            f'<div class="endbox" style="margin-top:22px;{css}"><b>Roz naye fresher jobs, 11 AM &amp; 7 PM</b>'
            f'Follow {HANDLE} · Apply links bio mein</div>')


def go(text, color):
    return f'<div class="go" style="color:{color}">{text} <b>→</b></div>'


def who():
    return f'<div class="who"><div class="logo"></div><div><b>MegaNaukri</b><i>{HANDLE}</i></div></div>'


# ---------------------------------------------------------------- story
def skyline(n, seed):
    """One wide picture for the whole carousel: sky from night to sunrise, buildings, road. Slides are cuts of it."""
    r, w = random.Random(seed), n * W
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{H}" viewBox="0 0 {w} {H}"><defs>'
           '<linearGradient id="a"><stop offset="0" stop-color="#070b1f"/><stop offset=".55" stop-color="#1c1440"/>'
           '<stop offset="1" stop-color="#5b2350"/></linearGradient>'
           '<linearGradient id="b"><stop offset="0" stop-color="#16205a"/><stop offset=".5" stop-color="#5a2a6b"/>'
           '<stop offset=".8" stop-color="#d4574a"/><stop offset="1" stop-color="#ffab4a"/></linearGradient>'
           '<linearGradient id="v" x2="0" y2="1"><stop offset=".25" stop-color="#000"/><stop offset=".95" stop-color="#fff"/>'
           '</linearGradient><mask id="m"><rect width="100%" height="100%" fill="url(#v)"/></mask>'
           '<radialGradient id="g"><stop offset="0" stop-color="#ffe9b0"/><stop offset=".25" stop-color="#ffcf6b" stop-opacity=".8"/>'
           '<stop offset="1" stop-color="#ff9d3c" stop-opacity="0"/></radialGradient></defs>'
           '<rect width="100%" height="100%" fill="url(#a)"/><rect width="100%" height="100%" fill="url(#b)" mask="url(#m)"/>']
    for _ in range(26 * n):
        x = r.random() ** 1.3 * w * 0.8
        out.append(f'<circle class="star" style="animation-delay:-{r.random() * 4:.1f}s" cx="{x:.0f}" '
                   f'cy="{r.randint(20, 760)}" r="{r.choice((1.5, 2, 3))}" fill="#fff" opacity="{r.uniform(.25, .8):.2f}"/>')
    out.append('<circle cx="860" cy="190" r="62" fill="#f4efd8"/><circle cx="888" cy="172" r="56" fill="#0a0f2a"/>')
    sx = w - 540
    out.append(f'<circle cx="{sx}" cy="1130" r="520" fill="url(#g)"/><circle cx="{sx}" cy="1110" r="120" fill="#ffe3a0"/>')
    for depth, (col, top, bot) in enumerate((("#1a1238", 260, 420), ("#0c0a20", 150, 330))):
        x = -30
        while x < w:
            bw, bh = r.randint(90, 190), r.randint(top, bot)
            y = 1240 - bh
            out.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" fill="{col}"/>')
            if r.random() < .3:
                out.append(f'<rect x="{x + bw // 2}" y="{y - 46}" width="5" height="46" fill="{col}"/>')
            if depth:
                for wy in range(y + 26, 1215, 44):
                    for wx in range(x + 18, x + bw - 26, 38):
                        if r.random() < .3:
                            cls = ' class="win"' if r.random() < .2 else ""
                            out.append(f'<rect{cls} style="animation-delay:-{r.random() * 4:.1f}s" x="{wx}" y="{wy}" '
                                       'width="16" height="22" rx="2" fill="#ffcf6b" opacity=".85"/>')
            x += bw + r.choice((0, 0, 14))
    out.append(f'<rect y="1238" width="{w}" height="112" fill="#07060f"/>')
    out += [f'<rect x="{x}" y="1290" width="70" height="6" rx="3" fill="#ffcf6b" opacity=".45"/>' for x in range(20, w, 150)]
    out.append("</svg>")
    return "".join(out)


WALKER = ('<svg viewBox="0 0 120 210" width="118" height="206"><g fill="none" stroke="#000" stroke-linecap="round">'
          '<g stroke-width="20"><path class="l1" d="M58 118L42 196"/><path class="l2" d="M58 118L78 196"/></g>'
          '<path d="M58 62V120" stroke-width="36"/><path class="l2" d="M58 66L40 112" stroke-width="13"/></g>'
          '<circle cx="62" cy="26" r="21" fill="#000"/><rect x="22" y="48" width="27" height="54" rx="10" fill="#ff7a1a"/></svg>')


def story_slides(c, seed):
    texts = c["slides"]
    n = len(texts) + 2
    sky = base64.b64encode(skyline(n, seed).encode()).decode()
    out = []
    for i in range(n):
        bg = (f'<div style="position:absolute;inset:0;background:url(data:image/svg+xml;base64,{sky}) -{i * W}px 0"></div>'
              if i else f'<div style="position:absolute;inset:0;width:{W}px;overflow:hidden">{skyline(n, seed)}</div>')
        me = f'<div class="walk" style="position:absolute;left:{120 + i * 90}px;bottom:92px">{WALKER}</div>' if i < n - 1 else ""
        if i == 0:
            body = (f'<div class="kick">NAUKRI DIARIES</div><div class="fit" style="top:275px;height:600px">'
                    f'<div class="big" data-max="172">{words(c["cover"])}</div></div>' + go("Swipe", "#ffcf6b"))
        elif i < n - 1:
            body = f'<div class="fit" style="top:120px;height:740px"><div class="mid" data-max="78">{rich(texts[i - 1])}</div></div>'
        else:
            body = (f'<div class="fit" style="top:90px;height:640px"><div class="mid" data-max="92">{rich(c["end"])}</div></div>'
                    f'<div style="position:absolute;left:90px;right:90px;bottom:110px">'
                    f'{endbox("background:#ffcf6b;color:#1a1033", "story")}</div>')
        out.append(f'<section class="s story">{bg}{me}{body}</section>')
    return out


# ---------------------------------------------------------------- say (mat bolo / ye bolo)
def person(sad, girl, shirt="#3b82f6"):
    skin, hair = "#e8b088", "#231815"
    back = f'<path d="M92 150C70 330 110 400 130 400H290C320 400 345 320 328 150Z" fill="{hair}"/>' if girl else ""
    top = (f'<path d="M108 170C100 60 320 60 312 170C290 120 250 112 210 116C170 112 130 125 108 170Z" fill="{hair}"/>' if girl else
           f'<path d="M108 168C92 50 180 36 220 44C300 40 330 90 312 168C306 128 280 118 250 122C200 130 150 104 128 128C116 140 112 150 108 168Z" fill="{hair}"/>')
    brows = ('M146 172L186 160M234 160L274 172' if sad else 'M146 160Q166 148 186 158M234 158Q254 148 274 160')
    mouth = ('<path d="M182 268Q210 246 238 268" stroke="#7c2d12" stroke-width="8" fill="none" stroke-linecap="round"/>' if sad else
             '<path d="M172 246Q210 296 248 246Z" fill="#7c2d12"/><path d="M180 250H240L234 260H186Z" fill="#fff"/>')
    drop = ('<path class="sweat" d="M306 150c-16 24-16 40 0 40s16-16 0-40z" fill="#60a5fa"/>' if sad else "")
    look = ' class="look"' if sad else ' class="blink"'
    collar = '<path d="M176 332L210 372L244 332L262 352L226 396L210 376L194 396L158 352Z" fill="#fff" opacity=".9"/>'
    tie = "" if girl else '<path d="M202 380H218L228 470L210 500L192 470Z" fill="#1e293b"/>'
    return (f'<svg viewBox="0 0 420 520" width="100%" height="100%">{back}'
            f'<path d="M20 520C24 400 110 352 180 344H240C310 352 396 400 400 520Z" fill="{shirt}"/>'
            f'<path d="M178 290H242V346Q210 380 178 346Z" fill="#d99a70"/>'
            f'<ellipse cx="210" cy="196" rx="102" ry="118" fill="{skin}"/>'
            f'<circle cx="106" cy="204" r="18" fill="{skin}"/><circle cx="314" cy="204" r="18" fill="{skin}"/>{top}'
            f'<path d="{brows}" stroke="{hair}" stroke-width="9" stroke-linecap="round" fill="none"/>'
            f'<g{look}><circle cx="168" cy="196" r="11" fill="#1c1917"/><circle cx="252" cy="196" r="11" fill="#1c1917"/></g>'
            f'<path d="M210 204L202 232H216" stroke="#c98a60" stroke-width="6" fill="none" stroke-linecap="round"/>'
            f'{mouth}{collar}{tie}{drop}</svg>')


def say_half(good, text, girl, shirt):
    col, bg, mark, lab = (("#15803d", "#eafbf0", "✓", "YE BOLO") if good else ("#dc2626", "#fff0f0", "✕", "YE MAT BOLO"))
    return (f'<div class="half" style="background:{bg}"><div class="face">{person(not good, girl, shirt)}</div>'
            f'<div class="txt" style="color:{col}"><div class="lab" style="background:{col}">{mark} {lab}</div>'
            f'<div class="line"><div data-max="66">{rich(text)}</div></div></div></div>')


def say_slides(c, seed):
    girl = seed % 2 == 1
    shirt = ("#3b82f6", "#f59e0b", "#0d9488", "#7c3aed", "#e11d48")[seed % 5]
    out = [f'<section class="s say"><div class="fit" style="top:96px;height:560px"><div class="big" data-max="150">{words(c["cover"])}</div></div>'
           f'<div class="hero">{person(True, girl, shirt)}</div><div class="stamp">✕</div>'
           f'<div class="sub">{rich(c.get("sub", ""))}</div>' + go("Swipe", "#0f172a") + '</section>']
    n = len(c["slides"])
    for i, s in enumerate(c["slides"], 1):
        bad, good = (x.strip() for x in s.split("=>", 1))
        out.append(f'<section class="s say"><div class="num">{i}/{n}</div>{say_half(False, bad, girl, shirt)}'
                   f'{say_half(True, good, girl, shirt)}</section>')
    out.append(f'<section class="s say"><div class="fit" style="top:80px;height:420px"><div class="mid" data-max="84">{rich(c["end"])}</div></div>'
               f'<div class="face" style="position:absolute;left:330px;top:500px;width:420px;height:420px">{person(False, girl, shirt)}</div>'
               f'<div style="position:absolute;left:90px;right:90px;bottom:84px">{endbox("background:#0f172a;color:#fff", False)}</div></section>')
    return out


# ---------------------------------------------------------------- tweet
PALETTES = [("#ffffff", "#0f172a", "#2563eb"), ("#000000", "#ffffff", "#facc15"), ("#fff1f2", "#1f2937", "#e11d48"),
            ("#0f172a", "#f8fafc", "#38bdf8"), ("#fefce8", "#1c1917", "#c2410c")]


def tweet_slides(c, seed):
    bg, fg, acc = PALETTES[seed % len(PALETTES)]
    dark = bg in ("#000000", "#0f172a")
    st = f'style="background:{bg};color:{fg};--acc:{acc}"'
    out = [f'<section class="s tw" {st}><div style="position:absolute;left:90px;top:250px">{who()}</div>'
           f'<div class="fit" style="top:380px;height:660px;justify-content:flex-start"><div class="big" data-max="96">{words(c["cover"])}</div></div>'
           + go("Swipe", acc) + "</section>"]
    n = len(c["slides"])
    for i, s in enumerate(c["slides"], 1):
        head, _, body = s.partition("::")
        out.append(f'<section class="s tw" {st}><div style="position:absolute;left:90px;top:110px">{who()}</div>'
                   f'<div class="fit" style="top:250px;height:900px"><div class="body" data-max="68"><h2><em>{i}.</em> {rich(head.strip())}</h2>'
                   f'<p>{rich(body.strip())}</p></div></div><div class="dots">'
                   + "".join(f'<i style="background:{acc if j == i else fg};opacity:{1 if j == i else .2}"></i>' for j in range(1, n + 1))
                   + "</div></section>")
    out.append(f'<section class="s tw" {st}><div style="position:absolute;left:90px;top:110px">{who()}</div>'
               f'<div class="fit" style="top:240px;height:520px"><div class="big" data-max="84">{rich(c["end"])}</div></div>'
               f'<div style="position:absolute;left:90px;right:90px;bottom:100px">{endbox(f"background:{acc};color:{bg}", dark)}</div></section>')
    return out


# ---------------------------------------------------------------- guide
def guide_slides(c, seed):
    n = len(c["slides"])
    wave = (f'<svg class="wave" width="{W}" height="60" viewBox="0 0 {W} 60"><path d="M0 30Q90 0 180 30T360 30T540 30T720 30T900 30T1080 30" '
            'stroke="#f59e0b" stroke-width="7" fill="none"/></svg>')
    out = [f'<section class="s gd">{wave}<div class="tag">MEGANAUKRI · SAVE THIS</div><div class="fit" style="top:190px;height:620px">'
           f'<div class="big" data-max="150">{words(c["cover"])}</div></div><div class="hl"><span>{rich(c.get("sub", ""))}</span></div>'
           + go("Swipe", "#1c1917") + "</section>"]
    for i, s in enumerate(c["slides"], 1):
        head, _, body = s.partition("::")
        out.append(f'<section class="s gd">{wave}<div class="tag">{HANDLE}<span>{i} / {n}</span></div>'
                   f'<div class="fit" style="top:170px;height:960px"><div class="body" data-max="64"><h2><mark>{i}.</mark> {rich(head.strip())}</h2>'
                   f'<p>{rich(body.strip())}</p></div></div></section>')
    out.append(f'<section class="s gd">{wave}<div class="tag">{HANDLE}</div><div class="fit" style="top:150px;height:560px">'
               f'<div class="big" data-max="104">{rich(c["end"])}</div></div>'
               f'<div style="position:absolute;left:90px;right:90px;bottom:130px">{endbox("background:#fde047;color:#1c1917", False)}</div></section>')
    return out


# ---------------------------------------------------------------- chat
def bubbles(text, name):
    out = []
    for part in re.split(r"\s/\s", text):  # " / " between bubbles, so "a/c" and "BE/BTech" stay whole
        side, _, msg = part.strip().partition(">")
        side, msg = side.strip(), msg.strip()
        if side == "me":
            out.append(f'<div class="b me">{rich(msg)}<small>✓✓</small></div>')
        elif side == "n":
            out.append(f'<div class="note">{rich(msg)}</div>')
        else:
            out.append(f'<div class="b">{rich(msg)}</div>')
    return "".join(out)


def chat_slides(c, seed):
    name = c.get("name", "HR")
    head = (f'<div class="bar"><span class="av">{html.escape(name[0])}</span><div><b>{html.escape(name)}</b>'
            '<i>online</i></div></div>')
    out = [f'<section class="s ch"><div class="fit" style="top:110px;height:480px"><div class="big" data-max="150">{words(c["cover"])}</div></div>'
           f'<div class="phone">{head}<div class="talk">{bubbles(c.get("tease", ""), name)}<div class="b typing"><u></u><u></u><u></u></div></div></div>'
           + go("Swipe", "#fff").replace('class="go"', 'class="go pillgo"') + "</section>"]
    for s in c["slides"]:
        out.append(f'<section class="s ch full">{head}<div class="fit" style="top:170px;height:1110px;left:60px;right:60px">'
                   f'<div class="talk" data-max="62">{bubbles(s, name)}</div></div></section>')
    out.append(f'<section class="s ch"><div class="fit" style="top:120px;height:560px"><div class="big" data-max="108">{rich(c["end"])}</div></div>'
               f'<div style="position:absolute;left:90px;right:90px;bottom:100px">{endbox("background:#0b7a5c;color:#fff", False)}</div></section>')
    return out


# ---------------------------------------------------------------- single posts
def post_slide(p, seed):
    t, k = p["text"], p["kind"]
    if k in ("tweet", "dark"):
        st = "background:#fff;color:#0f172a;--acc:#e11d48" if k == "tweet" else "background:#000;color:#fff;--acc:#facc15"
        return (f'<section class="s tw" style="{st}"><div class="fit" style="top:150px;height:1050px"><div>{who()}'
                f'<div class="big" style="margin-top:44px" data-max="{"92" if len(t) < 70 else "76"}">{rich(t)}</div></div></div></section>')
    if k == "note":
        return (f'<section class="s nt"><div class="paper"><div class="fit" style="top:120px;height:840px;left:130px;right:60px">'
                f'<div data-max="92">{rich(t)}</div></div></div><div class="foot" style="color:#5b4a1f">{HANDLE}</div></section>')
    title, _, body = t.partition("::")
    return (f'<section class="s nf"><div class="clock">9:41</div><div class="date">Monday</div><div class="card"><div class="ic">{p.get("icon", "📩")}</div>'
            f'<div><b>{rich(title.strip())}</b><p>{rich(body.strip())}</p></div></div>'
            f'<div class="fit" style="top:860px;height:330px"><div class="big" data-max="76">{rich(p.get("punch", ""))}</div></div>'
            f'<div class="foot" style="color:#fff">{HANDLE}</div></section>')


CSS2 = """
.story{color:#fff6e3}.story em{color:#ffcf6b}
.story .big{font:400 100px/1.12 Anton;letter-spacing:.5px}
.story .mid{font:700 60px/1.36 Pop;text-shadow:0 2px 18px rgba(5,5,25,.55)}
.story .kick{position:absolute;left:90px;top:110px;font:700 32px Inter;letter-spacing:9px;color:#ffcf6b;border-bottom:6px solid #ffcf6b;padding-bottom:16px}
.star{animation:tw 4s infinite}@keyframes tw{50%{opacity:.1}}
.win{animation:tw 4s infinite}
.walk{animation:bob 1s infinite}@keyframes bob{50%{transform:translate(4px,-7px)}}
.l1{animation:leg 1s infinite;transform-origin:58px 118px}.l2{animation:leg 1s infinite -.5s;transform-origin:58px 118px}
@keyframes leg{0%,100%{transform:rotate(8deg)}50%{transform:rotate(-16deg)}}
.say{background:#fff;color:#0f172a}.say em{color:#dc2626}
.say .big{font:900 100px/1.04 Disp;letter-spacing:-3px}.say .mid{font:800 70px/1.15 Disp;text-align:center;letter-spacing:-1px}
.hero{position:absolute;left:40px;bottom:0;width:560px;height:690px}
.stamp{position:absolute;right:130px;top:680px;width:270px;height:270px;border:22px solid #dc2626;border-radius:50%;color:#dc2626;font:900 210px/216px Disp;text-align:center;transform:rotate(-12deg);animation:st 2s infinite}
@keyframes st{0%,100%{transform:rotate(-12deg)}25%{transform:rotate(-4deg) scale(1.06)}50%{transform:rotate(-12deg)}}
.say .sub{position:absolute;right:84px;bottom:170px;width:440px;text-align:right;font:600 38px/1.3 Inter;color:#475569}
.sweat{animation:drip 2s infinite}@keyframes drip{0%{transform:none;opacity:1}80%{transform:translateY(96px);opacity:1}100%{transform:translateY(110px);opacity:0}}
.look{animation:look 4s infinite}@keyframes look{0%,20%,100%{transform:none}35%,55%{transform:translateX(9px)}70%,85%{transform:translateX(-9px)}}
.half{height:675px;position:relative}.half .face{position:absolute;left:34px;bottom:0;width:420px;height:520px}
.half .txt{position:absolute;left:470px;right:60px;top:70px;bottom:50px;display:flex;flex-direction:column;gap:30px}
.half .line{flex:1;display:flex;align-items:center;overflow:hidden}.half .line div{font:800 60px/1.2 Disp;width:100%}
.half em{color:inherit;text-decoration:underline;text-decoration-thickness:6px;text-underline-offset:8px}
.lab{align-self:flex-start;color:#fff;font:800 34px Disp;padding:14px 26px;border-radius:16px}
.num{position:absolute;z-index:3;right:50px;top:36px;font:700 30px Inter;color:#94a3b8}
.tw em{color:var(--acc)}.tw .big{font:700 80px/1.3 Inter;letter-spacing:-1px}
.tw .body h2{font:800 1.22em/1.2 Disp;margin-bottom:.7em}.tw .body p{font-weight:500;line-height:1.48}
.dots{position:absolute;left:0;right:0;bottom:80px;display:flex;justify-content:center;gap:14px}.dots i{width:16px;height:16px;border-radius:50%}
.gd{background:#f7f3e8;color:#1c1917}.gd .big{font:400 100px/1.06 Dms}
.gd em,.gd mark{color:inherit;background:linear-gradient(transparent 52%,#fde047 52%,#fde047 94%,transparent 94%);padding:0 .06em}
.gd .hl{position:absolute;left:90px;right:90px;top:870px;font:600 44px/1.6 Inter}
.gd .hl span{background:#fde047 no-repeat;background-size:100% 100%;padding:8px 16px;box-decoration-break:clone;-webkit-box-decoration-break:clone;animation:mk 4s infinite}
@keyframes mk{0%,30%{background-size:100% 100%}31%{background-size:0 100%}55%,100%{background-size:100% 100%}}
.gd .tag{position:absolute;left:90px;right:90px;top:84px;font:700 28px Inter;letter-spacing:3px;padding-bottom:22px;border-bottom:4px solid #1c1917;display:flex;justify-content:space-between}
.gd .body h2{font:400 1.7em/1.1 Dms;margin-bottom:.6em}.gd .body p{font-weight:500;line-height:1.5}.wave{position:absolute;left:0;bottom:26px}
.ch{background:#d9fdd3;color:#111b21}.ch .big{font:900 100px/1.05 Disp;letter-spacing:-3px}.ch em{color:#0b7a5c}
.phone{position:absolute;left:90px;right:90px;top:640px;height:900px;border-radius:56px 56px 0 0;background:#efe7dc;border:12px solid #111b21;overflow:hidden;font-size:50px}
.bar{background:#0b7a5c;color:#fff;display:flex;align-items:center;gap:24px;padding:26px 40px}
.bar b{display:block;font:700 40px Inter}.bar i{font:500 27px Inter;opacity:.85}.av{width:78px;height:78px;border-radius:50%;background:#ffcf6b;color:#111b21;font:800 40px/78px Disp;text-align:center}
.pillgo{right:130px;background:#0b7a5c;padding:18px 34px;border-radius:50px}.phone .talk{padding:34px 30px}.ch.full{background:#efe7dc}.talk{display:flex;flex-direction:column;gap:.55em}
.b{position:relative;align-self:flex-start;max-width:84%;background:#fff;border-radius:.65em;border-top-left-radius:.1em;padding:.55em .75em;font-weight:500;line-height:1.36;box-shadow:0 2px 3px rgba(0,0,0,.1)}
.b.me{align-self:flex-end;background:#d9fdd3;border-top-left-radius:.65em;border-top-right-radius:.1em}.b small{color:#3b9ee5;font-size:.6em;margin-left:.6em}
.ch .note{align-self:center;text-align:center;background:#fff3c4;border-radius:.5em;padding:.45em .8em;font-weight:700;font-size:.82em;line-height:1.35;max-width:94%}
.ch .full em,.note em{color:#c2410c}
.typing{display:flex;gap:12px;padding:26px 30px}.typing u{width:18px;height:18px;border-radius:50%;background:#94a3b8;animation:dt 1s infinite}
.typing u:nth-child(2){animation-delay:.15s}.typing u:nth-child(3){animation-delay:.3s}@keyframes dt{0%,60%,100%{transform:none}30%{transform:translateY(-14px)}}
.nt{background:#e9d8a6}.paper{position:absolute;left:80px;right:80px;top:110px;height:1090px;background:repeating-linear-gradient(#fffdf3 0 88px,#bcd3ee 88px 91px);box-shadow:0 26px 60px rgba(80,60,10,.3);transform:rotate(-1.4deg)}
.paper:before{content:'';position:absolute;left:96px;top:0;bottom:0;width:4px;background:#f3a6a6}.paper .fit div{font:700 80px/1.42 Hand;color:#1e3a8a}.nt em{color:#dc2626}
.nf{background:linear-gradient(160deg,#1e1b4b,#7c3a6b 60%,#f59e6b);color:#fff}.clock{position:absolute;top:120px;width:100%;text-align:center;font:800 210px/1 Disp;letter-spacing:-6px}
.date{position:absolute;top:84px;width:100%;text-align:center;font:600 38px Inter}
.card{position:absolute;left:64px;right:64px;top:430px;background:rgba(255,255,255,.93);color:#111;border-radius:46px;padding:40px;display:flex;gap:30px;box-shadow:0 20px 50px rgba(0,0,0,.25)}
.card b{font:700 42px/1.25 Inter}.card p{font:500 40px/1.38 Inter;margin-top:10px;color:#333}.ic{font-size:70px;line-height:1.1}
.nf .big{font:800 70px/1.2 Disp;text-align:center}.nf em{color:#fde047}
"""

FIT_JS = """() => { const bad=[]; document.querySelectorAll('[data-max]').forEach(e => {
  const box = e.closest('.line,.fit'), lo = 30; let s = +e.dataset.max;
  if (!box) return;
  const over = () => box.scrollHeight > box.clientHeight + 1 || e.scrollWidth > box.clientWidth + 1;
  e.style.fontSize = s + 'px';
  while (s > lo && over()) { s -= 2; e.style.fontSize = s + 'px'; }
  if (over() || s < 38) bad.push(s + 'px: ' + e.innerText.slice(0, 60)); });
  return bad; }"""


def page_html(sections):
    faces = "".join(
        f"@font-face{{font-family:{fam};font-weight:{wt};src:url({data_uri('assets/fonts/' + fn, 'font/' + fn.rsplit('.', 1)[1])})}}"
        for fam, fn, wt in FONTS)
    logo = f".logo{{background-image:url({data_uri('content/site/logo-mark.jpg', 'image/jpeg')})}}"
    return f'<!doctype html><meta charset="utf-8"><style>{faces}{CSS}{logo}{CSS2}</style>{"".join(sections)}'


MAKERS = {"story": story_slides, "say": say_slides, "tweet": tweet_slides, "guide": guide_slides, "chat": chat_slides}


def _browser(pw):
    """Chrome that is already on the machine (GitHub runners have it), else Playwright's own."""
    path = os.environ.get("CHROME_PATH")
    if path:
        return pw.chromium.launch(executable_path=path)
    try:
        return pw.chromium.launch(channel="chrome")
    except Exception:
        return pw.chromium.launch()


def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def animate(page, section, out):
    """Steps the CSS animations of the cover and encodes a 4 s loop. Frame 0 is the finished cover."""
    box = section.bounding_box()
    page.evaluate("() => { window.A = document.getAnimations(); A.forEach(a => a.pause()); }")
    enc = subprocess.Popen([_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg",
                            "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "medium", "-c:a", "aac", "-movflags", "+faststart", out],
                           stdin=subprocess.PIPE)
    for f in range(FPS * SECS):
        page.evaluate("t => A.forEach(a => { a.currentTime = t; })", f * 1000 / FPS)
        enc.stdin.write(page.screenshot(type="jpeg", quality=93, clip=box))
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("cover video failed")
    return out


def render(sections, out_dir, name, video=False):
    """Returns (list of jpg paths, cover video path or None, list of text-fit warnings)."""
    from playwright.sync_api import sync_playwright
    os.makedirs(out_dir, exist_ok=True)
    with sync_playwright() as pw:
        br = _browser(pw)
        page = br.new_page(viewport={"width": W, "height": H})
        page.set_content(page_html(sections))
        page.evaluate("() => document.fonts.ready")
        warn = page.evaluate(FIT_JS)
        page.evaluate("() => document.getAnimations().forEach(a => { a.pause(); a.currentTime = 0; })")
        paths = []
        els = page.query_selector_all("section")
        for i, el in enumerate(els, 1):
            p = os.path.join(out_dir, f"{name}-{i:02d}.jpg")
            el.screenshot(path=p, type="jpeg", quality=90)
            paths.append(p)
        vid = None
        if video:
            page.evaluate("() => scrollTo(0, 0)")
            vid = animate(page, els[0], os.path.join(out_dir, f"{name}-cover.mp4"))
        br.close()
    return paths, vid, warn


def carousel(day, out_dir="insta_out", video=True):
    """day = 1.. (wraps around the bank)."""
    bank = parse(BANK)
    c = bank[(day - 1) % len(bank)]
    return (c,) + render(MAKERS[c["kind"]](c, day), out_dir, f"c{day:03d}", video)


def post(day, out_dir="insta_out"):
    bank = parse(POSTS)
    p = bank[(day - 1) % len(bank)]
    paths, _, warn = render([post_slide(p, day)], out_dir, f"p{day:03d}")
    return p, paths[0], warn


if __name__ == "__main__":
    problems = check()
    if problems or sys.argv[1:2] == ["check"]:
        print("\n".join(problems) or f"banks OK: {len(parse(BANK))} carousels, {len(parse(POSTS))} posts")
        sys.exit(1 if problems else 0)
    print({"carousel": carousel, "post": post}[sys.argv[1]](int(sys.argv[2])))
