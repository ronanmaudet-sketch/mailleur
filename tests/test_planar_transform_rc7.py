"""An OCC bounding-box tolerance must not turn a scaled XY plane into a shell."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from atelier.native import NativeSession

ROOT = Path(__file__).resolve().parents[1]


class PlanarTransformRegression(unittest.TestCase):
    def test_scaled_rotated_translated_xy_plate_remains_planar_and_quadratic(self):
        with tempfile.TemporaryDirectory() as temporary:
            session = NativeSession(Path(temporary), persistent=True)
            self.addCleanup(session.close)
            for shape in ("quadrilateral", "triangle"):
                for combined in (False, True):
                    with self.subTest(shape=shape, combined=combined):
                        project = json.loads((ROOT / "examples/atelier_direct_quad.json").read_text())
                        project["mesh"]["element_shape"] = shape
                        if shape == "triangle":
                            project["mesh"].pop("structured")
                        transform = {"scale": 1.2}
                        if combined:
                            transform.update(rotation_degrees=37., rotation_axis=[0., 0., 1.],
                                             translation=[2.5, -3.7, 4.2])
                        project["geometry"]["transform"] = transform
                        result = session.generate(project)
                        report = result["report"]
                        self.assertTrue(report["quality"]["accepted"])
                        self.assertEqual(report["dimension"], 2)
                        self.assertEqual(report["mesh_settings"]["order"], 2)
                        self.assertIn("Quadrilateral 8" if shape == "quadrilateral" else "Triangle 6", report["cell_counts"])
                        points = result["preview"]["points"]
                        target_z = .0042 if combined else 0.
                        self.assertTrue(all(abs(point[2] - target_z) < 1e-13 for point in points))

    def test_actual_tilt_out_of_xy_plane_is_still_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            session = NativeSession(Path(temporary))
            self.addCleanup(session.close)
            for angle in (7., .00001):
                with self.subTest(angle=angle):
                    project = json.loads((ROOT / "examples/atelier_direct_quad.json").read_text())
                    project["geometry"]["transform"] = {
                        "scale": 1.2, "rotation_degrees": angle, "rotation_axis": [1., 0., 0.],
                        "translation": [2.5, -3.7, 4.2]}
                    with self.assertRaisesRegex(RuntimeError, "pièce plane XY"):
                        session.generate(project)
