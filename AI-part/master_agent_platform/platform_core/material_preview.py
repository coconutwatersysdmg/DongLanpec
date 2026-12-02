"""Reuse material extraction from the exact source version when opening the editor."""

from dataclasses import fields
from pathlib import Path

from .source_evidence import file_digest


def open_material_preview(context):
    from elements_agent import graph
    from elements_agent.models import Evidence, MaterialIntent

    data = context.data
    source = data["product_source"]
    section = data.get("elements") or {}
    candidates = section.get("intents") or []
    path = Path(source["path"]).resolve()
    if (candidates and not data.get("project_proposals") and not section.get("confirmed_native_state")
            and source.get("sha256") and all(
                not row.get("review_origin") and (row.get("evidence") or {}).get("file_path")
                and Path(row["evidence"]["file_path"]).resolve() == path for row in candidates
            )):
        try:
            version_matches = file_digest(path) == source["sha256"]
        except OSError:
            version_matches = False
        if version_matches:
            intent_keys = {f.name for f in fields(MaterialIntent)} - {"evidence"}
            evidence_keys = {f.name for f in fields(Evidence)}
            intents = []
            for row in candidates:
                document = row["evidence"]
                evidence = Evidence(**{key: document[key] for key in evidence_keys & document.keys()})
                intents.append(MaterialIntent(**{key: row[key] for key in intent_keys & row.keys()}, evidence=evidence))
            return _preview_with_catalog_cache(graph, context.product_id, str(path), intents, section.get("engine") or "file")
    return graph.run_pipeline(context.product_id, "", extra_paths=[str(path)])


def _preview_with_catalog_cache(graph, product_id, path, intents, engine):
    from modules.cailiaodingyi.funcs import funcs_pdf_change as catalog

    lookup = catalog.get_filtered_material_options
    queries = {}

    def reuse(selected=None, element_name=None, scope_element_name=None):
        key = (tuple(sorted((selected or {}).items())), element_name, scope_element_name)
        if key not in queries:
            queries[key] = lookup(selected, element_name, scope_element_name)
        return {field: values.copy() for field, values in queries[key].items()}

    # The editor runs this preview synchronously in its own process. Refresh the
    # catalog for subsequent edit and save operations.
    catalog.get_filtered_material_options = reuse
    try:
        return graph.preview_file_intents(product_id, path, intents, engine)
    finally:
        catalog.get_filtered_material_options = lookup
