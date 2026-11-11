"""How others do it: what each pipeline vendor's documentation says, grouped by topic, from compare.json (documented items of
the 2026-11-11 research only), with what this playbook does on the same topic and Microsoft's native options."""
from __future__ import annotations

from html import escape as e

from ..shell import Edition, View
from . import Ctx
from ._html import TAB_LABEL, section

C = "var(--blue)"
NATIVE = "What Microsoft offers natively"

# What the playbook does on each topic, and the tab that shows it.
ABSTRACT = {
    "Azure setup": ("One deployment from Deploy to Azure, with a screen for every step.", "build"),
    "Roles named": ("Every step names who does it: your Azure administrator, your Entra ID administrator or your Sentinel administrator.", "build"),
    "Tables written": ("A recommendation per source, into the table Microsoft's content reads, with what each option gives and costs.", "plan"),
    "Azure automation": ("Bicep or ARM, with a parameters file exported from your plan.", "automate"),
    "Discovery": ("A read-only report from inside your subscription, loaded straight into the plan.", "discover"),
    "Sentinel content": ("Microsoft's content reads the native tables unchanged, and Abstract's own content installs with the deployment: in Abstract's lab, "
                         "{solution_content_installed}.", "content"),
}

# How each row was taken from its source, labelled on the page so a summary is never read as a quote.
KIND_LABEL = {"quote": "Quote", "summary": "Summary of the vendor's page", "count": "Counted by Abstract from the vendor's page"}


def _rows(rows: list[dict]) -> str:
    out = []
    for r in rows:
        text = f"\u201c{e(r['quote'])}\u201d" if r["kind"] == "quote" else e(r["quote"])
        label = KIND_LABEL[r["kind"]]
        if r["vendor"] == "Microsoft" and r["kind"] == "summary":
            label = "Summary of Microsoft's page"
        out.append(f'<tr id="cmp-{e(r["id"])}" class="k-{e(r["kind"])}"><th scope="row">{e(r["vendor"])}</th><td>{text}</td>'
                   f'<td class="cite"><a class="cite" href="{e(r["url"])}" target="_blank" rel="noopener">[docs]</a>'
                   f'<span class="kind">{e(label)}</span><span>{e(r["retrieved"])}</span></td></tr>')
    return "".join(out)


def view(edition: Edition, ctx: Ctx) -> View:
    topics: list[str] = []
    for r in ctx.compare:
        if r["topic"] not in topics:
            topics.append(r["topic"])
    groups = []
    toc = []
    for i, topic in enumerate(t for t in topics if t != NATIVE):
        rows = [r for r in ctx.compare if r["topic"] == topic]
        abs_row = ""
        if topic in ABSTRACT:
            text, tab = ABSTRACT[topic]
            text = text.format(**{k: f["value"] for k, f in ctx.proof["facts"].items()})
            abs_row = (f'<tr class="abs"><th scope="row">Abstract</th><td>{e(text)}</td>'
                       f'<td class="cite"><a href="#{tab}">{e(TAB_LABEL[tab])} tab</a></td></tr>')
        sid = f"compare-{i + 1}"
        toc.append((sid, topic))
        groups.append(f'<div class="cmp" id="{sid}"><h3>{e(topic)}</h3><div class="tblwrap"><table class="tbl cmpt">'
                      f'<colgroup><col class="c1"><col><col class="c3"></colgroup><thead><tr><th>Vendor</th><th>What the documentation says</th><th>Source</th></tr></thead>'
                      f'<tbody>{_rows(rows)}{abs_row}</tbody></table></div></div>')
    native = [r for r in ctx.compare if r["topic"] == NATIVE]
    native_html = (f'<div class="cmp"><h3>{e(NATIVE)}</h3><div class="tblwrap"><table class="tbl cmpt"><colgroup><col class="c1"><col><col class="c3"></colgroup><thead><tr><th>From</th><th>What the documentation says</th><th>Source</th></tr></thead>'
                   f'<tbody>{_rows(native)}</tbody></table></div></div>')
    body = (
        section("compare-vendors", "How others do it", 'What each vendor\'s <span class="bar">documentation says.</span>',
                "Every row is a documented statement, quoted where the source quotes, with the link and the date we read it. Vendors whose "
                "documentation is not public are left out.", "".join(groups), C)
        + section("compare-native", "Microsoft", 'What Microsoft offers <span class="bar">natively.</span>',
                  "Microsoft's own building blocks, which every pipeline, Abstract included, works with.", native_html, C)
    )
    toc.append(("compare-native", "Microsoft natively"))
    return View("compare", "How others do it", C, "How others do it", 'The same job, <span class="bar">side by side.</span>',
                "What the pipeline vendors document for Microsoft Sentinel, topic by topic, next to what this playbook does.", toc, body)
