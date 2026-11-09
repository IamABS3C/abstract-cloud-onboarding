"""Light sheet banners for the discovery report: white background, black Abstract logo, pink accents.
Customer documents are light since 2026-11-01. Needs rsvg-convert (brew install librsvg).

    python3 make_banners.py "<customer name>" <outDir> <YYYY-MM-DD> [sample]
"""
import html
import pathlib
import re
import subprocess
import sys

LOGO = pathlib.Path.home() / '.claude/projects/-Users-mherbert/memory/assets/abstract-logo-black.svg'
BANNERS = [('overview', 'Sentinel discovery', 'What the workspace collects, costs and detects'),
           ('tables', 'Tables and decisions', 'One row per table, with a suggested route to discuss'),
           ('devices', 'Devices sending to Sentinel', 'One row per CEF product and Syslog host'),
           ('connectors', 'Connectors and collection', 'Data connectors, health, agents and collection rules'),
           ('detections', 'Detections', 'Analytics rules and the tables they read'),
           ('cost', 'Cost and options', 'List-price cost by route, benefits and the data lake'),
           ('readiness', 'Deployment readiness', 'What decides the template settings, and what to fix first')]


def logo_group(x, y, h):
    svg = LOGO.read_text(encoding='utf-8')
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    inner = re.sub(r'^.*?<svg[^>]*>|</svg>\s*$', '', svg, flags=re.S)
    s = h / vb[3]
    return f'<g transform="translate({x},{y}) scale({s})">{inner}</g>', vb[2] * s


def banner(name, title, sub, today):
    W, H = 1600, 150
    logo, lw = logo_group(48, 44, 56)
    lx = 48 + lw + 36
    e = html.escape
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<rect width="{W}" height="{H}" fill="#FFFFFF"/>
{logo}
<rect x="{lx - 18}" y="34" width="1.5" height="82" fill="#E2E0E8"/>
<text x="{lx}" y="62" font-family="JetBrains Mono, Menlo, monospace" font-size="18" font-weight="700" letter-spacing="3" fill="#C2004C">{e(name.upper()[:48])}</text>
<text x="{lx}" y="108" font-family="Barlow, Arial, sans-serif" font-size="44" font-weight="700" fill="#16151C">{e(title)}</text>
<text x="{W - 48}" y="62" text-anchor="end" font-family="JetBrains Mono, Menlo, monospace" font-size="16" font-weight="600" letter-spacing="2.5" fill="#6B6977">AS OF {e(today)}</text>
<text x="{W - 48}" y="104" text-anchor="end" font-family="Barlow, Arial, sans-serif" font-size="20" fill="#4A4858">{e(sub)}</text>
<rect x="0" y="{H - 5}" width="{W}" height="5" fill="#FF216B"/>
</svg>'''


def main(name, out_dir, today, sample=None):
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for key, title, sub in BANNERS:
        svg = out / f'banner-{key}.svg'
        svg.write_text(banner(name, title, 'SAMPLE DATA, not for sharing' if sample == 'sample' else sub, today), encoding='utf-8')
        subprocess.run(['rsvg-convert', '-z', '2', '-o', str(svg.with_suffix('.png')), str(svg)], check=True)
    print('banners in', out)


if __name__ == '__main__':
    main(*sys.argv[1:])
