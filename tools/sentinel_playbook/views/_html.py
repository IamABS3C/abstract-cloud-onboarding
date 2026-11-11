"""Small HTML builders the views share. Everything passed as text is escaped; *_html arguments are trusted markup."""
from __future__ import annotations

from html import escape as e

from ..shell import TABS

TAB_COLOUR = {t[0]: t[2] for t in TABS}
TAB_LABEL = {t[0]: t[1] for t in TABS}


def section(sid: str, kicker: str, title_html: str, lead_html: str | None, inner: str, colour: str = "var(--teal)", cls: str = "") -> str:
    lead = f'<p class="lead">{lead_html}</p>' if lead_html else ""
    return (f'<section class="blk{(" " + cls) if cls else ""}" id="{e(sid)}"><div class="wrap">'
            f'<p class="kick" style="--c:{colour}">{e(kicker)}</p><h2 class="disp">{title_html}</h2>{lead}{inner}</div></section>')


def code(text: str, label: str = "KQL") -> str:
    return (f'<div class="code"><div class="code-h"><span>{e(label)}</span>'
            f'<button type="button" class="copy" data-copy>Copy</button></div><pre><code>{e(text)}</code></pre></div>')


def steps(items: list[tuple[str, str, str | None]]) -> str:
    """Numbered steps: (title, body_html, portal path or None)."""
    lis = "".join(f'<li><b>{e(t)}</b><span>{body}</span>' + (f'<span class="path">{e(p)}</span>' if p else "") + "</li>"
                  for t, body, p in items)
    return f'<ol class="steps">{lis}</ol>'


def shot(uri: str | None, alt: str, caption: str) -> str:
    if not uri:
        return ""
    return f'<figure class="shotfig"><img src="{uri}" alt="{e(alt)}" loading="lazy"><figcaption class="cap">{e(caption)}</figcaption></figure>'


def beside(left_html: str, right_html: str) -> str:
    return f'<div class="shot">{left_html}<div>{right_html}</div></div>' if right_html else left_html


def table(head: list[str], rows: list[list[str]], cls: str = "") -> str:
    """rows hold trusted HTML cells."""
    th = "".join(f"<th>{e(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tblwrap"><table class="tbl{(" " + cls) if cls else ""}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def tab_link(tab: str, text: str | None = None) -> str:
    return f'<a href="#{e(tab)}">{e(text or TAB_LABEL[tab])}</a>'
