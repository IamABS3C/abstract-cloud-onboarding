#!/usr/bin/env python3
"""Generate customer-editable draw.io architecture diagrams from a JSON spec.

Why this exists: hand-writing mxGraph XML is slow and error-prone, and the
failure is silent - an unresolvable stencil name still renders, just as a blank
coloured square, so a diagram can look structurally right and ship empty boxes.
This module owns the XML, applies the Abstract palette consistently, and pulls
stencil names from the verified catalog so a typo fails loudly at build time
instead of quietly in front of a customer.

The output is a plain-XML .drawio file. Uncompressed is deliberate: the customer
can open it in diagrams.net, edit it, and diff it in git.

Usage
-----
    python3 drawio_gen.py spec.json out.drawio
    python3 drawio_gen.py spec.json out.drawio --render svg,png

Spec
----
    {
      "title": "Log delivery",
      "theme": "dark",                     # dark | light
      "pages": [{
        "name": "Overview",
        "groups": [
          {"id":"acct","label":"Your AWS account","kind":"aws_cloud",
           "x":40,"y":40,"w":720,"h":420},
          {"id":"vpc","label":"VPC","kind":"vpc","parent":"acct",
           "x":40,"y":60,"w":420,"h":300}
        ],
        "nodes": [
          {"id":"s3","label":"Log bucket","icon":"aws:s3","parent":"acct",
           "x":80,"y":140,"sublabel":"cloudtrail/"},
          {"id":"q","label":"Queue","icon":"aws:sqs","parent":"acct","x":300,"y":140}
        ],
        "edges": [
          {"from":"s3","to":"q","label":"ObjectCreated","tone":"brand"}
        ]
      }]
    }

Coordinates for a child are relative to its parent group, which is how mxGraph
containers work; keeping that convention means a group can be moved in the
editor and its contents travel with it.
"""
from __future__ import annotations

import base64
import html
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
CATALOG = HERE / "stencils" / "stencil-catalog.json"
DRAWIO_APP = "/Applications/draw.io.app/Contents/MacOS/draw.io"

GCP_FILL = "#4285F4"   # Google blue. Override per node with "fill".

# ── Abstract palette ────────────────────────────────────────────────────────
# Deliberately the real brand values. A diagram that drifts off-palette reads as
# someone else's document.
FONT = "Barlow"
FONT_DISPLAY = "Barlow Semi Condensed"
FONT_MONO = "JetBrains Mono"

BRAND = {
    "pink": "#FF216B", "mid": "#E8005D", "deep": "#C2004C",
    "teal": "#01e69d", "amber": "#f5c61e", "blue": "#2e9bf0",
}

THEME = {
    "dark": {
        # The sign-in page's ground, not the flat brand black: a blue-grey
        # slate, so the pink reads hotter and the blue accent has somewhere to
        # live. Same values the product's own chrome uses.
        "bg": "#04060c", "ink": "#dfe3ec", "muted": "#8b93a7",
        "group_stroke": "#C2004C", "group_font": "#FF7BAA",
        "edge": "#FF216B", "edge_muted": "#7D7589", "node_font": "#ECEFF1",
        "panel": "#0d1322", "panel_line": "#2b3752",
    },
    "light": {
        "panel": "#F6F5F8", "panel_line": "#D8D4DE",
        "bg": "#FFFFFF", "ink": "#14121A", "muted": "#6D6676",
        "group_stroke": "#C2004C", "group_font": "#C2004C",
        "edge": "#C2004C", "edge_muted": "#8A8194", "node_font": "#14121A",
    },
}

