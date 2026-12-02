"""Regression coverage for the local-module data contracts at platform boundaries."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import fitz

from platform_core.evidence_merge import merge_payload
from platform_core.evidence_data import EvidenceData
from platform_core.fabric import Fabric, digest
from platform_core.nozzle_data import canonical_nozzles, nozzle_database_rows, prepare_nozzle_export
from platform_core.project_split_export import export_project_split
from platform_core.review_loop import ReviewLoop, condition_rules, validate_conditions
from platform_core.source_evidence import field_evidence


class LocalModuleIntegrationTests(unittest.TestCase):
    def test_open_only_seeds_the_current_product_for_db_editors(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / 'mysql').mkdir()
            (workspace / 'mysql' / 'connection.local.json').write_text('{}', encoding='utf-8')
            fabric = Fabric(workspace)
            run = fabric.create_run({})
            products = []
            for identity in ('A', 'B', 'C'):
                directory = workspace / 'runs' / run / identity
                directory.mkdir()
                draft = directory / 'draft-product.json'
                draft.write_text(json.dumps(dict(product=dict(platform_product_id=identity))), encoding='utf-8')
                products.append(dict(id=identity, draft_path=str(directory / 'draft.zip')))
            fabric.finish(run, 'reviewed', dict(products=products))
            data = EvidenceData(workspace)
            with patch('platform_core.ui_assets.ensure_ui_assets', return_value=workspace), patch.object(data, 'ensure_product') as seed:
                project = json.loads(data.prepare(run, 'B', 'project', True).read_bytes())
                self.assertEqual(set(project['products']), {'A', 'B', 'C'})
                condition = json.loads(data.prepare(run, 'B', 'conditions', True).read_bytes())
                self.assertEqual(set(condition['products']), {'B'})
                seed.assert_not_called()
                data.prepare(run, 'B', 'elements', True)
                seed.assert_called_once_with(run, dict(product=dict(platform_product_id='B')))

    def test_project_handoff_shares_ab_pages_and_keeps_individual_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "001-original.pdf"
            with fitz.open() as doc:
                for _ in range(3):
                    doc.new_page()
                doc.save(source)
            destination = root / "handoff.zip"
            products = [dict(设备位号=f"E-101{side}", 设计阶段="方案设计", _file=source.name,
                             _page_start=2, _page_end=3) for side in "AB"]
            receipt = export_project_split(destination, {}, products, [dict(path=str(source), sha256=digest(source))])
            self.assertEqual(receipt, {"products": 2, "skipped": []})
            with ZipFile(destination) as archive:
                for name in (name for name in archive.namelist() if name.endswith(".pdf")):
                    with fitz.open(stream=archive.read(name), filetype="pdf") as pdf:
                        self.assertEqual(len(pdf), 2)
                    meta = json.loads(archive.read(name[:-4] + ".json"))
                    self.assertIn(meta["设备位号"], name)
                    self.assertEqual(meta["设计阶段"], "方案设计")

    def test_option_rules_use_product_type_and_flag_required_general_values(self):
        rules = condition_rules()
        values, multi = rules.option_spec(rules.POST_WELD_HEAT, "管壳式热交换器")
        self.assertTrue(multi)
        value = rules.MULTI_SEP.join(values[:2])
        rows = dict(gen_rows=[dict(param=rules.POST_WELD_HEAT, value=value, required=True)])
        self.assertEqual(validate_conditions(rows, {"产品类型": "管壳式热交换器"})["gen_rows"][0]["errors"], [])
        data = dict(product={"产品类型": "卧式容器"}, conditions=rows)
        self.assertEqual(ReviewLoop().run(data)["manual_review"][0]["label"], rules.POST_WELD_HEAT)

    def test_nozzle_round_trip_keeps_units_axial_values_and_per_field_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "source.pdf"
            with fitz.open() as doc:
                for _ in range(3):
                    doc.new_page()
                doc.save(pdf)
            source = dict(path=str(pdf), sha256=digest(pdf), original_pages=[10, 12])
            result = dict(source=dict(page=1), azimuth=dict(ok=True, source_page=2), axial=dict(ok=True, source_page=3),
                          nozzles=[{"管口代号": "N1", "公称尺寸": {"值": "6", "单位": "NPS"},
                                   "压力等级": {"值": "150", "单位": "Class"}, "周向方位": 0,
                                   "管口所属元件": "管箱圆筒", "轴向定位基准": "左基准线", "轴向定位距离": "程序推荐"}])
            data = dict(product_source=source, nozzles=dict(data=prepare_nozzle_export(result, pdf, source["sha256"])))
            row = canonical_nozzles(data)[0]
            self.assertEqual((row["尺寸单位"], row["压力等级类型"], row["周向方位(°)"]), ("NPS", "Class", 0))
            axial = field_evidence(data, dict(row, _selected_field="轴向定位距离"))
            self.assertEqual((axial["page"], axial["original_page"]), (3, 12))
            row["外伸高度"] = "190"
            updated = merge_payload(data, "nozzles", dict(confirmed=True, native_rows=[row]), {"id": "edit"})
            db_row = next(nozzle_database_rows(updated))
            self.assertEqual((db_row["轴向定位距离"], db_row["外伸高度"]), ("程序推荐", "190"))
            row = canonical_nozzles(updated)[0]
            self.assertEqual(field_evidence(updated, dict(row, _selected_field="轴向定位距离"))["kind"], "document")
            self.assertEqual(field_evidence(updated, dict(row, _selected_field="外伸高度"))["kind"], "missing")

    def test_legacy_nozzle_keeps_parser_reference_for_unedited_fields(self):
        section = dict(schema="dlp.nozzle-list/2", source=dict(path="snapshot.pdf", page=2),
                       nozzles=[dict(code="1", dn="200"), dict(code="2", dn="150", review_origin="human")])
        extracted, edited = canonical_nozzles(dict(nozzles=dict(data=section)))
        reference = extracted["_field_evidence"]["公称尺寸"]
        self.assertEqual((reference["page"], reference["locator"]["column"]), (2, "公称直径"))
        self.assertFalse(edited["_field_evidence"])
