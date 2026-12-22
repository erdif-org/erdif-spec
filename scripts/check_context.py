#!/usr/bin/env python3
"""
Check that schema/context.jsonld and the term registry schema/terms/ agree.

The context and the term registry are two hand-maintained files describing
the same vocabulary, so they can drift apart. This script fails the build
when they do. It verifies that:

1. every namespace of the registry is declared in the context,
2. every term of the registry is declared in the context **explicitly** —
   relying on `@vocab` alone would silently break if the default vocabulary
   ever changed, and it gives the term no datatype,
3. every term expands to exactly the IRI the registry assigns to it, at the
   place where it occurs in a document: a term of a nested class is expanded
   inside every property that leads to that class, so a property-scoped
   definition (as `identifier` inside `localIdentifiers`) is honoured. A term
   may mean different IRIs in different classes only when it is scoped so,
4. terms with a numeric, boolean or date range are coerced with `@type`,
   so that expansion produces typed literals,
5. every term of the context is either in the registry, or a known nested
   schema.org helper property (the contents of QuantitativeValue,
   GeoCoordinates and PostalAddress).

Usage:
    python scripts/check_context.py
"""

import json
import sys
from pathlib import Path

from pyld import jsonld

from docs_common import load_terms

ROOT = Path(__file__).resolve().parent.parent
CONTEXT = ROOT / "schema" / "context.jsonld"

# Properties of schema.org types reused as ranges. They are not ERDIF terms,
# but documents cannot be written without them, so the context declares them.
NESTED_HELPERS = {
    "value", "unitCode",                                   # QuantitativeValue
    "latitude", "longitude",                               # GeoCoordinates
    "streetAddress", "addressLocality", "addressRegion",
    "postalCode", "addressCountry",                        # PostalAddress
}

# Ranges that must carry a datatype coercion in the context.
TYPED_RANGES = {
    "xsd:integer": "http://www.w3.org/2001/XMLSchema#integer",
    "xsd:decimal": "http://www.w3.org/2001/XMLSchema#decimal",
    "xsd:double": "http://www.w3.org/2001/XMLSchema#double",
    "xsd:boolean": "http://www.w3.org/2001/XMLSchema#boolean",
    "xsd:dateTime": "http://www.w3.org/2001/XMLSchema#dateTime",
}


def expand_curie(curie: str, namespaces: dict) -> str:
    if ":" not in curie:
        return curie
    prefix, local = curie.split(":", 1)
    base = namespaces.get(prefix)
    return base + local if base else curie


def expanded_iri(ctx: dict, term: str, parent: str | None = None) -> str | None:
    """Expand a single term through the context, as a processor would.

    With `parent`, the term is expanded inside a node that is the value of
    that property, which is where property-scoped definitions apply.
    """
    node: dict = {"@id": "urn:y", term: "probe"}
    doc = {"@context": ctx, "@id": "urn:x", **({parent: node} if parent else {term: "probe"})}
    out = jsonld.expand(doc)
    if not out:
        return None
    top = out[0]
    if parent:
        values = [v for k, v in top.items() if not k.startswith("@")]
        if len(values) != 1 or not values[0]:
            return None
        top = values[0][0]
    keys = [k for k in top if not k.startswith("@")]
    return keys[0] if len(keys) == 1 else None


def scoped_definition(declared: dict, term: str, parent: str | None):
    """The definition of `term` in effect inside `parent` (scoped first)."""
    if parent:
        scoped = declared.get(parent)
        if isinstance(scoped, dict) and term in scoped.get("@context", {}):
            return scoped["@context"][term]
    return declared.get(term)


def main() -> int:
    terms = load_terms(ROOT)
    ctx = json.loads(CONTEXT.read_text(encoding="utf-8"))["@context"]
    namespaces = terms["namespaces"]

    errors: list[str] = []
    declared = {k: v for k, v in ctx.items() if not k.startswith("@")}
    registry_terms: dict[str, dict] = {}

    for prefix, iri in namespaces.items():
        if ctx.get(prefix) != iri and prefix != "rdf":
            if ctx.get(prefix) is None:
                errors.append(f"namespace `{prefix}` is missing from the context")
            else:
                errors.append(
                    f"namespace `{prefix}` is `{ctx[prefix]}` in the context "
                    f"but `{iri}` in the registry"
                )

    # The properties through which each class is reached: its terms are
    # expanded inside each of them. A class nobody points to is the root.
    parents: dict[str, list[str]] = {}
    for cls in terms["classes"]:
        for prop in cls["properties"]:
            rng = prop.get("range", "")
            if rng.startswith("erdif:"):
                parents.setdefault(rng.split(":", 1)[1], []).append(prop["term"])

    for cls in terms["classes"]:
        places = sorted(set(parents.get(cls["name"], []))) or [None]
        for prop in cls["properties"]:
            term = prop["term"]
            want = expand_curie(prop["iri"], namespaces)
            registry_terms[term] = prop

            if term not in declared:
                errors.append(
                    f"term `{term}` ({cls['name']}) is not declared in the context; "
                    "it would resolve only through @vocab"
                )
                continue

            for parent in places:
                where = f"{cls['name']}, inside `{parent}`" if parent else cls["name"]
                got = expanded_iri(ctx, term, parent)
                if got != want:
                    errors.append(
                        f"term `{term}` ({where}) expands to `{got}`, "
                        f"but the registry says `{want}`"
                    )

                rng = prop.get("range", "")
                if rng in TYPED_RANGES:
                    definition = scoped_definition(declared, term, parent)
                    coerced = isinstance(definition, dict) and definition.get("@type")
                    if coerced != TYPED_RANGES[rng] and coerced != rng:
                        errors.append(
                            f"term `{term}` ({where}) has range `{rng}` but the "
                            f"context coerces it to `{coerced}`"
                        )

    for term in sorted(declared):
        if term in registry_terms or term in NESTED_HELPERS:
            continue
        if isinstance(declared[term], str) and term in namespaces:
            continue  # namespace prefix
        errors.append(
            f"term `{term}` is declared in the context but is not in the registry"
        )

    if errors:
        print("context and registry disagree:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(
        f"context OK: {len(registry_terms)} registry terms, "
        f"{len(NESTED_HELPERS)} nested helpers"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