# Group containers. grIcon values verified against the rendering engine.
GROUPS = {
    "aws_cloud":      ("mxgraph.aws4.group_aws_cloud_alt", "#C2004C"),
    "account":        ("mxgraph.aws4.group_account",       "#C2004C"),
    "region":         ("mxgraph.aws4.group_region",        "#2e9bf0"),
    "vpc":            ("mxgraph.aws4.group_vpc",           "#2e9bf0"),
    "subnet_public":  ("mxgraph.aws4.group_public_subnet", "#01e69d"),
    "subnet_private": ("mxgraph.aws4.group_private_subnet","#2e9bf0"),
    "security_group": ("mxgraph.aws4.group_security_group","#f5c61e"),
    "az":             ("mxgraph.aws4.group_availability_zone", "#948D9D"),
    "plain":          (None,                                "#948D9D"),
}

# Official service-category fills, so icons read as the vendor's own.
AWS_FILL = {
    "storage": "#7AA116", "compute": "#ED7100", "integration": "#E7157B",
    "database": "#C925D1", "network": "#8C4FFF", "security": "#DD344C",
    "analytics": "#8C4FFF", "management": "#E7157B", "ml": "#01A88D",
    "default": "#232F3E",
}


def _cat():
    if CATALOG.exists():
        return json.loads(CATALOG.read_text())
    return {"aws": {}, "azure": {}, "gcp": {}}


def _br(text):
    """Escape a label and turn its newlines into the break mxGraph needs.

    Under html=1 a literal newline is ignored, so multi-line labels silently
    ran together. The break must reach the file in its ESCAPED form -- a bare
    <br> is invalid inside an XML attribute and mxGraph drops the whole cell.
    """
    return "&lt;br&gt;".join(_esc(part) for part in str(text).split("\n"))


def _esc(s):
    return html.escape(str(s), quote=True)


