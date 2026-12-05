"""Bundle I/O reuse, quadratic connectivity and immutable SI export source."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np

from atelier import formats
from atelier.native import NativeSession


# Independent Gmsh/VTK reference edges; a permutation bug changes physical
# edge positions even when the number of nodes and elements remains correct.
_REFERENCE = {
    "quad8": (2, 16, [[0, 0, 0], [2, 0, 0], [2, 3, 0], [0, 3, 0]],
              [(0, 1), (1, 2), (2, 3), (3, 0)], [(0, 1), (1, 2), (2, 3), (3, 0)]),
    "hexahedron20": (3, 17, [[0, 0, 0], [2, 0, 0], [2, 3, 0], [0, 3, 0],
                           [0, 0, 4], [2, 0, 4], [2, 3, 4], [0, 3, 4]],
                     [(0, 1), (0, 3), (0, 4), (1, 2), (1, 5), (2, 3), (2, 6),
                      (3, 7), (4, 5), (4, 7), (5, 6), (6, 7)],
                     [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7),
                      (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]),
    "wedge15": (3, 18, [[0, 0, 0], [2, 0, 0], [0, 3, 0], [0, 0, 4], [2, 0, 4], [0, 3, 4]],
                [(0, 1), (0, 2), (0, 3), (1, 2), (1, 4), (2, 5), (3, 4), (3, 5), (4, 5)],
                [(0, 1), (1, 2), (2, 0), (3, 4), (4, 5), (5, 3), (0, 3), (1, 4), (2, 5)]),
    "pyramid13": (3, 19, [[0, 0, 0], [2, 0, 0], [2, 3, 0], [0, 3, 0], [.8, 1.2, 4]],
                  [(0, 1), (0, 3), (0, 4), (1, 2), (1, 4), (2, 3), (2, 4), (3, 4)],
                  [(0, 1), (1, 2), (2, 3), (3, 0), (0, 4), (1, 4), (2, 4), (3, 4)]),
}


def _native_available():
    try:
        from atelier.native import core_path, gmsh_library
        return core_path().is_file() and gmsh_library().is_file()
    except (FileNotFoundError, ImportError, OSError, RuntimeError):
        return False


def reference_msh(path, kind="quad8"):
    """MSH4 entity with two overlapping physical groups, without a mesher."""
    dimension, code, corners, gmsh_edges, canonical_edges = _REFERENCE[kind]
    corners = np.asarray(corners, dtype=float)
    points = np.vstack([corners, [(corners[a] + corners[b]) / 2 for a, b in gmsh_edges]])
    counts = "0 0 1 0" if dimension == 2 else "0 0 0 1"
    lines = ["$MeshFormat", "4.1 0 8", "$EndMeshFormat", "$PhysicalNames", "2",
             f'{dimension} 1 "DOMAIN"', f'{dimension} 2 "BODY ALIAS"', "$EndPhysicalNames",
             "$Entities", counts, "1 0 0 0 2 3 4 2 1 2 0", "$EndEntities", "$Nodes",
             f"1 {len(points)} 1 {len(points)}", f"{dimension} 1 0 {len(points)}"]
    lines.extend(str(i) for i in range(1, len(points) + 1))
    lines.extend(f"{x:.17g} {y:.17g} {z:.17g}" for x, y, z in points)
    lines.extend(["$EndNodes", "$Elements", "1 1 1 1", f"{dimension} 1 {code} 1",
                  "1 " + " ".join(str(i) for i in range(1, len(points) + 1)), "$EndElements", ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
    expected = np.vstack([corners, [(corners[a] + corners[b]) / 2 for a, b in canonical_edges]])
    return expected


class BundleReuse(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_full_bundle_normalizes_once_including_cast3m_and_keeps_source_bytes(self):
        source = self.root / "input.msh"
        reference_msh(source)
        before = hashlib.sha256(source.read_bytes()).digest()
        with patch.object(formats, "_read", wraps=formats._read) as read:
            result = formats.export_bundle(source, self.root / "bundle", planar=True)
        self.assertTrue(result["complete"], result["results"])
        self.assertEqual(read.call_count, 1)
        self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), before)
        self.assertEqual(source.read_bytes(), (self.root / "bundle" / "mesh.msh").read_bytes())
        with zipfile.ZipFile(self.root / "bundle" / "exports.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), set(result["files"]))

    def test_quadratic_bundles_keep_physical_node_order_and_overlapping_groups(self):
        for kind in _REFERENCE:
            with self.subTest(kind=kind):
                source = self.root / kind / "input.msh"
                expected = reference_msh(source, kind)
                folder = source.parent / "exports"
                # meshio 5.3.5 reads shell S8R but lacks its CPS8 reader entry;
                # formulation selection is covered separately in test_formats.
                result = formats.export_bundle(source, folder, ["msh", "med", "vtu", "inp"])
                self.assertEqual([r["status"] for r in result["results"]],
                                 ["ok", "ok", "ok", "error" if kind == "pyramid13" else "ok"])
                for extension in ("med", "vtu") + (() if kind == "pyramid13" else ("inp",)):
                    restored = formats.read_mesh(folder / ("mesh." + extension))
                    np.testing.assert_allclose(restored.points[restored.cells_dict[kind][0]], expected,
                                               rtol=0, atol=1e-13)
                for row in result["results"]:
                    if row["status"] == "ok":
                        self.assertEqual(row["groups"]["elements"], {"DOMAIN": 1, "BODY_ALIAS": 1})
                groups = json.loads((folder / "groups.json").read_text())
                self.assertEqual(groups["element_indices"], {"DOMAIN": [[0]], "BODY_ALIAS": [[0]]})
                self.assertEqual(groups["cell_types"], [kind])
                med = formats.read_mesh(folder / "mesh.med")
                self.assertEqual(set(next(iter(med.cell_tags.values()))), {"DOMAIN", "BODY_ALIAS"})
                vtu = formats.read_mesh(folder / "mesh.vtu")
                for name in ("DOMAIN", "BODY_ALIAS"):
                    np.testing.assert_array_equal(vtu.cell_data["group:" + name][0], [1])

    def test_failed_writer_cannot_mutate_shared_arrays_or_replace_previous_export(self):
        source = self.root / "input.msh"
        reference_msh(source)
        folder = self.root / "bundle"
        folder.mkdir()
        (folder / "mesh.vtu").write_text("previous export")
        def fail_after_write(path, mesh):
            self.assertFalse(mesh.points.flags.writeable)
            self.assertFalse(mesh.cells[0].data.flags.writeable)
            self.assertFalse(mesh.cell_sets["DOMAIN"][0].flags.writeable)
            with self.assertRaises(ValueError):
                mesh.points[0, 0] = 12345
            path.write_text("partial write")
            raise RuntimeError("injected failure")
        with patch.object(formats, "_write_vtu", side_effect=fail_after_write):
            result = formats.export_bundle(source, folder, ["vtu", "msh", "med"])
        self.assertEqual([r["status"] for r in result["results"]], ["error", "ok", "ok"])
        self.assertEqual((folder / "mesh.vtu").read_text(), "previous export")
        self.assertFalse(list(folder.glob(".export_*")))
        self.assertEqual(source.read_bytes(), (folder / "mesh.msh").read_bytes())
        with zipfile.ZipFile(folder / "exports.zip") as archive:
            self.assertNotIn("mesh.vtu", archive.namelist())

    def test_new_operation_rereads_same_path_after_source_changes(self):
        source = self.root / "input.msh"
        reference_msh(source)
        with patch.object(formats, "_read", wraps=formats._read) as read:
            first = formats.export_bundle(source, self.root / "first", ["vtu"])
            reference_msh(source, "hexahedron20")
            second = formats.export_bundle(source, self.root / "second", ["vtu"])
        self.assertEqual(read.call_count, 2)
        self.assertEqual(first["results"][0]["cell_counts"], {"quad8": 1})
        self.assertEqual(second["results"][0]["cell_counts"], {"hexahedron20": 1})


class IdentityUnitExport(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.job = self.root / "job"
        reference_msh(self.job / "mesh.msh")
        (self.job / "report.json").write_text(json.dumps({"accepted": True, "quality": {"accepted": True}}))
        self.session = NativeSession(self.root / "workspace")

    def convert(self, source, target, kind, planar, directory):
        if kind == "bundle":
            return formats.export_bundle(source, target, ["msh", "vtu"])
        return formats.convert_mesh(source, target, kind, planar=planar)

    def test_metre_export_skips_native_rescale_and_keeps_hash_quality_and_metadata(self):
        before = {name: (self.job / name).read_bytes() for name in ("mesh.msh", "report.json")}
        target = self.root / "result.msh"
        with patch.object(self.session, "_call") as rescale, patch.object(self.session, "_convert", side_effect=self.convert):
            result = self.session.export(self.job, target, "msh", units="m")
        rescale.assert_not_called()
        self.assertEqual(target.read_bytes(), before["mesh.msh"])
        self.assertEqual({name: (self.job / name).read_bytes() for name in before}, before)
        metadata = json.loads(target.with_name(target.name + ".units.json").read_text())
        self.assertEqual(metadata["coordinate_factor"], 1.0)
        self.assertFalse(metadata["conversion_performed"])
        self.assertFalse(result["coordinate_conversion_performed"])
        self.assertGreaterEqual(result["export_seconds"], 0)

    def test_other_units_still_delegate_coordinate_conversion_to_rust(self):
        requests = []
        def rescale(request, directory):
            requests.append(request)
            # Test the Python/Rust boundary, not a Python numerical rescaler.
            shutil.copyfile(request["source_mesh"], request["output_mesh"])
        with patch.object(self.session, "_call", side_effect=rescale), patch.object(self.session, "_convert", side_effect=self.convert):
            result = self.session.export(self.job, self.root / "result.msh", "msh", units="mm")
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["operation"], "rescale")
        self.assertEqual(requests[0]["factor"], 1000.)
        self.assertTrue(result["coordinate_conversion_performed"])
        self.assertEqual(result["coordinate_conversion_backend"], "rust")

    def test_bundle_contains_unit_and_internal_si_quality_metadata(self):
        with patch.object(self.session, "_call") as rescale, patch.object(self.session, "_convert", side_effect=self.convert):
            self.session.export(self.job, self.root / "result.zip", "bundle", units="m")
        rescale.assert_not_called()
        with zipfile.ZipFile(self.root / "result.zip") as archive:
            self.assertEqual(archive.read("mesh.msh"), (self.job / "mesh.msh").read_bytes())
            self.assertEqual(archive.read("quality_report_internal_SI.json"), (self.job / "report.json").read_bytes())
            self.assertFalse(json.loads(archive.read("units.json"))["conversion_performed"])

    def test_zip_enrichment_failure_preserves_existing_destination(self):
        target = self.root / "result.zip"
        target.write_bytes(b"previous export")
        original = zipfile.ZipFile.writestr
        def fail_units(archive, name, *args, **kwargs):
            if name == "units.json":
                raise OSError("injected metadata failure")
            return original(archive, name, *args, **kwargs)
        with patch.object(self.session, "_convert", side_effect=self.convert), patch.object(zipfile.ZipFile, "writestr", new=fail_units):
            with self.assertRaisesRegex(OSError, "injected"):
                self.session.export(self.job, target, "bundle", units="m")
        self.assertEqual(target.read_bytes(), b"previous export")
        self.assertFalse(list(self.root.glob(".export_*")))

    def test_identity_export_still_refuses_rejected_quality(self):
        (self.job / "report.json").write_text(json.dumps({"accepted": False}))
        with patch.object(self.session, "_call") as rescale, patch.object(self.session, "_convert") as conversion:
            with self.assertRaisesRegex(ValueError, "qualité"):
                self.session.export(self.job, self.root / "result.msh", "msh", units="m")
        rescale.assert_not_called()
        conversion.assert_not_called()

    @unittest.skipUnless(_native_available(), "Noyau Rust/Gmsh non disponibles")
    def test_all_unit_profiles_use_real_native_conversion_and_preserve_source(self):
        source = self.job / "mesh.msh"
        before = source.read_bytes()
        original = formats.read_mesh(source)
        for units, factor in (("m", 1.), ("cm", 100.), ("mm", 1000.), ("in", 1. / .0254)):
            with self.subTest(units=units):
                target = self.root / ("real_" + units + ".msh")
                result = self.session.export(self.job, target, "msh", units=units)
                restored = formats.read_mesh(target)
                np.testing.assert_allclose(restored.points, original.points * factor, rtol=1e-13, atol=1e-13)
                np.testing.assert_array_equal(restored.cells_dict["quad8"], original.cells_dict["quad8"])
                metadata = json.loads(target.with_name(target.name + ".units.json").read_text())
                self.assertEqual(metadata["export"], units)
                self.assertEqual(metadata["coordinate_factor"], factor)
                self.assertEqual(result["coordinate_conversion_performed"], units != "m")
                self.assertEqual(source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
