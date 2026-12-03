"""The PDF edition of the Sentinel setup playbook, in the house document template, from the same content as the page.

    DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib ~/.claude/.venvs/abstract-doc/bin/python -m tools.sentinel_walkthrough.pdf_edition \
        [--template <cs-tech-guide/template>] [--out docs/public/sentinel-walkthrough/abstract-sentinel-playbook.pdf]

It follows the page's order: the method chooser as a table, one chapter per method card with its numbered steps (each
with its More detail, what that method's default choices hide left out), Check it worked, then the Reference. Every
expander is opened and links inside the guide are turned into plain text. The template (abstract_doc.py, frame.py, fonts, logos) is the CS kit's;
it is read from --template and never copied here.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from tools.sentinel_walkthrough import page, page_text as T

E = html.escape
DEFAULT_TEMPLATE = Path.home() / "Documents/GitHub/abstract-cs-kit/skills/cs-tech-guide/template"
VOID = {"br", "img", "input", "hr", "meta", "link"}


class Node:
    def __init__(self, tag, attrs=None):
        self.tag, self.attrs, self.kids = tag, dict(attrs or []), []

    def cls(self) -> set:
        return set((self.attrs.get("class") or "").split())

    def text(self) -> str:
        return "".join(k if isinstance(k, str) else k.text() for k in self.kids)

    def find(self, pred):
        for k in self.kids:
            if isinstance(k, Node):
                if pred(k):
                    yield k
                yield from k.find(pred)


class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        n = Node(tag, [(k, "" if v is None else v) for k, v in attrs])
        self.stack[-1].kids.append(n)
        if tag not in VOID:
            self.stack.append(n)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].kids.append(data)


def parse(fragment: str) -> Node:
    p = _P()
    p.feed(fragment)
    return p.root


class Conv:
    """Page HTML to the document template's HTML."""

    def __init__(self, shots: Path, quick: bool):
        self.shots, self.quick = shots, quick

    def kids(self, n: Node) -> str:
        return "".join(self.one(k) for k in n.kids)

    def one(self, n) -> str:
        if isinstance(n, str):
            return E(n, quote=False)
        c, a, t = n.cls(), n.attrs, n.tag
        if "hidden" in a and "pane" not in c:
            return "" if self.quick or "data-when" not in a else self._open(n)
        return self._open(n)

    def _open(self, n: Node) -> str:
        c, a, t = n.cls(), n.attrs, n.tag
        if t in ("script", "style") or c & {"copy", "qtools", "chooser", "qx", "tabs", "close", "qcnt", "fdone", "fnav"} or a.get("id") in ("optins",):
            return ""
        if "mtabs" in c:
            labels = [b.text() for b in next(n.find(lambda x: "tabs" in x.cls())).kids if isinstance(b, Node)]
            panes = [k for k in n.kids if isinstance(k, Node) and "pane" in k.cls()]
            return "".join(f'<p class="mlab"><b>{E(lab)}</b></p>{self.kids(p)}' for lab, p in zip(labels, panes))
        if "codewrap" in c:
            lang = next(iter(n.find(lambda x: "lang" in x.cls())), None)
            code = next(n.find(lambda x: x.tag == "code")).text()
            return (f'<p class="mlab">{E(lang.text())}</p>' if lang else "") + f'<pre class="kq">{E(code)}</pre>'
        if t == "details":
            s = next((k for k in n.kids if isinstance(k, Node) and k.tag == "summary"), None)
            title = ""
            if s is not None:
                meta = [x.text() for x in s.find(lambda x: bool(x.cls() & {"qcount"}))]
                opts = [x.text() for x in s.find(lambda x: "opt" in x.cls())]
                main = "".join(k if isinstance(k, str) else ("" if k.cls() & {"qcount", "opt", "qx", "qsw", "qn"} else k.text()) for k in s.kids).strip()
                why = [x.text() for x in s.find(lambda x: "qsw" in x.cls())]
                title = f"<h3>{E(main)}" + (f' <span class="st info">{E(meta[0])}</span>' if meta and meta[0] else "") + "".join(f' <span class="st warn">{E(o)}</span>' for o in opts) + "</h3>"
                title += f"<p>{E(why[0])}</p>" if why and why[0] else ""
            return title + "".join(self.one(k) for k in n.kids if not (isinstance(k, Node) and k.tag == "summary"))
        if t == "figure":
            img = next(n.find(lambda x: x.tag == "img"), None)
            cap = next(n.find(lambda x: x.tag == "figcaption"), None)
            if img is None:
                return ""
            src = (self.shots.parent / img.attrs["src"]).resolve()
            return f'<div class="fig"><img src="{src.as_uri()}" alt="">' + (f"<p class=\"cap\">{E(cap.text())}</p>" if cap else "") + "</div>"
        if t == "a":
            href = a.get("href", "")
            inner = self.kids(n)
            if href.startswith("http"):
                return f'<a href="{E(href)}">{inner}</a>'
            if "dl" in c:
                return f"<code>{inner}</code>"
            return inner
        if t == "button":
            return f"<code>{self.kids(n)}</code>" if c & {"dlbtn", "btn"} else self.kids(n)
        if "callout" in c:
            kind = "warn" if "warn" in c else "docs"
            return f'<aside class="callout {kind}">{self.kids(n)}</aside>'
        if "qdone" in c:
            return f'<div class="done">{self.kids(n)}</div>'
        if "big6" in c:
            cells = []
            for d in (k for k in n.kids if isinstance(k, Node)):
                sp = [k for k in d.kids if isinstance(k, Node)]
                cells.append(f"<td><b>{E(sp[0].text())}</b><span>{E(sp[1].text())}</span></td>")
            return f'<table class="stats"><tr>{"".join(cells[:3])}</tr></table><table class="stats"><tr>{"".join(cells[3:])}</tr></table>'
        if "qflow" in c:
            return '<p class="flow">' + " <i>·</i> ".join(f"<b>{E(k.text())}</b>" for k in n.kids if isinstance(k, Node) and k.tag == "span") + "</p>"
        if "qdeep" in c:
            return f'<p class="deep">{E(re.sub(r"\\s+", " ", n.text()))}</p>'
        if "tbl" in c:
            tb = next(n.find(lambda x: x.tag == "table"))
            ncol = len(list(next(tb.find(lambda x: x.tag == "tr")).find(lambda x: x.tag == "th")))
            return f'<div class="tbl{" dense" if ncol > 3 else ""}">{self.one(tb)}</div>'
        if t in ("section", "div", "span", "li", "ul", "ol", "p", "table", "thead", "tbody", "tr", "td", "th", "b", "i", "code", "em", "br", "pre", "h3", "h4", "small", "label", "fieldset", "legend"):
            if t == "br":
                return "<br>"
            keep = "".join(f' {k}="{E(v)}"' for k, v in a.items() if k in ("colspan",))
            klass = " ".join(c & {"muted", "small", "qlist", "qacts", "donelist", "opt", "rectag", "vh", "lead", "lead2"})
            tag = "div" if t in ("section", "fieldset") else "b" if t == "legend" else t
            return f'<{tag}{keep}{" class=" + chr(34) + klass + chr(34) if klass else ""}>{self.kids(n)}</{tag}>'
        return self.kids(n)


