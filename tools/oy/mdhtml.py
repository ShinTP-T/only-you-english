"""Markdown -> one self-contained HTML page (stdlib only), for the player's manual.

  python -I tools/oy/mdhtml.py manual/oy_manual.md out.html

Supports the subset the manual uses: # headings (h1-h4), paragraphs, "-" bullet lists and "1." numbered lists (with
indented continuation lines), pipe tables, "---" rules, **bold**, *italic*, `code`, [text](url) links and
![caption](picture.png) on a line of its own (embedded in the page, path relative to the manual).
A table of contents is built from the ## and ### headings. The output is pure ASCII: every non-ASCII character
(the yen sign) is written as a numeric character reference, so the page shows the same on any code page.
No scripts, no external files: it works offline in any browser.
"""
import base64
import html
import re
import sys
from pathlib import Path

CSS = """
:root { --ink: #222; --muted: #666; --accent: #8a2c2c; --line: #ddd; --band: #faf6f0; }
* { box-sizing: border-box; }
body { margin: 0; color: var(--ink); background: #fff; font: 16px/1.55 "Segoe UI", Arial, sans-serif; }
main { max-width: 52rem; margin: 0 auto; padding: 1.5rem 1.25rem 4rem; }
h1 { color: var(--accent); font-size: 1.9rem; margin: 0.5rem 0 0.25rem; line-height: 1.2; }
h2 { color: var(--accent); font-size: 1.45rem; margin: 2.5rem 0 0.5rem; padding-bottom: 0.2rem;
     border-bottom: 2px solid var(--accent); }
h3 { font-size: 1.15rem; margin: 1.8rem 0 0.4rem; }
h4 { font-size: 1rem; margin: 1.4rem 0 0.3rem; }
p, ul, ol { margin: 0.5rem 0 0.8rem; }
li { margin: 0.2rem 0; }
code { font-family: Consolas, "Courier New", monospace; background: #f2f2f2; padding: 0 0.25em; border-radius: 3px; }
hr { border: 0; border-top: 1px solid var(--line); margin: 2rem 0; }
a { color: var(--accent); }
.table { overflow-x: auto; margin: 0.6rem 0 1rem; }
table { border-collapse: collapse; font-size: 0.9rem; }
th, td { border: 1px solid var(--line); padding: 0.25rem 0.5rem; text-align: left; vertical-align: top; }
th { background: var(--band); }
tr:nth-child(even) td { background: #fcfcfc; }
figure { margin: 1rem 0 1.4rem; text-align: center; }
img { max-width: 100%; height: auto; }
figcaption { color: var(--muted); font-size: 0.88rem; }
nav.toc { background: var(--band); border: 1px solid var(--line); border-radius: 6px; padding: 0.8rem 1.2rem; margin: 1rem 0 2rem; }
nav.toc h2 { border: 0; margin: 0 0 0.4rem; font-size: 1.2rem; }
nav.toc ol { margin: 0; padding-left: 1.4rem; }
nav.toc ol ol { list-style: none; padding-left: 1rem; font-size: 0.92rem; }
.top { font-size: 0.85rem; margin-left: 0.5rem; font-weight: normal; }
@media print { nav.toc, .top { display: none; } h2 { page-break-before: auto; } a { color: inherit; } }
"""


def slug(text, used):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"
    base, n = s, 2
    while s in used:
        s, n = f"{base}-{n}", n + 1
    used.add(s)
    return s


def inline(text):
    """Escape, then apply code spans, links, bold and italic."""
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append("<code>" + html.escape(part[1:-1], quote=False) + "</code>")
            continue
        s = html.escape(part, quote=False)
        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
        out.append(s)
    return "".join(out)


def strip_md(text):
    return re.sub(r"[*`]", "", text)


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def convert(md, title=None, base=None):
    """base: the folder that picture paths are relative to."""
    lines = md.replace("\r\n", "\n").split("\n")
    body, toc, used = [], [], set()
    i, n = 0, len(lines)
    page_title = title

    def is_block_start(s):
        return (s.startswith(("#", "![")) or s.startswith("|") or re.match(r"^(-{3,}|\*{3,})$", s)
                or re.match(r"^[-*] ", s) or re.match(r"^\d+\. ", s))

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s:
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            hid = slug(strip_md(text), used)
            if level == 1 and page_title is None:
                page_title = strip_md(text)
            if level in (2, 3):
                toc.append((level, hid, text))
            top = ' <a class="top" href="#toc">top</a>' if level == 2 else ""
            body.append(f'<h{level} id="{hid}">{inline(text)}{top}</h{level}>')
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,})$", s):
            body.append("<hr>")
            i += 1
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)\s]+\.png)\)$", s)
        if m:
            data = base64.b64encode((Path(base or ".") / m.group(2)).read_bytes()).decode("ascii")
            cap = inline(m.group(1))
            body.append(f'<figure><img alt="{html.escape(strip_md(m.group(1)))}" src="data:image/png;base64,{data}">'
                        f"<figcaption>{cap}</figcaption></figure>")
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            head, rest = rows[0], rows[1:]
            if rest and all(re.fullmatch(r":?-{2,}:?", c) for c in rest[0]):
                rest = rest[1:]
            t = ['<div class="table"><table>', "<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead>",
                 "<tbody>"]
            for r in rest:
                r = r + [""] * (len(head) - len(r))
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table></div>")
            body.append("\n".join(t))
            continue
        lm = re.match(r"^([-*]|\d+\.) ", s)
        if lm:
            ordered = lm.group(1)[0].isdigit()
            items = []
            while i < n:
                cur = lines[i]
                cs = cur.strip()
                mm = re.match(r"^([-*]|\d+\.) (.*)$", cs)
                if mm and not cur.startswith("  ") and (mm.group(1)[0].isdigit()) == ordered:
                    items.append(mm.group(2))
                    i += 1
                elif cs and cur.startswith((" ", "\t")) and items:
                    items[-1] += " " + cs
                    i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            body.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        para = [s]
        i += 1
        while i < n and lines[i].strip() and not is_block_start(lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        body.append("<p>" + inline(" ".join(para)) + "</p>")

    nav = ['<nav class="toc" id="toc"><h2>Contents</h2><ol>']
    open_sub = False
    for level, hid, text in toc:
        if level == 2:
            if open_sub:
                nav.append("</ol></li>")
                open_sub = False
            nav.append(f'<li><a href="#{hid}">{inline(text)}</a>')
            nav.append("<ol>")
            open_sub = True
        else:
            nav.append(f'<li><a href="#{hid}">{inline(text)}</a></li>')
    if open_sub:
        nav.append("</ol></li>")
    nav.append("</ol></nav>")
    nav_html = "\n".join(nav).replace("<ol>\n</ol></li>", "</li>")

    # The TOC goes after the first heading and the paragraphs that follow it (the title block).
    first_h2 = next((k for k, b in enumerate(body) if b.startswith("<h2") or b == "<hr>"), len(body))
    body = body[:first_h2] + [nav_html] + body[first_h2:]
    title_txt = html.escape(page_title or "Manual", quote=False)
    doc = ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
           "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
           f"<title>{title_txt}</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>\n"
           + "\n".join(body) + "\n</main>\n</body>\n</html>\n")
    return doc.encode("ascii", "xmlcharrefreplace").decode("ascii")


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip().split("\n\n")[0])
        return 2
    src, dst = Path(argv[1]), Path(argv[2])
    out = convert(src.read_text(encoding="utf-8"), base=src.parent)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(out.replace("\n", "\r\n").encode("ascii"))
    print(f"{dst}: {dst.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
