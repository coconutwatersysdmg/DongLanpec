"""Find field marks on a verified PDF page using the module's own parsing rules."""

from functools import lru_cache


def project_sources(record, fields, sources):
    from pathlib import Path

    result = {}
    for key, field in fields.items():
        value = record.get(key)
        if value in (None, "") or not field.get("file"):
            continue
        matches = [item for item in sources if Path(item["path"]).name == field["file"]]
        if len(matches) == 1:
            result[key] = dict(source_path=matches[0]["path"], source_sha256=matches[0]["sha256"],
                               page=field.get("page"), value=value, snippet=field.get("snippet"),
                               locator=dict(kind="project", target=field.get("original") or value,
                                            anchor=field.get("anchor"), column=field.get("column")))
    return result


def locate_field(path, page_no, checksum, ref):
    locator = ref.get("locator") or {}
    kind = locator.get("kind")
    if kind == "project":
        from vendor.project_agent import evidence
        import fitz

        target = str(locator["target"])
        anchor, column = locator.get("anchor"), locator.get("column")
        if anchor and column:
            result = evidence.locate_table_cell(path, page_no, anchor, column, target)
            if result and result.get("rect"):
                return result["rect"], result.get("snippet", "")
            return None, ""
        with fitz.open(path) as document:
            hits = document[page_no - 1].search_for(target)
        if len(hits) == 1 and len(target.strip()) > 2:
            return tuple(hits[0]), target
        return None, ""
    if kind == "condition":
        from vendor.condition_agent.core import evidence

        hit = evidence.locate(path, "", locator["target"], page_no, locator.get("line"), locator.get("n_lines"),
                              side=locator.get("side"), param=locator.get("param"))
        if hit.get("exact_page") and hit.get("page") == page_no:
            return hit.get("rect"), hit.get("snippet", "")
    if kind == "nozzle-table":
        cells = _nozzle_cells(path, page_no, checksum)
        hit = cells.get((locator["code"], locator["column"]))
        if hit:
            from vendor.nozzle_agent.agent.export import with_unit

            rect, raw = hit
            value = str(ref["value"]).strip()
            if (locator["column"] == "序号" or raw == value or with_unit(raw)["值"] == value
                    or (locator["column"] == "名称" and raw.startswith(value + " "))):
                return rect, f"管口 {locator['code']} · {locator['column']} · {raw}"
    if kind == "nozzle-unit":
        from vendor.nozzle_agent.agent.doc_import import detect_units
        from vendor.nozzle_agent.agent.export import split_unit

        column, code = locator["column"], locator["code"]
        cells = _nozzle_cells(path, page_no, checksum)
        for header in ("header", "subheader"):
            hit = cells.get((header, column))
            if hit and ref["value"] in detect_units({column: hit[1]}, []).values():
                return hit[0], f"管口表头 · {hit[1]}"
        hit = cells.get((code, column))
        if hit and split_unit(hit[1])[0] == ref["value"]:
            return hit[0], f"管口 {code} · {hit[1]}"
        hit = cells.get((code, "法兰标准"))
        if hit and ref["value"] in detect_units({}, [{"法兰标准": hit[1]}]).values():
            return hit[0], f"管口 {code} · 根据原文法兰标准 {hit[1]} 判定为 {ref['value']}"
    if kind in ("nozzle-axial", "nozzle-azimuth"):
        return _nozzle_diagram(path, page_no, checksum, kind, tuple(locator["point"])), ref.get("excerpt", "")
    return None, ""


@lru_cache(maxsize=16)
def _nozzle_cells(path, page_no, checksum):
    import pdfplumber
    from vendor.nozzle_agent.agent import doc_reader as rules

    with pdfplumber.open(path) as document:
        page = document.pages[page_no - 1]
        for settings in rules.TABLE_SETTINGS:
            for table in page.find_tables(settings):
                rows = table.extract()
                for index, line in enumerate(rows):
                    fields = [rules._clean(value) for value in line]
                    columns = rules._map_columns(fields)
                    if not rules._looks_like_header(fields) or not rules._is_nozzle_header(columns):
                        continue
                    cells = {}
                    duplicate = set()
                    for label, header_row in (("header", index), ("subheader", index + 1)):
                        if header_row < len(rows):
                            for column, col in columns.items():
                                rect = table.rows[header_row].cells[col]
                                raw = rules._clean(rows[header_row][col])
                                if rect and raw:
                                    cells[label, column] = (rect, raw)
                    for row_index in range(index + 1, len(rows)):
                        parsed = rules._collect_rows(rows[row_index:row_index + 1], -1, columns, page_no - 1)
                        if not parsed:
                            if any(rules._clean(value) for value in rows[row_index]):
                                break
                            continue
                        for row in rules.expand_row(parsed[0]):
                            code = row["序号"]
                            for column, col in columns.items():
                                rect = table.rows[row_index].cells[col]
                                raw = rules._clean(rows[row_index][col])
                                item = (code, column)
                                if rect and raw:
                                    if item in cells:
                                        duplicate.add(item)
                                    cells[item] = (rect, raw)
                    return {k: v for k, v in cells.items() if k not in duplicate}
    return {}


@lru_cache(maxsize=16)
def _nozzle_image(path, page_no, checksum, axial):
    import pdfplumber
    from vendor.nozzle_agent.agent import azimuth

    with pdfplumber.open(path) as document:
        image = azimuth._largest_image(document.pages[page_no - 1])
        if image is None:
            return None
        bitmap = azimuth._image_from_stream(image)
        if bitmap is None:
            return None
        bubbles = []
        if axial:
            from vendor.nozzle_agent.agent import axial as rules

            gray = rules.cv2.cvtColor(rules.np.array(bitmap), rules.cv2.COLOR_RGB2GRAY)
            divider = rules._split_views((gray < 170).astype(rules.np.uint8))
            bubbles = rules._main_view_bubbles(bitmap, gray, divider)
        return (image["x0"], image["top"], image["x1"], image["bottom"]), bitmap.size, bubbles


def _nozzle_diagram(path, page_no, checksum, kind, point):
    axial = kind == "nozzle-axial"
    image = _nozzle_image(path, page_no, checksum, axial)
    if image is None:
        return None
    (left, top, right, bottom), (width, height), bubbles = image
    if axial:
        hits = [(x, y, r) for _, x, y, r, _ in bubbles if abs(x - point[0]) <= 1]
        if len(hits) != 1:
            return None
        point = hits[0]
    x, y, radius = point
    return (left + (x - radius) * (right - left) / width, top + (y - radius) * (bottom - top) / height,
            left + (x + radius) * (right - left) / width, top + (y + radius) * (bottom - top) / height)