EXTRA_CSS = """
.mlab{font:500 7.5pt/1.3 AbsMono;letter-spacing:.1em;text-transform:uppercase;color:#6b6b7a;margin:3mm 0 1mm}
.fig{margin:3mm 0;break-inside:avoid} .fig img{max-width:100%;max-height:120mm;border:.3mm solid #dad4de} .fig .cap{font-size:8pt;color:#6b6b7a;margin:1mm 0 0}
.flow b{border:.3mm solid #dad4de;padding:1mm 2mm;font-weight:600} .flow i{color:#E8005D;font-style:normal}
.deep{font-size:8pt;color:#6b6b7a}
.muted{color:#6b6b7a} .small{font-size:8pt}
.opt,.rectag{font:500 6.5pt/1.3 AbsMono;letter-spacing:.06em;text-transform:uppercase;border:.2mm solid #b58900;padding:.3mm 1mm;margin-left:1.5mm}
h3{break-after:avoid} pre.kq{break-inside:auto}
.tbl td,.tbl th{overflow-wrap:anywhere;word-break:break-word} .tbl table{table-layout:fixed;width:100%}
.donelist{list-style:none;padding:0} .donelist li{border-left:1mm solid #01e69d;background:#e8fbf4;padding:2mm 3mm;margin:0 0 1.5mm}
ol.qacts li{margin:0 0 1.2mm}
ul ul,ol ul,li ul{list-style-type:disc}
"""


