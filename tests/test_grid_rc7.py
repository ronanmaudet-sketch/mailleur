"""Portable explicit grids: validation and GUI preservation, no Python meshing."""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from atelier.projects import normalize_project


def project():
    return {"name": "Grille explicite", "mode": "volume", "geometry": {"kind": "box", "width": 4, "height": 3, "depth": 2},
            "mesh": {"size": 1., "min_size": .1, "element_shape": "hexahedron", "structured": {
                "knots": [[0, .1, .4, 1], [0, .25, 1], [0, 1]], "divisions": [3, 2, 1], "grading": [1, 1, 1]}}}


class ExplicitGridControls(unittest.TestCase):
    def test_knots_preserved_without_mutating_input(self):
        p = project(); before = deepcopy(p)
        self.assertEqual(normalize_project(p)["mesh"]["structured"], p["mesh"]["structured"])
        self.assertEqual(p, before)
        del p["mesh"]["structured"]["divisions"]
        self.assertEqual(normalize_project(p)["mesh"]["structured"], p["mesh"]["structured"])

    def test_invalid_or_ambiguous_knots_rejected(self):
        values = [None, [], [[0, 1], [0, 1]], [[0, 1], [0, 1], [0, 0]],
                  [[0, .5, .4, 1], [0, 1], [0, 1]], [[0, True, 1], [0, 1], [0, 1]],
                  [[0, float("nan"), 1], [0, 1], [0, 1]], [[.1, 1], [0, 1], [0, 1]]]
        for value in values:
            p = project(); p["mesh"]["structured"]["knots"] = value
            with self.subTest(value=value), self.assertRaises(ValueError): normalize_project(p)
        for key, value in (("divisions", [1, 1, 1]), ("grading", [1, 2, 1])):
            p = project(); p["mesh"]["structured"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): normalize_project(p)

    def test_desktop_retains_knots_and_exposes_explicit_reset(self):
        if importlib.util.find_spec("PySide6") is None: self.skipTest("PySide6 absent")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from atelier.desktop import AtelierWindow
        application = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            window = AtelierWindow(workspace=Path(d))
            try:
                p = normalize_project(project())
                p["geometry"]["transform"] = {"translation":[1,2,3], "scale":1.2,
                                                "rotation_degrees":37, "rotation_axis":[1,2,3]}
                window.load_project(p)
                self.assertEqual(window.project_from_form()["geometry"]["transform"],p["geometry"]["transform"])
                self.assertEqual(window.project_from_form()["mesh"]["structured"], p["mesh"]["structured"])
                self.assertFalse(window.use_divisions.isEnabled())
                self.assertTrue(all(not field.isEnabled() for field in window.structured_grading))
                window.reset_knots_button.click()
                actual = window.project_from_form()["mesh"]["structured"]
                self.assertNotIn("knots", actual)
                self.assertEqual(actual["divisions"], [3, 2, 1])
                self.assertTrue(window.use_divisions.isEnabled())
                self.assertIn("knots", p["mesh"]["structured"])
            finally: window.close()
