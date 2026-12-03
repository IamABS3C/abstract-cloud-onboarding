"""Shared page kit for the two customer guides (docs/public/sentinel-manual and docs/public/sentinel-arm).

One light, linear, printable page per guide: a title band, a short "before you start", then numbered steps. Each step says
what it does and why, shows the portal clicks with a screenshot, and gives the same step as Azure CLI and Azure PowerShell
in tabs, then a "Done when" check. No app shell, no tab bar across the page, no hidden routes.

Text arguments are escaped; arguments ending in _html are trusted markup."""
from __future__ import annotations

import base64
from html import escape as e
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LOGO = REPO / "tools/sentinel_playbook/assets"  # logos are inlined by the caller if wanted

CSS = r"""
:root{--bg:#fff;--fg:#17151a;--mut:#5d5663;--line:#e4dfe7;--soft:#f7f4f8;--pink:#C2004C;--hot:#FF216B;--teal:#00875f;
--amber:#8a5a00;--blue:#0b5c9e;--code:#16141a;--codefg:#ece9ee}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 Barlow,system-ui,sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:0 max(20px,env(safe-area-inset-left,0px))}
header.band{background:#060608;color:#fff;padding:36px 0 30px;border-bottom:4px solid var(--hot)}
header.band .kick{font:600 12px "JetBrains Mono",monospace;letter-spacing:.14em;text-transform:uppercase;color:var(--hot);margin:0 0 8px}
header.band h1{font:700 40px/1.1 "Barlow Semi Condensed",Barlow,sans-serif;margin:0 0 10px;text-wrap:balance}
header.band p{color:#cfcad4;max-width:70ch;margin:0}
nav.toc{border:1px solid var(--line);background:var(--soft);padding:14px 18px;margin:28px 0}
nav.toc ol{margin:6px 0 0;padding-left:22px;columns:2 300px}
h2{font:700 28px/1.2 "Barlow Semi Condensed",Barlow,sans-serif;margin:44px 0 10px;padding-top:14px;border-top:3px solid var(--hot)}
.step{border:1px solid var(--line);margin:22px 0;page-break-inside:avoid}
.step>.head{display:flex;gap:14px;align-items:baseline;padding:14px 18px;background:var(--soft);border-bottom:1px solid var(--line)}
.step>.head .n{font:700 15px "JetBrains Mono",monospace;color:#fff;background:var(--pink);padding:2px 9px}
.step>.head h3{margin:0;font:700 21px/1.25 "Barlow Semi Condensed",Barlow,sans-serif}
.step>.body{padding:6px 18px 16px}
.why{color:var(--mut)}
.where{font:500 13px "JetBrains Mono",monospace;color:var(--blue);margin:10px 0}
ol.clicks li{margin:5px 0}
table.kv{border-collapse:collapse;width:100%;margin:10px 0;font-size:15px}
table.kv th,table.kv td{border:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
table.kv thead th{background:var(--soft);font:600 12px "JetBrains Mono",monospace;letter-spacing:.06em;text-transform:uppercase;color:var(--mut)}
.tblwrap{overflow-x:auto}
code{font:14px "JetBrains Mono",ui-monospace,monospace;background:var(--soft);padding:1px 5px;overflow-wrap:anywhere}
.tabs{margin:14px 0}
.tabs .bar{display:flex;gap:0;border-bottom:2px solid var(--line)}
.tabs .bar button{font:600 14px Barlow,sans-serif;border:0;background:none;padding:8px 14px;cursor:pointer;color:var(--mut);border-bottom:3px solid transparent;margin-bottom:-2px}
.tabs .bar button[aria-selected=true]{color:var(--pink);border-bottom-color:var(--pink)}
.tabs .pane{padding-top:10px}
.tabs .pane[hidden]{display:none}
pre{background:var(--code);color:var(--codefg);padding:14px 16px;overflow-x:auto;font:13px/1.55 "JetBrains Mono",monospace;margin:8px 0;position:relative}
pre code{background:none;padding:0;color:inherit}
.copy{position:absolute;top:6px;right:6px;font:600 11px Barlow;background:#2a2730;color:#fff;border:0;padding:3px 8px;cursor:pointer}
figure{margin:14px 0}figure img{max-width:100%;border:1px solid var(--line)}
figcaption{font-size:13px;color:var(--mut);margin-top:4px}
.done{border-left:4px solid var(--teal);background:#eef8f4;padding:10px 14px;margin:14px 0 4px}
.done b{color:var(--teal)}
.note{border-left:4px solid var(--amber);background:#fbf5ea;padding:10px 14px;margin:12px 0}
.note b{color:var(--amber)}
.tag{display:inline-block;font:600 11px "JetBrains Mono",monospace;padding:0 6px;border:1px solid currentColor;margin-left:6px;vertical-align:middle}
.tag.ok{color:var(--teal)}.tag.src{color:var(--amber)}
.when{color:var(--mut);font-size:13px;margin-top:4px}ul.plain{margin:6px 0 10px;padding-left:22px}ul.plain li{margin:3px 0}
pre.sample{font-size:12px}
footer{margin:60px 0 40px;color:var(--mut);font-size:14px;border-top:1px solid var(--line);padding-top:14px}
@media print{.tabs .bar{display:none}.tabs .pane[hidden]{display:block}.copy{display:none}header.band{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""

JS = r"""
document.querySelectorAll('.tabs').forEach(t=>{const b=[...t.querySelectorAll('.bar button')],p=[...t.querySelectorAll('.pane')];
b.forEach((x,i)=>x.addEventListener('click',()=>{b.forEach((y,j)=>y.setAttribute('aria-selected',i===j));p.forEach((q,j)=>q.hidden=i!==j)}))});
document.querySelectorAll('pre').forEach(p=>{const c=document.createElement('button');c.className='copy';c.type='button';c.textContent='Copy';
c.onclick=()=>{navigator.clipboard.writeText(p.innerText.replace(/Copy$/,'')).then(()=>{c.textContent='Copied'}).catch(()=>{})};p.appendChild(c)});
"""

FONTS = ("https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700"
         "&family=Barlow+Semi+Condensed:wght@600;700&family=JetBrains+Mono:wght@400;500;600&display=swap")


def code(text: str) -> str:
    return f"<pre><code>{e(text)}</code></pre>"


def tabs(panes: list[tuple[str, str]]) -> str:
    """panes: (label, trusted html). First pane open; all panes print."""
    bar = "".join(f'<button type="button" role="tab" aria-selected="{str(i == 0).lower()}">{e(l)}</button>' for i, (l, _) in enumerate(panes))
    body = "".join(f'<div class="pane" role="tabpanel"{"" if i == 0 else " hidden"}>{h}</div>' for i, (_, h) in enumerate(panes))
    return f'<div class="tabs"><div class="bar" role="tablist">{bar}</div>{body}</div>'


def fig(src: str, caption: str) -> str:
    return f'<figure><img src="{e(src)}" alt="{e(caption)}" loading="lazy"><figcaption>{e(caption)}</figcaption></figure>'


def kv(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    """rows hold trusted HTML cells."""
    th = "".join(f"<th>{e(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tblwrap"><table class="kv"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def step(sid: str, n: str, title: str, why_html: str, inner_html: str, done_html: str | None = None) -> str:
    done = f'<div class="done"><b>Done when</b> {done_html}</div>' if done_html else ""
    return (f'<section class="step" id="{e(sid)}"><div class="head"><span class="n">{e(n)}</span><h3>{e(title)}</h3></div>'
            f'<div class="body"><p class="why">{why_html}</p>{inner_html}{done}</div></section>')


def page(title: str, kicker: str, lede: str, toc: list[tuple[str, str]], body_html: str, footer_html: str = "") -> str:
    """A complete standalone HTML document."""
    items = "".join(f'<li><a href="#{e(i)}">{e(t)}</a></li>' for i, t in toc)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><link rel="stylesheet" href="{FONTS}"><style>{CSS}</style></head><body>'
            f'<header class="band"><div class="wrap"><p class="kick">{e(kicker)}</p><h1>{e(title)}</h1><p>{e(lede)}</p></div></header>'
            f'<main class="wrap"><p class="note" style="margin-top:22px"><b>Setup playbook</b> The full setup, ARM template first, with every vendor and every file: '
            f'<a href="../sentinel-walkthrough/">Abstract Security for Microsoft Sentinel</a>.</p><nav class="toc" aria-label="Steps"><b>On this page</b><ol>{items}</ol></nav>{body_html}'
            f'<footer>{footer_html}</footer></main><script>{JS}</script></body></html>')


def data_uri(path: Path, mime: str = "image/webp") -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


# --- Additions for per-tab checks (2026-12-02). Existing functions above keep their signatures. ---------------------

def done(html: str) -> str:
    """A "Done when" box inside a tab pane (trusted html)."""
    return f'<div class="done"><b>Done when</b> {html}</div>'


def note(html: str) -> str:
    return f'<div class="note"><b>Note</b> {html}</div>'


def ran_tag(label: str) -> str:
    """A small tag saying where a block's text comes from: "Run in the lab" or "From Microsoft Learn"."""
    cls = "ok" if label == "Run in the lab" else "src"
    return f'<span class="tag {cls}">{e(label)}</span>'


def clicks(items: list[str]) -> str:
    """Numbered portal clicks (trusted html items)."""
    return '<ol class="clicks">' + "".join(f"<li>{i}</li>" for i in items) + "</ol>"
