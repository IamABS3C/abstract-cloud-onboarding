"""Builds the customer-facing Sentinel Discovery Kit: the guide (HTML and PDF), the kit zip, and the Artifact page.

    python3 -I customer/build_customer_kit.py        (from tools/sentinel-discovery)

Writes dist/customer/:
    Abstract-Sentinel-Discovery-Kit-<version>.zip   the five kit files plus the guide as HTML and PDF
    Sentinel-Discovery-Kit-Guide.html / .pdf         the guide on its own (no download buttons)
    page/index.html, page/Sentinel-Discovery-Kit-Guide.pdf   the page to publish; it carries the zip and saves it through
                                                     the Artifact downloads capability
Needs Google Chrome for the PDF."""
import base64
import hashlib
import html
import pathlib
import re
import subprocess
import zipfile

C = pathlib.Path(__file__).resolve().parent
KIT = C.parent
OUT = KIT / 'dist' / 'customer'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
FILES = ['Get-SentinelInventory.ps1', 'queries.kql', 'Sentinel-Inventory-Workbook.json', 'README.md', 'SOURCES.md']
GUIDE = 'Sentinel-Discovery-Kit-Guide'

full = re.search(r"\$KitVersion = '([^']+)'", (KIT / 'Get-SentinelInventory.ps1').read_text()).group(1)
version, day = re.match(r'([\d.]+) \((\d{4}-\d{2}-\d{2})\)', full).groups()
y, m, d = day.split('-')
released = f"{int(d)} {['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][int(m) - 1]} {y}"
ZIP = f'Abstract-Sentinel-Discovery-Kit-{version}.zip'

logo = (C / 'abstract-logo-black.svg').read_text()
logo = re.sub(r'<\?xml[^>]*>\s*', '', logo).replace('<svg ', '<svg role="img" aria-label="Abstract Security" ', 1)
console = html.escape((C / 'example-console.txt').read_text().replace('{{VERSION_FULL}}', full).rstrip())
template = (C / 'guide.html').read_text()


def render(getkit, script, sha):
    page = template
    for k, v in {'LOGO': logo, 'VERSION': version, 'DATE': released, 'CONSOLE': console, 'GETKIT': getkit, 'SCRIPT': script}.items():
        page = page.replace('{{' + k + '}}', v)
    if sha:
        page = page.replace('{{SHA}}', sha)
    else:
        page = re.sub(r'\s*<span>Kit zip SHA-256 <code>\{\{SHA\}\}</code></span>', '', page)
    assert '{{' not in page, re.findall(r'\{\{\w+\}\}', page)
    return page


OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'page').mkdir(exist_ok=True)

# 1. The guide on its own, shipped inside the zip: the files sit beside it, so no download buttons.
listing = ''.join(f'<li><code>{f}</code></li>' for f in FILES)
standalone = render(f'<div class="get"><p class="fine">This guide comes with the kit. The files are in the same folder:</p><ul>{listing}</ul></div>', '', '')
(OUT / f'{GUIDE}.html').write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"></head><body>' + standalone + '</body></html>', encoding='utf-8')

# 2. PDF of the same guide.
pdf = OUT / f'{GUIDE}.pdf'
pdf.unlink(missing_ok=True)
subprocess.run([CHROME, '--headless', '--disable-gpu', '--no-pdf-header-footer', '--virtual-time-budget=8000', f'--print-to-pdf={pdf}', (OUT / f'{GUIDE}.html').as_uri()],
               check=True, capture_output=True)
assert pdf.exists() and pdf.stat().st_size > 20000, 'PDF was not written'

# 3. The kit zip: five kit files and the guide.
zpath = OUT / ZIP
with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(KIT / f, f)
    z.write(OUT / f'{GUIDE}.html', f'{GUIDE}.html')
    z.write(pdf, f'{GUIDE}.pdf')
zb = zpath.read_bytes()
sha = hashlib.sha256(zb).hexdigest()

# 4. The page to publish: carries the zip, saves through the downloads capability.
getkit = f'''<div class="get">
    <div class="row">
      <button class="btn" type="button" id="dl-zip">Download the kit (.zip)</button>
      <button class="btn secondary" type="button" id="dl-pdf">Download this guide (PDF)</button>
    </div>
    <p class="fine" id="dlmsg" role="status"></p>
    <p class="fine">The zip holds the script, the queries, the workbook, a README, the sources list and this guide. {len(zb) // 1024} KB, SHA-256 <code>{sha}</code>.</p>
    <script type="application/octet-stream" id="kit-zip">{base64.b64encode(zb).decode()}</script>
  </div>'''
script = f'''(async () => {{
  const msg = document.getElementById('dlmsg');
  const buttons = [document.getElementById('dl-zip'), document.getElementById('dl-pdf')];
  const dl = window.claude ? await window.claude.use('downloads') : null;
  if (!dl) {{ buttons.forEach(b => b.disabled = true); msg.textContent = 'Downloads are not available in this view. Ask your Abstract team for the kit.'; return; }}
  const save = async (filename, data) => {{
    try {{ await dl.save({{ filename, data }}); msg.textContent = filename + ' saved.'; }}
    catch (err) {{ msg.textContent = err && err.code === 'declined' ? 'Download cancelled.' : 'Could not download ' + filename + ': ' + ((err && err.message) || 'unknown error') + '.'; }}
  }};
  buttons[0].addEventListener('click', () => {{
    const bin = atob(document.getElementById('kit-zip').textContent.trim());
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    save('{ZIP}', bytes);
  }});
  buttons[1].addEventListener('click', async () => {{
    try {{ const res = await fetch('{GUIDE}.pdf'); if (!res.ok) throw new Error('HTTP ' + res.status); save('{GUIDE}.pdf', await res.blob()); }}
    catch (err) {{ msg.textContent = 'Could not fetch the PDF: ' + err.message + '.'; }}
  }});
}})();'''
(OUT / 'page' / 'index.html').write_text(render(getkit, script, sha), encoding='utf-8')
(OUT / 'page' / f'{GUIDE}.pdf').write_bytes(pdf.read_bytes())
print(f'kit {version} ({released}); zip {zpath} {len(zb)} bytes sha256 {sha}; pdf {pdf.stat().st_size} bytes')
