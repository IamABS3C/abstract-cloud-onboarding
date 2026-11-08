#!/usr/bin/env python3
"""Wire the brand kit into each Sentinel generator so branded output is what the generators write and compare.

    python3 merge/apply_hooks.py <repo-root>        idempotent; fails loudly if an anchor line has moved

Run once at merge. After this, rebuilding keeps the brand and the generators' own currency checks pass.
Standard library only. Run from any directory.
"""
import pathlib
import sys

SOL = "tools/sentinel-solution/build_content.py"
FORM = "templates/azure/azure-sentinel-solution-form/build_forms.py"
DISC = "templates/azure/azure-sentinel-discovery/build.py"
CCF = "templates/azure/azure-sentinel-ccf/build.py"

KIT = 'templates/azure/_modules/sentinel/brand'
HOOKS = {
    SOL: [
        ('    text = build()\n', '    text = _brand_text(build())\n'),
        ('def main():\n', f'''def _brand_text(text):
    sys.path.insert(0, str(REPO / "{KIT}"))
    import apply_brand
    return apply_brand.brand_text(text)


def main():
'''),
    ],
    FORM: [
        ('        (HERE / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\\n")',
         '        (HERE / name).write_text(json.dumps(_brand(doc), indent=2, ensure_ascii=False) + "\\n")'),
        ('VENDORS = SOLUTION / "native-vendors.json"\n', '''VENDORS = SOLUTION / "native-vendors.json"


def _brand(doc):
    import sys
    sys.path.insert(0, str(ASIM_ROUTES.parent / "brand"))
    import apply_brand
    return apply_brand.brand_document(doc)
'''),
    ],
    DISC: [
        ("    out['workbook.json'] = (json.dumps(wb, indent=1) + '\\n').encode()",
         "    out['workbook.json'] = (json.dumps(_brand(wb), indent=1) + '\\n').encode()"),
        ('def build_payload', '''def _brand(doc):
    import sys
    sys.path.insert(0, str(HERE.parent / "_modules/sentinel/brand"))
    import apply_brand
    return apply_brand.brand_document(doc)


def build_payload'''),
    ],
    CCF: [
        ('json.dumps(push_pkg, indent=2)', 'json.dumps(_brand(push_pkg), indent=2)'),
        ('json.dumps({"kind": "Customizable", "properties": {"connectorUiConfig": ui}}, indent=2)',
         'json.dumps(_brand({"kind": "Customizable", "properties": {"connectorUiConfig": ui}}), indent=2)'),
        ('json.dumps(pull, indent=2)', 'json.dumps(_brand(pull), indent=2)'),
        ('if __name__ == "__main__":\n', '''def _brand(doc):
    import sys
    sys.path.insert(0, str(AZ / "_modules/sentinel/brand"))
    import apply_brand
    return apply_brand.brand_document(doc)


if __name__ == "__main__":
'''),
    ],
}


def main():
    root = pathlib.Path(sys.argv[1]).resolve()
    rc = 0
    for rel, edits in HOOKS.items():
        f = root / rel
        if not f.exists():
            print(f"SKIP  {rel}: not present here")
            continue
        text = f.read_text()
        if "_brand" in text:
            print(f"ok    {rel}: already wired")
            continue
        for old, new in edits:
            if text.count(old) != 1:
                print(f"FAIL  {rel}: expected one match for {old.strip()[:60]!r}, found {text.count(old)}")
                rc = 1
                break
            text = text.replace(old, new)
        else:
            f.write_text(text)
            print(f"wired {rel}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