def build(template: Path, out: Path) -> bool:
    sys.path.insert(0, str(template))
    import abstract_doc as ad   # noqa: E402  (the kit's template, read in place)

    mod = page.model()
    base = page.Ctx(mod)
    shots = page.OUT / "shots"
    d = ad.Doc(short=T.SHORT, date="December 2026")
    d.head_links = [("METHODS", "methods"), ("CONTENTS", "contents")]
    d.cover(eyebrow="Abstract Security guide", title=[("Abstract Security for", False), ("Microsoft Sentinel", True)], lede=E(T.WHAT),
            hero=f'<img src="{(shots / "architecture.png").as_uri()}" style="width:100%;max-height:92mm;object-fit:contain;background:#fff;padding:3mm">',
            meta=[("Applies to", "Microsoft Sentinel and Azure Monitor"), ("Inside", f"{len(T.CARDS)} setup methods, each with its numbered steps, and the Reference"),
                  ("Prepared by", "Abstract Security")])
    ids: set[str] = set()

    def uid(x):
        k, i = x, 2
        while k in ids:
            k, i = f"{x}-{i}", i + 1
        ids.add(k)
        return k

    # the method chooser, as a table
    ways = {w[0]: w for w in T.WAYS}
    rows = "".join(f"<tr><td><b>{E(title)}</b>" + (' <span class="rectag">Recommended</span>' if meth == "template-portal" else "") + f"</td><td>{E(line)}</td>"
                   f"<td>{E(ways[meth][3])}</td><td>{len(page.flow_ids(mod, dict(base.default, method=meth))) + 1}</td></tr>" for meth, _h, title, line in T.CARDS)
    ch0 = d.chapter("METHODS", [("Choose your", False), ("method", True)], eyebrow="Start here", id=uid("ch-methods"),
                    lede="Pick one way to set it up, then follow that chapter's numbered steps from 1 to the end.")
    d.part(ch0, uid("methods"), "The setup methods", f'<aside class="callout docs"><b>Recommended.</b> {E(T.RECOMMEND)}</aside>'
           '<div class="tbl dense"><table><thead><tr><th>Method</th><th>Best for</th><th>What you need</th><th>Steps</th></tr></thead>'
           f"<tbody>{rows}</tbody></table></div>"
           "<p>Azure PowerShell: where a step has a PowerShell command, the Azure CLI chapters print it beside the Azure CLI command. "
           "The steps count Check it worked, the last step of every method. This edition shows CEF sources; the page follows your own vendors and options.</p>",
           eyebrow="Choose your method")
    # one chapter per method: its numbered steps, each with its More detail
    for meth, _h, title, line in T.CARDS:
        ctx = page.Ctx(mod, answers=dict(base.default, method=meth))
        parts = page.all_parts_cache(ctx)
        cq = Conv(shots, quick=True)
        ch = d.chapter(title.upper(), [(title, True)], eyebrow="Setup method", lede=E(line), id=uid(f"ch-{meth}"))
        pid = uid(f"{meth}-steps")
        flow = page.flow_ids(mod, ctx.default)
        d.part(ch, pid, f"{title}: the steps", f"<p>{len(flow) + 1} steps, in order. Each ends with its Done when.</p>", eyebrow=title)
        for n, sid in enumerate(flow, 1):
            s = ctx.steps[sid]
            name = "Collect the six destination values" if sid == "abstract-settings" and meth == "template-portal" else page.plain(page._title(s))
            why = (page.sentences(page.why_text(s)) or [""])[0]
            body = cq.kids(parse(page.quick_terms(f"<p>{page.ch(why)}</p>" + page.step_body(ctx, s))))
            more = page.step_more(ctx, s, parts)
            if more:
                body += '<p class="mlab">More detail</p>' + cq.kids(parse(more))
            d.step(pid, uid(f"{meth}-{sid}"), E(name), body, crumb=name, label=str(n))
        d.step(pid, uid(f"{meth}-check"), "Check it worked", '<p>Run the checks in the chapter Check it worked.</p>', crumb="Check it worked", label=str(len(flow) + 1))
    # check it worked, once for every method
    chk = d.chapter("CHECK", [("Check it", False), ("worked", True)], eyebrow="The last step", id=uid("ch-check"),
                    lede="One query for each table you chose, the error table, and what keeps watching afterwards.")
    d.part(chk, uid("check"), "Check it worked", Conv(shots, quick=False).kids(parse(page.check_section(base).split("</h2></div>", 1)[1].rsplit("</section>", 1)[0])), eyebrow="Check it worked")
    # the Reference
    ref = d.chapter("REFERENCE", [("Reference", True)], eyebrow="When you need it", id=uid("ch-reference"),
                    lede="Every file, every setting, every vendor and table, scenarios, how many Abstract destinations, and the limits.")
    parts = page.all_parts_cache(base)
    cr = Conv(shots, quick=False)
    for gid, title, line, pids in page.REF_GROUPS:
        html_ = "".join(page.rpart(p.replace("@", "-"), *parts[p.split("@")[0]]) for p in pids)
        d.part(ref, uid(gid), title, cr.kids(parse(html_)), eyebrow="Reference", lede=E(line))
    css = template / "abstract_doc.css"
    orig = ad.Doc.html

    def with_css(self):
        return orig(self).replace("</style>", EXTRA_CSS + "</style>", 1)
    ad.Doc.html = with_css
    del css
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = d.build(out, keep_html=False)
    for extra in (out.with_suffix(".frame.json"),):
        extra.unlink(missing_ok=True)
    import pymupdf   # screenshots are embedded as raw pixels: recompress them and pack the file
    doc = pymupdf.open(out)
    if hasattr(doc, "rewrite_images"):
        doc.rewrite_images(dpi_threshold=170, dpi_target=150, quality=82)
    doc.set_metadata({"title": T.TITLE + ": setup playbook", "author": "Abstract Security"})
    tmp = out.with_suffix(".tmp.pdf")
    doc.save(tmp, garbage=4, deflate=True)
    doc.close()
    tmp.replace(out)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    ap.add_argument("--out", type=Path, default=page.OUT / "abstract-sentinel-playbook.pdf")
    a = ap.parse_args(argv)
    ok = build(a.template, a.out)
    print(a.out, "ok" if ok is not False else "frame refused")
    return 0 if ok is not False else 1


if __name__ == "__main__":
    sys.exit(main())
