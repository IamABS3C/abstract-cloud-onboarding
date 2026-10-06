# Diagrams

Every template ships a diagram: `diagram.png` and `diagram.svg` for reading, and `diagram.drawio` for
editing in [diagrams.net](https://app.diagrams.net). The README embeds the PNG, and so does the app.
All three files are rendered from `diagram.spec.json` by `tools/diagrams/render.py`. Edit the spec,
not the outputs.

## The house frame

`render.py` wraps each spec in the same frame, so all diagrams read as one family:

- a title banner, with the template id under it;
- the customer's cloud on the left, headed by that cloud's own logo;
- the Abstract panel on the right, headed by the official Abstract lockup. It holds the node `abstract`
  and, when `template.yml` names an integration, an integration card (node id `abs-integration`);
- a legend: **data flow** (pink, solid), **access and trust** (amber, dashed) and **optional** (grey,
  dashed).

The spec describes only what is particular to the template: its nodes, groups and edges, plus a few
frame settings.

```json
{
  "frame": {
    "title": "Audit logs from every project reach Abstract",
    "subtitle": "One organization sink, one Pub/Sub topic, one pull subscription Abstract reads",
    "cloud_label": "Your Google Cloud organization",
    "height": 560,
    "abstract_y": 150,
    "abstract_sublabel": "pulls the subscription\nparses to ACS",
    "integration_y": 394
  },
  "pages": [{
    "groups": [{"id": "logproj", "label": "Logging project", "parent": "cloud", "x": 470, "y": 70, "w": 600, "h": 470}],
    "nodes": [
      {"id": "sink", "label": "Organization log sink", "icon": "gcp:cloud_logging", "x": 270, "y": 140,
       "builds": ["google_logging_organization_sink"]},
      {"id": "projects", "label": "Every project", "icon": "gcp:project", "x": 50, "y": 140, "existing": true}
    ],
    "edges": [{"from": "projects", "to": "sink", "label": "log entries"}]
  }]
}
```

## The accuracy rule

Every node inside the customer's cloud has one of two keys:

- **`builds`**: strings that appear in the template's code, such as a Terraform resource type,
  a CloudFormation type or logical id, or a Bicep resource type;
- **`"existing": true`**: something that is already there, which the diagram labels "already in place".

`render.py --check` and `tools/templates/tests/test_diagrams.py` also fail:

- a diagram with no edge to or from Abstract, unless `frame.no_data_path` is set for a template that
  moves no data;
- a missing icon file.

These checks exist because the first Google Cloud diagrams drew flows the code never built.

## Icons

| Write | Resolves to | Source |
|---|---|---|
| `aws:<name>` | The draw.io AWS architecture shape | `tools/diagrams/stencils/stencil-catalog.json` lists the valid names. An unknown name would render a blank square, so the catalog is checked |
| `azure:<category>/<file>` | `tools/diagrams/assets/azure/<category>/<file>.svg` | Microsoft's current Azure architecture icons, as bundled in draw.io |
| `gcp:<file>` | `tools/diagrams/assets/gcp/<file>.svg` | Google's official Cloud icon packs (core and legacy product icons) |
| `abstract:<file>` | `tools/diagrams/assets/abstract/<file>.svg` | The official Abstract logos |

Cloud logos for the boundary headers are in `tools/diagrams/assets/clouds/`. The `-on-dark` versions
turn the vendor's dark wordmark text white, which is the treatment the vendors themselves publish for
dark backgrounds.

## Render

```bash
bash scripts/venv-python.sh tools/diagrams/render.py <id> [<id> …]   # needs draw.io desktop installed
bash scripts/venv-python.sh tools/diagrams/render.py --check         # specs only, no draw.io
```

The draw.io exporter returns success even when it fails, so `render.py` judges success by the output
files. Always open the PNG and look at it. These are the problems that come up:

- **A line through a label.** Labels sit below icons. Don't exit a node from its bottom (`"exit": [0.5, 1]`)
  when a label is in the way: use a side exit such as `[1, 0.85]`.
- **A jog in the access edge.** Set `frame.integration_y` so the integration card is level with its
  target: `integration_y = 120 + (parent group y offsets) + node y + 39 − 152`.
- **Text over a border.** Raise `frame.height` or the group's `h`.
- **Labels colliding.** Move one with `"label_x"` (−1 is near the source, 1 near the target).

Layout grid: columns at x = 60, 330, 600 and 870, and rows at y = 110, 330 and 540, inside the
1110-wide cloud boundary.
