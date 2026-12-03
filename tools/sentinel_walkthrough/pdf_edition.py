"""The PDF edition of the Sentinel setup playbook, in the house document template, from the same content as the page.

    DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib ~/.claude/.venvs/abstract-doc/bin/python -m tools.sentinel_walkthrough.pdf_edition \
        [--template <cs-tech-guide/template>] [--out docs/public/sentinel-walkthrough/abstract-sentinel-playbook.pdf]

It renders the page's quick start and chapters (page.quick, page.chapters), then rewrites that HTML for print: every
expander opened, every method shown one after another, what the default choices hide left out of the quick start,
links inside the guide turned into plain text. The template (abstract_doc.py, frame.py, fonts, logos) is the CS kit's;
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
        if t in ("script", "style") or c & {"copy", "qtools", "chooser", "qx", "tabs", "close", "qcnt"} or a.get("id") in ("optins",):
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
    ctx = page.Ctx(mod)
    quick_html = page.quick(ctx)
    chs = page.chapters(ctx)
    shots = page.OUT / "shots"
    d = ad.Doc(short=T.SHORT, date="December 2026")
    d.head_links = [("QUICK START", "q-what"), ("CONTENTS", "contents")]
    d.cover(eyebrow="Abstract Security guide", title=[("Abstract Security for", False), ("Microsoft Sentinel", True)], lede=E(T.WHAT),
            hero=f'<img src="{(shots / "architecture.png").as_uri()}" style="width:100%;max-height:92mm;object-fit:contain;background:#fff;padding:3mm">',
            meta=[("Applies to", "Microsoft Sentinel and Azure Monitor"), ("Inside", f"Quick start and {len(chs)} chapters"), ("Prepared by", "Abstract Security")])
    ids: set[str] = set()

    def uid(x):
        k, i = x, 2
        while k in ids:
            k, i = f"{x}-{i}", i + 1
        ids.add(k)
        return k

    # quick start: the default choices (the Deploy to Azure form, Check Point), every step opened
    ch0 = d.chapter("QUICK START", [("Quick", False), ("start", True)], eyebrow="Start here",
                    lede="Every upfront fact, then the steps. This edition shows the Deploy to Azure form with Check Point as the worked example; the page follows your own choices.")
    cq = Conv(shots, quick=True)
    for sec in (k for k in parse(quick_html).kids if isinstance(k, Node)):
        title = next(sec.find(lambda x: x.tag == "h3")).text()
        kicker = next(sec.find(lambda x: "kicker" in x.cls())).text()
        body = [k for k in sec.kids if not (isinstance(k, Node) and (k.tag == "h3" or "kicker" in k.cls()))]
        pid = uid(sec.attrs["id"])
        if pid == "q-steps":
            p = d.part(ch0, pid, title, "<p>Each stage lists its steps in order, with a Done when for each. The chapter named under a step holds its full detail.</p>", eyebrow=kicker)
            stages = [x for x in sec.find(lambda x: "qs" in x.cls() and x.tag == "li") if "hidden" not in x.attrs]
            for i, st in enumerate(stages, 1):
                name = next(st.find(lambda x: "qt" in x.cls())).text()
                inner = next(st.find(lambda x: "qbody" in x.cls()))
                d.step(pid, uid(f"q-stage-{i}"), E(name), cq.kids(inner), crumb=name, label=str(i))
            del p
        else:
            d.part(ch0, pid, title, "".join(cq.one(k) for k in body), eyebrow=kicker)
    # chapters
    cc = Conv(shots, quick=False)
    for c in chs:
        ch = d.chapter(c["tab"].upper(), [(t, hi) for t, hi in c["words"]], eyebrow=f"{T.STAGE_NAME[c['stage']]} · chapter {c['num']}", lede=E(c["lede"]), id=uid(f"ch-{c['id']}"))
        for pid, title, lede, body in c["parts"]:
            root = parse(body)
            pre, steps = [], []
            for k in root.kids:
                if isinstance(k, Node) and k.tag == "details" and "qgroup" in k.cls():
                    steps.append(k)
                elif steps and not (isinstance(k, str) and not k.strip()):
                    steps.append(k)
                else:
                    pre.append(k)
            pid = uid(pid)
            d.part(ch, pid, title, "".join(cc.one(k) for k in pre), eyebrow=c["tab"], lede=lede)
            n = 0
            for k in steps:
                if isinstance(k, Node) and k.tag == "details":
                    n += 1
                    s = next(x for x in k.kids if isinstance(x, Node) and x.tag == "summary")
                    name = re.sub(r"\s+", " ", "".join(x if isinstance(x, str) else ("" if x.cls() & {"qcount", "opt"} else x.text()) for x in s.kids)).strip()
                    inner = "".join(cc.one(x) for x in k.kids if not (isinstance(x, Node) and x.tag == "summary"))
                    opts = "".join(f' <span class="st warn">{E(o.text())}</span>' for o in s.find(lambda x: "opt" in x.cls()))
                    d.step(pid, uid(k.attrs.get("id") or f"{pid}-{n}"), E(name) + opts, inner, crumb=name, label=str(n))
                else:   # loose content after the expanders belongs to the last step
                    d.steps[-1][1]["html"] += cc.one(k)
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
