"""Translate parser, editor and independent database nozzle fields."""

from copy import deepcopy


FIELDS = {
    "code": "管口代号", "name_cn": "管口功能", "purpose": "管口用途",
    "dn": "公称尺寸", "flange_standard": "法兰标准", "pressure": "压力等级",
    "flange_type": "法兰型式", "flange_face": "密封面型式", "weld_end": "焊端规格",
    "component": "管口所属元件", "axial_reference": "轴向定位基准",
    "axial_distance": "轴向定位距离", "axial_angle": "轴向夹角",
    "azimuth_deg": "周向方位(°)", "eccentricity": "偏心距",
    "outside_height": "外伸高度", "inside_height": "内伸高度",
    "dn_unit": "尺寸单位", "pressure_unit": "压力等级类型", "weld_end_unit": "焊端规格单位",
}
AXIAL_FIELDS = ("component", "axial_reference", "axial_distance")
TABLE_FIELDS = ("code", "name_cn", "dn", "dn_unit", "flange_standard", "pressure",
                "pressure_unit", "flange_face", "outside_height")
FIELD_LABELS = {key: FIELDS[key] for key in (*TABLE_FIELDS, "azimuth_deg", *AXIAL_FIELDS)}
PDF_COLUMNS = dict(code="序号", name_cn="名称", dn="公称直径", pressure="公称压力", flange_standard="法兰标准",
                   flange_face="法兰密封面型式", outside_height="开口外伸高度")


def normalize_nozzles(export):
    """Support stored snapshots and the local parser's Chinese JSON contract."""
    rows = []
    for original in export.get("nozzles", []):
        row = dict(original)
        for key, label in FIELDS.items():
            if key in row:
                continue
            if key == "azimuth_deg":
                row[key] = row.get("周向方位", row.get(label))
            elif key == "name_cn":
                row[key] = row.get(label) or row.get("name", "")
            else:
                row[key] = row.get(label, "")
        for key in ("dn", "pressure"):
            if isinstance(row[key], dict):
                row[key], row[key + "_unit"] = row[key].get("值", ""), row[key].get("单位", "")
        rows.append(row)
    return rows


def prepare_nozzle_export(export, path, sha256):
    rows = normalize_nozzles(export)
    for row in rows:
        row["field_evidence"] = _parser_references(export, row, path, sha256)
    return dict(export, schema="donglanpec.nozzle-data/1", parser_schema=export.get("schema"),
                nozzles=rows, field_labels=FIELD_LABELS.copy())


def _parser_references(export, row, path, sha256=None):
    source = export.get("source") or {}
    azimuth = export.get("azimuth") or {}
    axial = export.get("axial") or {}
    field_sources = {}
    for keys, page, basis in (
        (TABLE_FIELDS, source.get("page"), "管口表"),
        (("azimuth_deg",), azimuth.get("source_page") if azimuth.get("ok") else None, "左视图方位识别"),
        (AXIAL_FIELDS, axial.get("source_page") if axial.get("ok") else None, "主视图轴向定位规则"),
    ):
        for key in keys:
            if page and row[key] not in (None, ""):
                field_sources[key] = dict(source_path=str(path), source_sha256=sha256, page=page,
                                          excerpt=basis, value=row[key])
    return field_sources


def canonical_nozzles(data):
    export = ((data.get("nozzles") or {}).get("data") or {})
    native = {str(row.get("管口代号", "")): row for row in export.get("native_rows", [])}
    rows = []
    for original, row in zip(export.get("nozzles", []), normalize_nozzles(export)):
        record = deepcopy(native.get(str(row["code"]), {}))
        for key, label in FIELDS.items():
            if key in original or label not in record:
                record[label] = row[key] if row[key] is not None else ""
        refs = row.get("field_evidence")
        original_path = (export.get("source") or {}).get("path")
        if refs is None and original_path and not native and not row.get("review_origin"):
            refs = _parser_references(export, row, original_path)
        record["_field_evidence"] = {FIELDS[key]: _located_reference(export, row["code"], key, detail)
                                     for key, detail in (refs or {}).items()
                                     if key in FIELDS}
        rows.append(record)
    return rows or deepcopy(export.get("native_rows") or [])


def _located_reference(export, code, key, detail):
    if detail.get("locator"):
        return detail
    code = str(code)
    if key in PDF_COLUMNS:
        return dict(detail, locator=dict(kind="nozzle-table", code=code, column=PDF_COLUMNS[key]))
    if key in ("dn_unit", "pressure_unit"):
        return dict(detail, locator=dict(kind="nozzle-unit", code=code, column=PDF_COLUMNS[key[:-5]]))
    if key == "azimuth_deg":
        diagram = export.get("azimuth") or {}
        items = [item for item in diagram.get("nozzles", [])
                 if item.get("label") == code and item.get("azimuth_deg") == detail.get("value")]
        if len(items) == 1:
            return dict(detail, locator=dict(kind="nozzle-azimuth", point=[items[0][k] for k in ("x", "y", "r")]))
    if key in AXIAL_FIELDS:
        diagram = export.get("axial") or {}
        items = [item for item in diagram.get("nozzles", []) if item.get("代号") == code
                 and item.get(FIELDS[key]) == detail.get("value")]
        if len(items) == 1:
            return dict(detail, locator=dict(kind="nozzle-axial", point=[items[0]["x_px"]]))
    return detail


def nozzle_database_rows(data):
    skipped = {"尺寸单位", "压力等级类型", "焊端规格单位"}
    db_labels = {"周向方位(°)": "周向方位（°）", "轴向夹角": "轴向夹角（°）"}
    for row in canonical_nozzles(data):
        yield {db_labels.get(label, label): row.get(label) for label in FIELDS.values() if label not in skipped}