class Diagram:
    def __init__(self, theme="dark", spec_dir=None, grid=False, animate=True):
        self.spec_dir = pathlib.Path(spec_dir) if spec_dir else pathlib.Path.cwd()
        self.t = THEME[theme]
        self.theme_name = theme
        self.cells = []
        self._n = 0
        self.catalog = _cat()
        # The canvas grid is draw.io's editing aid, not part of the picture, and
        # it prints into the exported SVG behind the content. Off by default;
        # anyone editing can turn it back on in the app.
        self.grid = grid
        # Flow animation on branded edges. It is the single cheapest way to make
        # a static architecture read as a DIRECTION rather than a wiring
        # diagram, and draw.io renders it natively in the app and in an
        # interactive SVG. A still export is unaffected.
        self.animate = animate
        # ABSOLUTE BOUNDS, accumulated as cells are added. The page used to
        # default to 1600x1000 and the exporter crops to the PAGE, so anything
        # past it vanished from the render while sitting correctly in the
        # .drawio -- a banner, three badges and two notes disappeared this way
        # and the file looked fine when opened in the app. Silent cropping is
        # the worst failure this generator has, because the artefact that gets
        # pasted into a doc is the export.
        self._origin = {"1": (0, 0)}
        self._max = [0, 0]

    def _record(self, id, parent, x, y, w, h):
        ox, oy = self._origin.get(str(parent), (0, 0))
        ax, ay = ox + x, oy + y
        self._origin[str(id)] = (ax, ay)
        self._max[0] = max(self._max[0], ax + w)
        self._max[1] = max(self._max[1], ay + h)

    def bounds(self, pad=60):
        """What the page must be to contain everything, plus a margin."""
        return int(self._max[0] + pad), int(self._max[1] + pad)

    # ── styles ──────────────────────────────────────────────────────────────
    def _group_style(self, kind, color=None):
        icon, default_col = GROUPS.get(kind, GROUPS["plain"])
        col = color or default_col
        pts = ("points=[[0,0],[0.25,0],[0.5,0],[0.75,0],[1,0],[1,0.25],[1,0.5],"
               "[1,0.75],[1,1],[0.75,1],[0.5,1],[0.25,1],[0,1],[0,0.75],[0,0.5],[0,0.25]];")
        s = (f"{pts}outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;"
             f"fontSize=12;fontStyle=0;container=1;pointerEvents=0;collapsible=0;"
             f"recursiveResize=0;shape=mxgraph.aws4.group;grStroke=1;"
             f"strokeColor={col};fillColor=none;verticalAlign=top;"
             f"fontColor={col};align=left;spacingLeft=30;")
        if icon:
            s += f"grIcon={icon};"
        return s

    def _node_style(self, icon, fill=None):
        """icon is 'aws:s3' | 'azure:<name>' | 'gcp:<name>' | 'img:<path>' | 'plain'.

        img: embeds a real logo file as a base64 data URI, so a diagram can carry
        actual brand marks instead of a labelled rectangle standing in for one.
        The file is inlined rather than linked because a .drawio referencing a
        local path breaks the moment the customer opens it on their machine.
        """
        if icon.startswith("img:"):
            # Resolved relative to the SPEC FILE, not the cwd. An absolute path
            # here gets published inside the spec JSON -- which leaks a home
            # directory and breaks the moment anyone else regenerates it.
            raw = pathlib.Path(icon[4:]).expanduser()
            path = raw if raw.is_absolute() else (self.spec_dir / raw)
            if not path.exists():
                raise FileNotFoundError(
                    f"image not found for node: {path}\n"
                    f"  A missing image renders as an empty box, not an error.")
            mime = "image/svg+xml" if path.suffix == ".svg" else f"image/{path.suffix.lstrip('.')}"
            b64 = base64.b64encode(path.read_bytes()).decode()
            return (f"shape=image;html=1;verticalLabelPosition=bottom;verticalAlign=top;"
                    f"align=center;imageAspect=1;fontColor={self.t['node_font']};fontSize=12;"
                    f"fontFamily={FONT};spacingTop=4;"
                    f"image=data:{mime},{b64};")

        if icon == "plain" or ":" not in icon:
            # A FILLED PANEL, not an outline. The product's own cards are a
            # gradient panel with a 1px line, and an unfilled rectangle on a
            # dark ground reads as absence -- the edges route visibly THROUGH
            # it, which is what made the first cut of these diagrams look like
            # a wiring schematic rather than an architecture.
            return (f"rounded=1;whiteSpace=wrap;html=1;"
                    f"fillColor={fill or self.t['panel']};"
                    f"strokeColor={self.t['panel_line']};fontColor={self.t['ink']};"
                    f"fontFamily={FONT};fontSize=12;arcSize=10;"
                    f"shadow=0;glass=0;")
        vendor, name = icon.split(":", 1)
        resolved, category = self._resolve(vendor, name)
        col = fill or AWS_FILL.get(category, AWS_FILL["default"])
        if vendor == "aws":
            return (f"sketch=0;outlineConnect=0;fontColor={self.t['node_font']};"
                    f"gradientColor=none;fillColor={col};strokeColor=none;dashed=0;"
                    f"verticalLabelPosition=bottom;verticalAlign=top;align=center;"
                    f"html=1;fontSize=12;fontFamily={FONT};spacingTop=4;shape=mxgraph.aws4.resourceIcon;"
                    f"resIcon={resolved};")
        # GCP stencils draw a WHITE GLYPH ON A COLOURED HEXAGON. With no fillColor
        # the hexagon defaults to white, so the glyph is white-on-white and the icon
        # renders as a blank shape -- visible, correctly sized, and completely
        # unreadable. It is not the blank-square failure (that is an unknown stencil
        # name) which is why the catalog check passes and the diagram still looks
        # wrong. Verified by rendering the same stencil with and without a fill.
        #
        # Azure/mscae stencils are monochrome white glyphs and read correctly on a
        # dark canvas, so they are left alone.
        gcp_fill = ""
        if vendor == "gcp":
            gcp_fill = f"fillColor={fill or GCP_FILL};"
        return (f"sketch=0;html=1;outlineConnect=0;fontColor={self.t['node_font']};"
                f"verticalLabelPosition=bottom;verticalAlign=top;align=center;"
                f"fontSize=11;{gcp_fill}shape={resolved};")

    def _resolve(self, vendor, name):
        """Fail loudly on an unknown stencil rather than shipping a blank box."""
        entries = self.catalog.get(vendor, {})
        if name in entries:
            e = entries[name]
            return e["shape"], e.get("category", "default")
        known = ", ".join(sorted(entries)[:12])
        raise KeyError(
            f"Unknown {vendor} stencil '{name}'.\n"
            f"  The catalog only lists names proven to render.\n"
            f"  Add it by running verify_stencils.py, or pick from: {known} ...\n"
            f"  Using an unverified name would render a blank coloured square."
        )

    # ── cells ───────────────────────────────────────────────────────────────
    def group(self, id, label, kind="plain", x=0, y=0, w=400, h=240,
              parent="1", color=None):
        self._record(id, parent, x, y, w, h)
        self.cells.append(
            f'<mxCell id="{_esc(id)}" value="{_esc(label)}" '
            f'style="{self._group_style(kind, color)}" vertex="1" parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return self

    def node(self, id, label, icon="plain", x=0, y=0, w=78, h=78,
             parent="1", sublabel=None, fill=None):
        # Every node style below sets html=1, and under html=1 mxGraph ignores a
        # literal newline -- it needs a <br>. Using "\n" here produced labels that
        # silently ran together ("Folders and projects current + future"), which
        # looks like a spec mistake rather than a renderer one. Escape the parts
        # separately so the tag survives.
        # The break must reach the file as the ESCAPED form. A literal "<br>" is
        # invalid inside an XML attribute, and mxGraph responds by silently
        # dropping the whole cell -- the groups still drew, every node vanished,
        # and the exporter still exited 0. The only tell was the PNG shrinking.
        # The sublabel is a smaller, muted second line in the body face, like the product's own
        # cards. Single quotes inside the inline HTML: a double quote would end the XML attribute.
        text = f"&lt;b&gt;{_br(label)}&lt;/b&gt;" if label else ""
        if sublabel:
            text += (f"&lt;br&gt;&lt;span style='font-size:10px;color:{self.t['muted']}'&gt;"
                     f"{_br(sublabel)}&lt;/span&gt;")
        self._record(id, parent, x, y, w, h)
        self.cells.append(
            f'<mxCell id="{_esc(id)}" value="{text}" '
            f'style="{self._node_style(icon, fill)}" vertex="1" parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return self

    def edge(self, src, dst, label="", tone="brand", dashed=False, parent="1",
             exit=(1, 0.5), entry=(0, 0.5), label_x=None):
        """Connect two cells.

        exit/entry pin where the line leaves and arrives, as (x, y) fractions of
        the node box. Without them the orthogonal router funnels a fan-out
        through one shared corridor, so three edges from one source overlap into
        what looks like a single chained line and their labels stack on top of
        each other. Pinning right-middle to left-middle keeps a fan readable.

        For a vertical flow pass exit=(0.5, 1), entry=(0.5, 0).

        label_x offsets the label along the edge (-1 near source, 1 near target)
        which is how you stop several parallel labels colliding.
        """
        self._n += 1
        col = {"brand": self.t["edge"], "muted": self.t["edge_muted"],
               "teal": BRAND["teal"], "amber": BRAND["amber"],
               "danger": BRAND["deep"]}.get(tone, self.t["edge"])
        # Animate the edges that carry DATA, never the ones that carry a
        # relationship. A muted edge means "this thing knows about that thing";
        # animating it would claim a flow that does not exist.
        flow = ";flowAnimation=1" if (self.animate and tone != "muted") else ""
        st = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;jettySize=auto;"
              f"orthogonalLoop=1;strokeColor={col};strokeWidth=2;"
              f"fontColor={self.t['ink']};fontFamily={FONT};fontSize=11;"
              f"labelBackgroundColor={self.t['bg']};"
              f"endArrow=blockThin;endFill=1{flow};")
        if exit:
            st += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
        if entry:
            st += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
        if dashed:
            st += "dashed=1;dashPattern=6 4;"

        geo = '<mxGeometry relative="1" as="geometry"/>'
        if label_x is not None:
            geo = (f'<mxGeometry x="{label_x}" relative="1" as="geometry">'
                   f'<mxPoint as="offset"/></mxGeometry>')
        self.cells.append(
            f'<mxCell id="e{self._n}" value="{_esc(label)}" style="{st}" '
            f'edge="1" parent="{_esc(parent)}" source="{_esc(src)}" target="{_esc(dst)}">'
            f'{geo}</mxCell>')
        return self

    def badge(self, id, text, x, y, w=150, h=26, parent="1", tone="brand"):
        """A small pill that sits ON the picture: a status, a lane, a warning.

        Overlays exist because some facts belong to a REGION rather than to a
        box -- "roadmap, not wired in", "no search slots", "lane C". Writing
        those into a node's label makes the node about the caveat; writing them
        into a note at the bottom means nobody reads them next to the thing
        they qualify.
        """
        col = {"brand": BRAND["pink"], "teal": BRAND["teal"],
               "amber": BRAND["amber"], "blue": BRAND["blue"],
               "muted": self.t["muted"]}.get(tone, BRAND["pink"])
        st = (f"rounded=1;arcSize=50;html=1;whiteSpace=wrap;"
              f"fillColor={self.t['bg']};strokeColor={col};strokeWidth=1;"
              f"fontColor={col};fontFamily={FONT_MONO};fontSize=10;"
              f"verticalAlign=middle;align=center;")
        self._record(id, parent, x, y, w, h)
        self.cells.append(
            f'<mxCell id="{_esc(id)}" value="{_esc(text)}" style="{st}" '
            f'vertex="1" parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return self

    def banner(self, id, title, subtitle="", x=40, y=20, w=900, h=64, parent="1"):
        """The diagram's own title block, in the brand's display face.

        An architecture that arrives with no title is one somebody has to be
        told the name of. This puts the name and the one-line claim ON the
        canvas, so the exported SVG is self-describing wherever it is pasted.
        """
        # SINGLE QUOTES INSIDE THE INLINE HTML, and this is not cosmetic.
        # The value is an XML ATTRIBUTE. A double quote in it closes the
        # attribute early, the document becomes malformed from that point, and
        # draw.io silently drops every cell that follows -- the banner, the
        # badges and the notes all vanished from the export while the .drawio
        # still opened in the app. The cells were in the file the whole time,
        # which is what made it look like a page-size problem.
        text = (f"&lt;span style='font-size:20px;color:{BRAND['pink']}'&gt;"
                f"&lt;b&gt;{_esc(title)}&lt;/b&gt;&lt;/span&gt;")
        if subtitle:
            text += f"&lt;br&gt;&lt;span style='font-size:11px'&gt;{_esc(subtitle)}&lt;/span&gt;"
        if '"' in text:
            raise ValueError("a double quote reached a cell value; it would "
                             "truncate the XML attribute and drop every later cell")
        self._record(id, parent, x, y, w, h + 8)
        st = (f"text;html=1;align=left;verticalAlign=middle;whiteSpace=wrap;"
              f"fontFamily={FONT_DISPLAY};fontColor={self.t['ink']};fontSize=20;")
        self.cells.append(
            f'<mxCell id="{_esc(id)}" value="{text}" style="{st}" '
            f'vertex="1" parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        # The sign-in page's hairline, under the title, as a brand signature.
        rule = (f"line;strokeWidth=2;html=1;strokeColor={BRAND['pink']};")
        self.cells.append(
            f'<mxCell id="{_esc(id)}-rule" value="" style="{rule}" vertex="1" '
            f'parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y + h - 6}" width="{min(w, 260)}" height="8" '
            f'as="geometry"/></mxCell>')
        return self

    def sequence(self, spec, parent="1"):
        """A sequence diagram: actors, lifelines, and ordered messages.

        WHY THIS EXISTS. Sequence diagrams were the one shape this generator
        could not make, so they stayed in mermaid -- which meant a repository
        that had standardised on editable .drawio still had five pictures a
        customer could not open or change. A flowchart cannot replace one
        either: a sequence carries ORDER and WHO WAITS, and flattening it into
        boxes loses exactly that.

        Laid out rather than free-positioned. Actors are evenly spaced across
        the top, each drops a dashed lifeline, and every message is one row
        further down -- so adding a message never requires re-measuring the
        picture by hand, which is how the hand-placed diagrams drifted.

        A self-call (from == to) draws as a loop back into the same lifeline
        rather than a zero-length arrow, because a zero-length arrow renders as
        a dot and reads as nothing happening.
        """
        x0 = spec.get("x", 40)
        y0 = spec.get("y", 160)
        aw = spec.get("actor_w", 190)
        ah = spec.get("actor_h", 52)
        gap = spec.get("gap", 250)
        step = spec.get("step", 58)
        actors = spec["actors"]
        msgs = spec.get("messages", [])

        centre = {}
        for i, a in enumerate(actors):
            ax = x0 + i * gap
            centre[a["id"]] = ax + aw / 2
            st = (f"rounded=1;whiteSpace=wrap;html=1;"
                  f"fillColor={self.t['panel']};strokeColor={BRAND['pink']};"
                  f"strokeWidth=1;fontColor={self.t['ink']};fontFamily={FONT};"
                  f"fontSize=12;arcSize=12;")
            self._record(a["id"], parent, ax, y0, aw, ah)
            self.cells.append(
                f'<mxCell id="{_esc(a["id"])}" value="{_esc(a["label"])}" '
                f'style="{st}" vertex="1" parent="{_esc(parent)}">'
                f'<mxGeometry x="{ax}" y="{y0}" width="{aw}" height="{ah}" '
                f'as="geometry"/></mxCell>')

        # The lifelines run the full height of the exchange, so they are drawn
        # once the message count is known.
        depth = y0 + ah + step * (len(msgs) + 1)
        for a in actors:
            cx = centre[a["id"]] - 1
            st = (f"line;direction=north;strokeColor={self.t['panel_line']};"
                  f"dashed=1;html=1;")
            lid = f'{a["id"]}-life'
            self._record(lid, parent, cx, y0 + ah, 2, depth - (y0 + ah))
            self.cells.append(
                f'<mxCell id="{_esc(lid)}" value="" style="{st}" vertex="1" '
                f'parent="{_esc(parent)}">'
                f'<mxGeometry x="{cx}" y="{y0 + ah}" width="2" '
                f'height="{depth - (y0 + ah)}" as="geometry"/></mxCell>')

        for i, m in enumerate(msgs):
            my = y0 + ah + step * (i + 1)
            src, dst = centre[m["from"]], centre[m["to"]]
            tone = m.get("tone", "brand")
            col = {"brand": BRAND["pink"], "teal": BRAND["teal"],
                   "amber": BRAND["amber"], "blue": BRAND["blue"],
                   "muted": self.t["edge_muted"]}.get(tone, BRAND["pink"])
            dash = ";dashed=1" if m.get("dashed") else ""
            mid = f"seq{self._n}"; self._n += 1
            if m["from"] == m["to"]:
                # A self-call: out and back on the same lifeline.
                st = (f"html=1;rounded=1;edgeStyle=orthogonalEdgeStyle;"
                      f"strokeColor={col};strokeWidth=2;fontColor={self.t['ink']};"
                      f"fontFamily={FONT};fontSize=10;align=left;"
                      f"labelBackgroundColor={self.t['bg']};"
                      f"endArrow=blockThin;endFill=1{dash};"
                      f"exitX=0.5;exitY=0;entryX=0.5;entryY=0;")
                geo = (f'<mxGeometry relative="1" as="geometry">'
                       f'<mxPoint x="{src}" y="{my}" as="sourcePoint"/>'
                       f'<mxPoint x="{src}" y="{my + 26}" as="targetPoint"/>'
                       f'<Array as="points"><mxPoint x="{src + 70}" y="{my}"/>'
                       f'<mxPoint x="{src + 70}" y="{my + 26}"/></Array>'
                       f'</mxGeometry>')
                self._record(mid, parent, src, my, 90, 30)
            else:
                st = (f"html=1;rounded=0;edgeStyle=none;strokeColor={col};"
                      f"strokeWidth=2;fontColor={self.t['ink']};fontFamily={FONT};"
                      f"fontSize=10;labelBackgroundColor={self.t['bg']};"
                      f"endArrow=blockThin;endFill=1{dash};verticalAlign=bottom;")
                geo = (f'<mxGeometry relative="1" as="geometry">'
                       f'<mxPoint x="{src}" y="{my}" as="sourcePoint"/>'
                       f'<mxPoint x="{dst}" y="{my}" as="targetPoint"/>'
                       f'</mxGeometry>')
                self._record(mid, parent, min(src, dst), my - 14,
                             abs(dst - src), 28)
            self.cells.append(
                f'<mxCell id="{mid}" value="{_esc(m.get("label", ""))}" '
                f'style="{st}" edge="1" parent="{_esc(parent)}">{geo}</mxCell>')
        return self

    def note(self, id, text, x, y, w=260, h=60, parent="1"):
        st = (f"text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;"
              f"fontFamily={FONT};fontColor={self.t['muted']};fontSize=11;")
        self._record(id, parent, x, y, w, h)
        self.cells.append(
            f'<mxCell id="{_esc(id)}" value="{_esc(text)}" style="{st}" '
            f'vertex="1" parent="{_esc(parent)}">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return self

    def page_xml(self, name, w=1600, h=1000):
        body = "".join(self.cells)
        return (
            f'<diagram id="{_esc(name)}" name="{_esc(name)}">'
            f'<mxGraphModel dx="1400" dy="900" grid="{1 if self.grid else 0}" '
            f'gridSize="10" guides="1" '
            f'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
            f'pageWidth="{w}" pageHeight="{h}" background="{self.t["bg"]}" math="0" shadow="0">'
            f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{body}</root>'
            f'</mxGraphModel></diagram>')


def build(spec, spec_dir=None):
    pages = []
    for p in spec.get("pages", []):
        d = Diagram(spec.get("theme", "dark"), spec_dir=spec_dir,
                    grid=spec.get("grid", False),
                    animate=spec.get("animate", True))
        for g in p.get("groups", []):
            d.group(g["id"], g.get("label", ""), g.get("kind", "plain"),
                    g.get("x", 0), g.get("y", 0), g.get("w", 400), g.get("h", 240),
                    g.get("parent", "1"), g.get("color"))
        for n in p.get("nodes", []):
            d.node(n["id"], n.get("label", ""), n.get("icon", "plain"),
                   n.get("x", 0), n.get("y", 0), n.get("w", 78), n.get("h", 78),
                   n.get("parent", "1"), n.get("sublabel"), n.get("fill"))
        for e in p.get("edges", []):
            d.edge(e["from"], e["to"], e.get("label", ""), e.get("tone", "brand"),
                   e.get("dashed", False), e.get("parent", "1"),
                   tuple(e["exit"]) if "exit" in e else (1, 0.5),
                   tuple(e["entry"]) if "entry" in e else (0, 0.5),
                   e.get("label_x"))
        if p.get("banner"):
            b = p["banner"]
            d.banner(b.get("id", "banner"), b.get("title", ""), b.get("subtitle", ""),
                     b.get("x", 40), b.get("y", 20), b.get("w", 900), b.get("h", 64),
                     b.get("parent", "1"))
        if p.get("sequence"):
            d.sequence(p["sequence"], p["sequence"].get("parent", "1"))
        for i, bd in enumerate(p.get("badges", [])):
            d.badge(bd.get("id", f"badge{i}"), bd["text"], bd["x"], bd["y"],
                    bd.get("w", 150), bd.get("h", 26), bd.get("parent", "1"),
                    bd.get("tone", "brand"))
        for i, nt in enumerate(p.get("notes", [])):
            d.note(nt.get("id", f"note{i}"), nt["text"], nt["x"], nt["y"],
                   nt.get("w", 260), nt.get("h", 60), nt.get("parent", "1"))
        # COMPUTED, not assumed. A spec may still pin width/height, but the
        # default is whatever contains the content.
        bw, bh = d.bounds()
        pages.append(d.page_xml(p.get("name", "Page"),
                                p.get("width", bw), p.get("height", bh)))
    return f'<mxfile host="app.diagrams.net" type="device">{"".join(pages)}</mxfile>'


def render(path, formats=("svg",), scale=2):
    """Export with the desktop app. Optional - the .drawio is the deliverable.

    The exporter's exit status cannot be trusted: it returns 0 for a missing
    input, a corrupt file, and an unrecognised format (in that last case it
    silently writes a PDF under whatever extension you asked for). Unknown
    flags are dropped rather than rejected, so a typo fails open too.

    So success is decided by evidence - the output file has to exist, be
    non-empty, and the run must not have printed an error - never by the
    return code.
    """
    app = pathlib.Path(DRAWIO_APP)
    if not app.exists():
        print(f"draw.io desktop not found at {app}; skipping render",
              file=sys.stderr)
        return []

    valid = {"pdf", "png", "jpg", "jpeg", "svg", "xml", "html"}
    out = []
    for fmt in formats:
        fmt = fmt.strip().lower()
        if fmt not in valid:
            print(f"refusing to export '{fmt}': not a supported format "
                  f"({', '.join(sorted(valid))}). The exporter would silently "
                  f"write a PDF with that extension.", file=sys.stderr)
            continue

        o = path.with_suffix(f".{fmt}")
        before = o.stat().st_mtime if o.exists() else None
        cmd = [str(app), "--no-sandbox", "--export", "--format", fmt,
               "--output", str(o), str(path)]
        if fmt in ("png", "svg"):
            cmd += ["--border", "36"]   # the exporter crops to the content; keep a margin
        if fmt == "png":
            cmd += ["--scale", str(scale)]

        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            print(f"export of {fmt} timed out", file=sys.stderr)
            continue

        combined = (p.stdout or "") + (p.stderr or "")
        if "Error:" in combined:
            print(f"export of {fmt} failed: "
                  f"{[l for l in combined.splitlines() if 'Error:' in l][:1]}",
                  file=sys.stderr)
            continue
        if not o.exists() or o.stat().st_size == 0:
            print(f"export of {fmt} produced no output", file=sys.stderr)
            continue
        if before is not None and o.stat().st_mtime == before:
            print(f"export of {fmt} left a stale file untouched", file=sys.stderr)
            continue
        out.append(o)
    return out


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    spec_path = pathlib.Path(sys.argv[1])
    spec = json.loads(spec_path.read_text())
    out = pathlib.Path(sys.argv[2])
    out.write_text(build(spec, spec_dir=spec_path.parent))
    print(f"wrote {out}")
    if "--render" in sys.argv:
        fmts = sys.argv[sys.argv.index("--render") + 1].split(",")
        for f in render(out, fmts):
            print(f"rendered {f}")


if __name__ == "__main__":
    main()
