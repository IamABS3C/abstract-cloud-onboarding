"""Builders for content written in the guide's own markup (the snapshot's numbered steps, parts and figures), so a section
written here reads and behaves exactly like a step carried over from guide_parts.json: the same step head, the Done
checkbox, the "where" path, the "Done when" line and the zoomable figure. Text arguments are escaped; *_html are trusted."""
from __future__ import annotations

import struct
from html import escape as e
from pathlib import Path

SHOTS = Path(__file__).resolve().parent.parent / "shots"
CREDIT = "Lab workspace"


def webp_size(path: Path) -> tuple[int, int]:
    """Width and height from a WebP header (VP8X, VP8 or VP8L), so every figure carries its real size."""
    b = path.read_bytes()[:40]
    if b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        raise ValueError(f"{path.name} is not a WebP file")
    kind = b[12:16]
    if kind == b"VP8X":
        return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
    if kind == b"VP8 ":
        w, h = struct.unpack("<HH", b[26:30])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L":
        bits = int.from_bytes(b[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    raise ValueError(f"{path.name}: unknown WebP chunk {kind!r}")


def fig(name: str, caption: str, credit: str = CREDIT) -> str:
    """One screenshot from shots/, referenced relatively like the snapshot's figures."""
    w, h = webp_size(SHOTS / f"{name}.webp")
    src = f"shots/{name}.webp"
    return (f'<figure class="shot"><button class="zoom" type="button" data-src="{src}" aria-label="Enlarge: {e(caption)}">'
            f'<img src="{src}" width="{w}" height="{h}" loading="lazy" alt="{e(caption)}"></button>'
            f'<figcaption>{e(caption)}<span class="credit">{e(credit)}</span></figcaption></figure>')


def figs(*items: str) -> str:
    return f'<div class="figs">{"".join(items)}</div>' if items else ""


def where(*path: str) -> str:
    sep = '<span class="sep" aria-hidden="true">›</span>'
    return f'<p class="where" aria-label="Where">{sep.join(f"<span>{e(p)}</span>" for p in path)}</p>'


def kv(rows: list[tuple[str, str]], head: tuple[str, str] = ("Field", "Value")) -> str:
    """A two-column table; the values are trusted HTML."""
    body = "".join(f"<tr><th scope=row>{e(k)}</th><td>{v}</td></tr>" for k, v in rows)
    return f'<div class="tbl"><table class="kv"><thead><tr><th>{e(head[0])}</th><th>{e(head[1])}</th></tr></thead><tbody>{body}</tbody></table></div>'


def gcode(text: str, label: str) -> str:
    return (f'<div class="code"><div class="code-h"><span>{e(label)}</span>'
            f'<button type="button" class="copy" data-copy>Copy</button></div><pre><code>{e(text)}</code></pre></div>')


def step(sid: str, num: str, title: str, who: str, path: tuple[str, ...], body_html: str, done: str) -> str:
    """One numbered step in the guide's markup. `done` is trusted HTML after the bold "Done when"."""
    return (f'<li class="step" id="{e(sid)}"><div class="stephead"><span class="num">{e(num)}</span><div class="sh">'
            f'<h4>{e(title)}</h4><p class="who">{e(who)}</p></div>'
            f'<label class="mark"><input type="checkbox" data-step="{e(sid)}"> Done</label></div>'
            f'{where(*path) if path else ""}<div class="sbody">{body_html}'
            f'<p class="done"><span class="tick" aria-hidden="true"></span><b>Done when</b> {done}</p></div></li>')


def steps(items: list[str]) -> str:
    return f'<ol class="steps">{"".join(items)}</ol>'


def part(pid: str, kicker: str, title: str, lead_html: str, inner: str) -> str:
    lead = f"<p class=lead>{lead_html}</p>" if lead_html else ""
    return f'<section class="part" id="{e(pid)}"><p class="kicker">{e(kicker)}</p><h3>{e(title)}</h3>{lead}{inner}</section>'


def then_verify() -> str:
    """The line every deployment route ends with: the one checklist on the Prove tab."""
    return ('<p class="fine"><b>Then verify.</b> Every route ends at the same checklist: '
            '<a href="#prove-verify">Verify the deployment</a> on the Prove tab.</p>')
