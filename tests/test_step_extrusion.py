"""Exercise the normal Rust-backed API on actual STEP files and reread the MSH."""

from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

import gmsh
import numpy as np

from atelier.formats import read_mesh
from atelier.native import NativeSession

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
HEX_FACES = [
    (0, 1, 2, 3),
    (4, 5, 6, 7),
    (0, 1, 5, 4),
    (1, 2, 6, 5),
    (2, 3, 7, 6),
    (3, 0, 4, 7),
]
HEX_EDGES = [
    (0, 1),
    (1, 2),
    (2, 3),
    (3, 0),
    (4, 5),
    (5, 6),
    (6, 7),
    (7, 4),
    (0, 4),
    (1, 5),
    (2, 6),
    (3, 7),
]


def imported_project():
    return json.loads(
        (EXAMPLES / "extrusion_pentagonale.json").read_text(encoding="utf-8")
    )


def write_step(path, build):
    gmsh.initialize(["fixture", "-nopopup"], readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("extrusion")
        build(gmsh.model.occ)
        gmsh.model.occ.synchronize()
        gmsh.write(str(path))
    finally:
        gmsh.finalize()


def extrude(occ, xy, sweep):
    vertices = [occ.addPoint(x, y, 0) for x, y in xy]
    edges = [occ.addLine(a, b) for a, b in zip(vertices, vertices[1:] + vertices[:1])]
    cap = occ.addPlaneSurface([occ.addCurveLoop(edges)])
    return occ.extrude([(2, cap)], *sweep)


class ImportedStepIntegration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.session = NativeSession(self.root)
        self.addCleanup(self.session.cancel)

    def check_mesh(self, result, family, expected_count, *, allowed_unsampled=()):
        mesh = read_mesh(Path(result["directory"]) / "mesh.msh")
        self.assertEqual({cell.type for cell in mesh.cells if cell.dim == 3}, {family})
        hexes = mesh.get_cells_type(family)
        self.assertEqual(len(hexes), expected_count)
        self.assertEqual(
            len(np.unique(np.round(mesh.points, decimals=13), axis=0)), len(mesh.points)
        )
        quality = result["report"]["quality"]
        self.assertTrue(quality["accepted"])
        self.assertGreater(quality["min_jacobian_determinant"], 0)
        generation = result["report"]["generation"]
        self.assertTrue(set(generation["cad_vertices_not_sampled"]).issubset(allowed_unsampled))
        self.assertEqual(generation["method"], "rust_direct_structured")
        self.assertFalse(generation["intermediate_mesh_generated"])

        # Compare boundary vs incidence in the volume. An open internal seam
        # would either duplicate coordinates or produce extra exposed faces.
        incidence = Counter(
            tuple(sorted(row[list(f)])) for row in hexes for f in HEX_FACES
        )
        self.assertEqual(set(incidence.values()), {1, 2})
        exposed = {k for k, n in incidence.items() if n == 1}
        surface = {
            tuple(sorted(row[:4])) for c in mesh.cells if c.dim == 2 for row in c.data
        }
        self.assertEqual(exposed, surface)
        if family != "hexahedron":
            mids = {}
            for row in hexes:
                for i, (a, b) in enumerate(HEX_EDGES):
                    edge = tuple(sorted((row[a], row[b])))
                    self.assertEqual(mids.setdefault(edge, row[8 + i]), row[8 + i])
        return mesh, hexes

    def test_quadrilateral_cap_step_preserves_dimensions_and_transform(self):
        source = self.root / "block.stp"
        write_step(source, lambda occ: occ.addBox(0, 0, 0, 6, 4, 3))
        p = imported_project()
        p["mesh"]["structured"]["divisions"] = [4, 2, 3]
        p["mesh"]["order"] = 1
        p["geometry"]["transform"] = {
            "rotation_axis": [0, 1, 0],
            "rotation_degrees": 90,
            "translation": [10, 20, 30],
            "scale": 2,
        }
        result = self.session.generate(p, source=source)
        mesh, _ = self.check_mesh(result, "hexahedron", 24)
        np.testing.assert_allclose(
            mesh.points.min(axis=0), [0.010, 0.020, 0.018], atol=1e-12
        )
        np.testing.assert_allclose(
            mesh.points.max(axis=0), [0.016, 0.028, 0.030], atol=1e-12
        )
        self.assertEqual(result["report"]["generation"]["blocks"], 1)

    def test_oblique_pentagonal_step_has_five_conforming_blocks_and_correct_volume(
        self,
    ):
        p = imported_project()
        p["mesh"]["structured"]["grading"] = [1.15, 1.15, 1.0]
        source = EXAMPLES / "extrusion_pentagonale.step"
        for layout, family in (
            ("serendipity", "hexahedron20"),
            ("complete", "hexahedron27"),
        ):
            with self.subTest(layout=layout):
                p["mesh"]["quadratic_layout"] = layout
                result = self.session.generate(p, source=source)
                mesh, cells = self.check_mesh(result, family, 60)
                self.assertEqual(result["report"]["generation"]["blocks"], 5)
                self.assertEqual(sum(c.dim == 2 for c in mesh.cells), 7)
                p8 = mesh.points[cells[:, :8]]
                volume = 0.0
                for a, b, c in [
                    (1, 2, 6),
                    (2, 3, 6),
                    (3, 7, 6),
                    (7, 4, 6),
                    (4, 5, 6),
                    (5, 1, 6),
                ]:
                    edges = p8[:, [a, b, c], :] - p8[:, [0], :]
                    volume += np.linalg.det(edges).sum() / 6.0
                self.assertAlmostEqual(volume / 1e-9, 46.5, places=8)
                np.testing.assert_allclose(
                    mesh.points.max(axis=0), [0.006, 0.0045, 0.003], atol=1e-12
                )

    def test_tilted_trapezoid_in_step_honors_header_and_project_units(self):
        source = self.root / "tilted.step"
        xy = [(0, 0), (6, 0), (4, 3), (0, 3)]
        sweep = [1.0, 0.5, 4.0]
        angle = 0.61

        def tilted(occ):
            result = extrude(occ, xy, sweep)
            occ.rotate([t for t in result if t[0] == 3], 0, 0, 0, 1, 0, 0, angle)

        write_step(source, tilted)
        p = imported_project()
        p["units"]["input"] = "cm"
        result = self.session.generate(p, source=source)
        mesh, _ = self.check_mesh(result, "hexahedron20", 12)
        caps = np.array([[x, y, 0.0] for x, y in xy])
        vertices = np.concatenate([caps, caps + sweep])
        cs, sn = np.cos(angle), np.sin(angle)
        rotation = np.array([[1.0, 0.0, 0.0], [0.0, cs, -sn], [0.0, sn, cs]])
        expected = vertices @ rotation.T / 1000.0
        np.testing.assert_allclose(
            mesh.points.min(axis=0), expected.min(axis=0), atol=1e-12
        )
        np.testing.assert_allclose(
            mesh.points.max(axis=0), expected.max(axis=0), atol=1e-12
        )
        domain = result["report"]["generation"]["step_extrusion"]
        self.assertAlmostEqual(
            domain["source_volume_in_input_units_cubed"], 0.060, places=10
        )

    def test_triangular_prism_uses_only_hexahedra(self):
        source = self.root / "triangle.step"
        write_step(
            source, lambda occ: extrude(occ, [(0, 0), (4, 0), (1, 3)], (0, 0, 2))
        )
        p = imported_project()
        del p["mesh"]["structured"]
        result = self.session.generate(p, source=source)
        generation = result["report"]["generation"]
        self.assertEqual(generation["blocks"], 3)
        nx, ny, nz = generation["divisions"]
        self.assertEqual(nx, ny)
        self.check_mesh(result, "hexahedron20", 3 * nx * ny * nz)

    def test_incompatible_multi_block_divisions_and_grading_are_explicit(self):
        p = imported_project()
        for structured in (
            {"divisions": [2, 3, 1]},
            {"divisions": [2, 2, 1], "grading": [1.0, 1.1, 1.0]},
        ):
            with self.subTest(structured=structured):
                p["mesh"]["structured"] = structured
                with self.assertRaisesRegex(RuntimeError, "raccorder les secteurs"):
                    self.session.generate(
                        p, source=EXAMPLES / "extrusion_pentagonale.step"
                    )
        self.assertFalse(list(self.root.rglob("mesh.msh")))

    def test_through_bore_keeps_curved_quadratic_wall_and_correct_volume(self):
        fixture = EXAMPLES / "plaque_percee"
        p = json.loads((fixture / "projet.json").read_text(encoding="utf-8"))
        result = self.session.generate(p, source=fixture / "plaque.step")
        # A periodic CAD seam can fall between angular grid nodes. Every actual
        # corner of the rectangular plate must belong to the mesh.
        seam_tags = {e["tag"] for e in result["report"]["entity_catalog"]
                     if e["dimension"] == 0 and np.isclose(
                         np.hypot(e["center"][0] - 0.026, e["center"][1] - 0.018), 0.006)}
        mesh, _ = self.check_mesh(result, "hexahedron20", 144, allowed_unsampled=seam_tags)
        domain = result["report"]["generation"]["step_extrusion"]
        self.assertEqual(domain["decomposition"], "four_sector_o_grid")
        target_volume = (60 * 40 - np.pi * 6 ** 2) * 8
        self.assertAlmostEqual(domain["source_volume_in_input_units_cubed"], target_volume, places=6)
        self.assertEqual(domain["bore"]["group"], "ALESAGE")
        blocks = [(c, ids) for c, ids in zip(mesh.cells, mesh.cell_sets["ALESAGE"])
                  if ids is not None and len(ids)]
        self.assertEqual({c.type for c, _ in blocks}, {"quad8"})
        self.assertEqual(sum(len(ids) for _, ids in blocks), 48)
        wall = mesh.points[np.unique(np.concatenate([c.data[ids].ravel() for c, ids in blocks]))] * 1000
        np.testing.assert_allclose(np.hypot(wall[:, 0] - 26, wall[:, 1] - 18), 6, atol=1e-10, rtol=0.)
        np.testing.assert_allclose([min(wall[:, 2]), max(wall[:, 2])], [0, 8], atol=1e-10)

        # Integrate the actual quadratic cells reread from the file, including the curved wall.
        gmsh.initialize(["qa", "-nopopup"], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.open(str(Path(result["directory"]) / "mesh.msh"))
            points, weights = gmsh.model.mesh.getIntegrationPoints(17, "Gauss6")
            _, determinants, _ = gmsh.model.mesh.getJacobians(17, points)
            self.assertGreater(min(determinants), 0)
            volume_mm3 = np.sum(determinants.reshape((-1, len(weights))) @ weights) * 1e9
            self.assertLess(abs(volume_mm3 / target_volume - 1), 2e-6)
        finally:
            gmsh.finalize()

    def test_rotated_step_bore_in_other_input_units(self):
        source = self.root / "rotated_plate.step"

        def rotate(occ):
            solids = occ.importShapes(str(EXAMPLES / "plaque_percee" / "plaque.step"))
            occ.rotate(solids, 0, 0, 0, 1, 0, 0, 0.6)
            occ.translate(solids, -11, 14, 8)

        write_step(source, rotate)
        p = imported_project()
        p["units"]["input"] = "cm"
        result = self.session.generate(p, source=source)
        mesh = read_mesh(Path(result["directory"]) / "mesh.msh")
        domain = result["report"]["generation"]["step_extrusion"]
        self.assertAlmostEqual(domain["bore"]["radius_in_input_units"], 0.6)
        self.assertTrue(result["report"]["quality"]["accepted"])
        self.assertEqual({c.type for c in mesh.cells if c.dim == 3}, {"hexahedron20"})
        self.assertEqual(sum(len(i) for i in mesh.cell_sets["ALESAGE"] if i is not None), 24)

    def test_unsupported_bores_curves_multiple_solids_and_concave_sections_are_refused(self):
        def perforated(occ, holes):
            box = occ.addBox(0, 0, 0, 6, 6, 2)
            tools = [(3, occ.addCylinder(*hole)) for hole in holes]
            occ.cut([(3, box)], tools)

        def trapezoid_with_bore(occ):
            prism = extrude(occ, [(0, 0), (6, 0), (5, 6), (0, 6)], [0, 0, 2])
            hole = occ.addCylinder(3, 3, 0, 0, 0, 2, 1)
            occ.cut([entity for entity in prism if entity[0] == 3], [(3, hole)])

        def assembly(occ):
            occ.addBox(0, 0, 0, 3, 3, 2)
            occ.addBox(6, 0, 0, 3, 3, 2)

        def tapered(occ):
            wires = []
            for z, width in [(0, 4), (2, 2)]:
                p = [
                    occ.addPoint(x, y, z)
                    for x, y in ((0, 0), (width, 0), (width, width), (0, width))
                ]
                edges = [occ.addLine(a, b) for a, b in zip(p, p[1:] + p[:1])]
                wires.append(occ.addWire(edges))
            occ.addThruSections(wires, makeSolid=True, makeRuled=True)

        fixtures = {
            "tapered": tapered,
            "blind_bore": lambda o: perforated(o, [(3, 3, 1, 0, 0, 2, 1)]),
            "two_bores": lambda o: perforated(o, [(2, 3, 0, 0, 0, 2, 0.5), (4, 3, 0, 0, 0, 2, 0.5)]),
            "inclined_bore": lambda o: perforated(o, [(2, 3, -1, 1, 0, 4, 0.8)]),
            "open_side": lambda o: perforated(o, [(0.5, 3, 0, 0, 0, 2, 1)]),
            "non_rectangular_plate_with_bore": trapezoid_with_bore,
            "assembly": assembly,
            "concave": lambda o: extrude(
                o, [(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)], (0, 0, 1)
            ),
            "sphere": lambda o: o.addSphere(0, 0, 0, 1),
        }
        for name, build in fixtures.items():
            with self.subTest(name=name):
                source = self.root / (name + ".step")
                write_step(source, build)
                with self.assertRaisesRegex(
                    RuntimeError, "CAO importée hors du domaine direct"
                ):
                    self.session.generate(imported_project(), source=source)
        self.assertFalse(list(self.root.rglob("mesh.msh")))
