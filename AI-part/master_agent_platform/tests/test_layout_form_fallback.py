"""未登记产品型式按默认 AES 适配几何，且不改写产品 identities。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "vendor" / "tube_agent"))

import agent_worker
from bundle.engine import LayoutResult, build_input, canonical_layout_form
from platform_core.orchestrator import Orchestrator


class LayoutFormFallbackTests(unittest.TestCase):
    def test_orchestrator_reads_geometry_registry_and_default(self):
        self.assertEqual(Orchestrator.layout_forms()["AES"], "0")
        self.assertEqual(Orchestrator.default_layout_form(), "AES")

    def test_canonical_form_keeps_registered_type_and_defaults_unregistered(self):
        self.assertEqual(canonical_layout_form("bku"), "BKU")
        self.assertEqual(canonical_layout_form("BFU"), "AES")
        self.assertEqual(canonical_layout_form(""), "AES")

    def test_build_input_uses_aes_geometry_code_and_records_note(self):
        parameters = {"公称直径 DN": {"value": "500"}}
        notes = []
        payload = build_input(parameters, "BFU", notes=notes)
        self.assertEqual(payload["LB_HEType"], "0")  # AES / 浮头式
        self.assertTrue(any("BFU" in note and "AES" in note for note in notes))

        notes.clear()
        registered = build_input(parameters, "BKU", notes=notes)
        self.assertEqual(registered["LB_HEType"], "2")
        self.assertFalse(any("按默认型式" in note for note in notes))

    def test_worker_does_not_reject_unregistered_form(self):
        result = LayoutResult(input_json={"LB_DN": "500"}, raw={}, master_centers=[(0.0, 0.0)])
        with patch("bundle.engine.compute", return_value=result), \
                patch("bundle.engine.check_geometry", return_value=[]):
            data = agent_worker.run(dict(agent="tube_bundle", form="BFU",
                                         parameters={"公称直径 DN": {"value": "500"}},
                                         rules_only=False))
        self.assertEqual(data["source_form"], "BFU")
        self.assertEqual(data["layout_form"], "AES")
        self.assertTrue(data["form_fallback"])


if __name__ == "__main__":
    unittest.main()
