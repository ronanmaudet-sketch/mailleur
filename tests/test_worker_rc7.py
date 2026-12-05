"""Real native regressions for retained runtimes and optional output artifacts."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest

from atelier.api import MeshingClient
from atelier.native import NativeSession, core_path, gmsh_library

ROOT = Path(__file__).resolve().parents[1]


def project(name="atelier_direct_hex.json"):
    return json.loads((ROOT / "examples" / name).read_text())


class PersistentNativeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core_path()
        gmsh_library()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def session(self, **options):
        session = NativeSession(self.root / str(len(list(self.root.iterdir()))), **options)
        self.addCleanup(session.close)
        return session

    def assert_mesh_equal(self, first, second):
        for key in ("nodes", "elements", "quality", "groups", "correspondences", "cell_counts"):
            self.assertEqual(first["report"][key], second["report"][key], key)
        self.assertEqual((Path(first["directory"]) / "mesh.msh").read_bytes(),
                         (Path(second["directory"]) / "mesh.msh").read_bytes())

    def test_gui_default_and_independent_compact_outputs_preserve_native_mesh(self):
        full = self.session().generate(project())
        compact = self.session(artifacts={key: False for key in
                              ("preview", "replay", "state", "geometry", "project")}).generate(project())
        self.assert_mesh_equal(full, compact)
        self.assertIsNotNone(full["preview"])
        self.assertIsNone(compact["preview"])
        directory = Path(compact["directory"])
        for filename in ("preview.json", "model.brep", "mesh.state.msh", "replay.json", "project.normalized.json"):
            self.assertFalse((directory / filename).exists(), filename)
        self.assertTrue((directory / "mesh.msh").is_file())
        self.assertTrue((directory / "report.json").is_file())
        timings = compact["report"]["timings"]
        for key in ("cad_seconds", "generation_seconds", "validation_seconds", "artifact_write_seconds",
                    "native_operation_seconds", "session_seconds"):
            self.assertGreater(timings[key], 0, key)
        self.assertEqual(timings["preview_seconds"], 0)
        self.assertGreater(timings["mesh_data"]["min_det_jac_seconds"], 0)

    def test_worker_reuses_runtime_and_does_not_reuse_geometry_or_project_settings(self):
        session = self.session(persistent=True, artifacts={"preview": False})
        first = session.generate(project())
        pid = first["report"]["timings"]["transport"]["worker_pid"]
        changed = project()
        changed["geometry"]["transform"] = {"scale": 1.5, "translation": [2, -1, 3]}
        changed["units"]["input"] = "cm"
        changed["mesh"].pop("structured")
        changed["mesh"].update(element_shape="tetrahedron", size=2., min_size=.5)
        changed["repair"].update(enabled=True, make_solids=True)
        second = session.generate(changed)
        self.assertNotEqual(second["report"]["geometry_diagnostics"]["bounds"], first["report"]["geometry_diagnostics"]["bounds"])
        last = session.generate(project())
        self.assert_mesh_equal(first, last)
        self.assertEqual(pid, last["report"]["timings"]["transport"]["worker_pid"])
        self.assertFalse(last["report"]["session"]["cad_reused"])
        self.assertTrue(last["report"]["session"]["persistent_runtime"])

    def test_same_source_path_with_new_contents_is_imported_again(self):
        session = self.session(persistent=True, artifacts={"preview": False})
        source = self.root / "same.stl"
        imported = {"name": "Source invalidation", "mode": "surface", "geometry": {"kind": "import"},
                    "units": {"input": "m", "internal": "m"},
                    "mesh": {"element_shape": "triangle", "size": .6, "min_size": .1, "max_elements": 10000}}
        results = []
        for width in (2, 4, 2):
            facets = []
            for triangle in (((0, 0, 0), (width, 0, 0), (width, 2, 0)),
                             ((0, 0, 0), (width, 2, 0), (0, 2, 0))):
                vertices = "\n".join("vertex " + " ".join(map(str, vertex)) for vertex in triangle)
                facets.append("facet normal 0 0 1\nouter loop\n" + vertices + "\nendloop\nendfacet")
            source.write_text("solid s\n" + "\n".join(facets) + "\nendsolid s\n")
            results.append(session.generate(imported, source))
        self.assertLess(results[0]["report"]["geometry_diagnostics"]["bounds"][1][0],
                        results[1]["report"]["geometry_diagnostics"]["bounds"][1][0])
        self.assert_mesh_equal(results[0], results[2])
        self.assertEqual(len({r["report"]["timings"]["transport"]["worker_pid"] for r in results}), 1)

    def test_timeout_discards_worker_and_next_request_starts_cleanly(self):
        session = self.session(persistent=True)
        first = session.generate(project())
        old_pid = first["report"]["timings"]["transport"]["worker_pid"]
        session.timeout = .000001
        with self.assertRaisesRegex(RuntimeError, "Délai maximal"):
            session.generate(project())
        self.assertIsNone(session._worker_process)
        session.timeout = 30
        last = session.generate(project())
        self.assertNotEqual(old_pid, last["report"]["timings"]["transport"]["worker_pid"])
        self.assert_mesh_equal(first, last)

    def _interrupt_running_request_then_restart(self, close):
        session = self.session(persistent=True)
        slow = project("atelier_solid.json")
        slow["mesh"].update(size=.09, min_size=.04, max_elements=2000000)
        outcome = []
        def run():
            try:
                session.generate(slow)
            except Exception as error:
                outcome.append(error)
        thread = threading.Thread(target=run)
        thread.start()
        deadline = time.monotonic() + 10
        while session._process is None and time.monotonic() < deadline:
            time.sleep(.001)
        self.assertIsNotNone(session._process)
        session.close() if close else session.cancel()
        thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(outcome), 1)
        self.assertIn("annulé", str(outcome[0]))
        self.assertIsNone(session._worker_process)
        self.assertEqual(session.generate(project())["report"]["elements"], 72)

    def test_cancel_running_request_then_restart(self):
        self._interrupt_running_request_then_restart(False)

    def test_close_running_request_then_restart(self):
        self._interrupt_running_request_then_restart(True)

    def test_api_defaults_skip_preview_and_allow_explicit_restore(self):
        with MeshingClient(self.root / "compact") as client:
            result = client.generate(project("atelier_direct_quad.json"))
            self.assertFalse((result.directory / "preview.json").exists())
            self.assertTrue((result.directory / "replay.json").exists())
            self.assertTrue((result.directory / "mesh.state.msh").exists())
            self.assertGreater(result.report["timings"]["api_call_seconds"], 0)
        self.assertIsNone(client._session._worker_process)
        with MeshingClient(self.root / "full", artifacts={"preview": True}) as client:
            result = client.generate(project("atelier_direct_quad.json"))
            self.assertTrue((result.directory / "preview.json").is_file())

    def test_jsonl_bad_line_does_not_break_following_request(self):
        messages = "invalid JSON\n" + json.dumps({"id": "next", "request": {"operation": "capabilities"}}) + "\n"
        run = subprocess.run([str(core_path()), "--worker"], input=messages, text=True,
                             capture_output=True, check=True, timeout=10)
        responses = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertFalse(responses[0]["ok"])
        self.assertTrue(responses[1]["ok"])
        self.assertEqual(responses[1]["id"], "next")

    def test_invalid_artifact_flags_are_refused_before_launch(self):
        for policy in ({"preview": 1}, {"mesh": False}, []):
            with self.assertRaises(ValueError):
                self.session(artifacts=policy)
