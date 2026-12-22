#!/usr/bin/env python3
"""
Assemble the version-independent files published in the root of the site.

mike keeps every documentation build under /dev/ or /<version>/, but the
identifiers of the format live outside those folders and must resolve:

    ns/v1/                      the namespace (erdif:Advert = ns/v1#Advert)
    ns/v1/context.jsonld        the JSON-LD context
    ns/v1/erdif.ttl             the RDFS/OWL vocabulary
    schema/v1/*.schema.json     the JSON Schemas (their $id)
    codelist/v1/<Name>          a codelist (its value = codelist/v1/<Name>#<Code>)
    codelist/v1/<Name>.json     the codelist as data

GitHub Pages serves `<Name>.html` at `<Name>` and `index.html` at the folder,
so every IRI opens a small page whose anchors are the terms or the codes.

Usage:
    python scripts/build_dist.py dist
"""

import html
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from docs_common import load_terms  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://erdif-org.github.io/erdif-spec/"
DOCS = SITE + "latest/"

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title}</title>
<style>
  body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 52rem; margin: 2rem auto; padding: 0 1rem; }}
  h1 {{ font-size: 1.5rem; }}
  code {{ font-family: ui-monospace, monospace; }}
  dt {{ margin-top: 1rem; font-weight: 600; }}
  dt:target {{ outline: 2px solid; outline-offset: 4px; }}
  dd {{ margin: 0.15rem 0 0 0; }}
  .muted {{ opacity: 0.75; }}
</style>
</head>
<body>
<h1>{title}</h1>
<p>{intro}</p>
<p>{links}</p>
<dl>
{items}
</dl>
</body>
</html>
"""


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def text_of(field, lang: str = "en") -> str:
    if isinstance(field, dict):
        return field.get(lang) or next(iter(field.values()), "")
    return field or ""


def link(href: str, label: str) -> str:
    return f'<a href="{esc(href)}">{esc(label)}</a>'


def item(anchor: str, heading: str, body: str) -> str:
    return f'<dt id="{esc(anchor)}"><code>{esc(anchor)}</code> — {esc(heading)}</dt>\n<dd>{esc(body)}</dd>'


def codelist_page(data: dict, json_name: str) -> str:
    name = data["name"]
    items = [
        item(v["code"],
             " / ".join(v.get("labels", {}).get(lang, "") for lang in ("en", "cs") if v.get("labels", {}).get(lang)),
             text_of(v.get("description")))
        for v in data["values"]
    ]
    kind = "closed" if data.get("closed") else "open"
    return PAGE.format(
        title=esc(f"ERDIF codelist {name}"),
        intro=esc(text_of(data.get("description"))) + f' <span class="muted">({kind} codelist)</span>',
        links=" · ".join([
            link(json_name, "JSON"),
            link(SITE + "ns/v1/erdif.ttl", "RDF (Turtle)"),
            link(DOCS + "codelists/", "documentation"),
        ]),
        items="\n".join(items),
    )


def namespace_page(registry: dict) -> str:
    items = []
    seen = set()
    for cls in registry["classes"]:
        items.append(item(cls["name"], "class", text_of(cls.get("description"))))
    for cls in registry["classes"]:
        for prop in cls["properties"]:
            if prop["iri"].startswith("erdif:") and prop["iri"] not in seen:
                seen.add(prop["iri"])
                items.append(item(prop["iri"].split(":", 1)[1], "property", text_of(prop.get("description"))))
    return PAGE.format(
        title="ERDIF vocabulary (v1)",
        intro="Terms of the <code>erdif:</code> namespace of the European Real Estate Data Interchange Format.",
        links=" · ".join([
            link("erdif.ttl", "RDFS/OWL vocabulary (Turtle)"),
            link("context.jsonld", "JSON-LD context"),
            link(DOCS + "vocabulary/", "documentation"),
        ]),
        items="\n".join(items),
    )


def main(target: Path) -> int:
    vocabulary = ROOT / "docs" / "ns" / "v1" / "erdif.ttl"
    if not vocabulary.is_file():
        print("docs/ns/v1/erdif.ttl is missing; run scripts/build_vocabulary.py first", file=sys.stderr)
        return 1

    ns = target / "ns" / "v1"
    schemas = target / "schema" / "v1"
    codelists = target / "codelist" / "v1"
    for folder in (ns, schemas, codelists):
        folder.mkdir(parents=True, exist_ok=True)

    shutil.copy(ROOT / "schema" / "context.jsonld", ns / "context.jsonld")
    shutil.copy(vocabulary, ns / "erdif.ttl")
    (ns / "index.html").write_text(namespace_page(load_terms(ROOT)), encoding="utf-8")

    for path in sorted((ROOT / "schema").glob("*.schema.json")):
        shutil.copy(path, schemas / path.name)

    for path in sorted((ROOT / "codelists").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        name = data["name"]
        shutil.copy(path, codelists / path.name)            # kept for existing links
        shutil.copy(path, codelists / f"{name}.json")
        (codelists / f"{name}.html").write_text(codelist_page(data, f"{name}.json"), encoding="utf-8")

    count = sum(1 for p in target.rglob("*") if p.is_file())
    print(f"dist: {count} files in {target}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: build_dist.py <target-dir>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1]).resolve()))
