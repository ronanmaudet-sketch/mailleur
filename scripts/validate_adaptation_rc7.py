"""Reproduce conforming coordinate-plane adaptation with real Rust/Gmsh P2 meshes."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atelier.api import MeshingClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "adaptation")
    proof = parser.parse_args().output.expanduser().resolve()
    proof.mkdir(parents=True, exist_ok=True)
    rows = []
    with MeshingClient(proof / 'runs', persistent=True) as client:
        for mode, shape in [('planar', 'quadrilateral'), ('volume', 'hexahedron')]:
            for layout in ['serendipity', 'complete']:
                p = {'schema_version':1, 'name':'Adaptation par plans', 'mode':mode,
                     'geometry':{'kind':'box' if mode=='volume' else 'plate', 'width':10., 'height':10., 'depth':10., 'holes':[]},
                     'units':{'input':'mm','internal':'m'},
                     'mesh':{'size':1.,'min_size':.1,'order':2,'element_shape':shape,'quadratic_layout':layout,
                             'structured':{'divisions':[10,10,10 if mode=='volume' else 1]},'max_elements':10000},
                     'quality_policy':{'minimum_quality':.05,'poor_threshold':.2,'strict':True}}
                started = time.monotonic()
                base = client.generate(p)
                indicators = {'schema':'atelier.solver.indicators.v1','solver':'protocol-fixture-only','physics':'static',
                              'units':'mm','mesh_id':base.mesh_id,'converged':False,
                              'regions':[{'center':[.5,.5,.5 if mode=='volume' else 0.], 'radius':.2,'error':.2,'target_size':.5}]}
                plan = client.plan_adaptation(base, indicators)
                assert plan['strategy'] == 'targeted_tensor_plane_refinement'
                refined = client.generate(plan['selected_project'])
                for mesh in (base,refined): assert mesh.report['quality']['accepted'] is True
                expected = 1331 if mode=='volume' else 121
                assert refined.report['elements'] == expected, refined.report
                next_indicators = deepcopy(indicators); next_indicators['mesh_id'] = refined.mesh_id
                assert client.plan_adaptation(refined, next_indicators)['requires_remesh'] is False
                # Regression against a stale solver result must still be rejected.
                try: client.plan_adaptation(refined, indicators)
                except RuntimeError: pass
                else: raise AssertionError('Stale mesh identity was accepted')
                for axis in range(3):
                    old = p['mesh']['structured']['divisions'][axis]
                    knots = plan['selected_project']['mesh']['structured']['knots'][axis]
                    assert all(i / old in knots for i in range(old + 1))
                rows.append({'mode':mode,'shape':shape,'layout':layout,'order':2,
                             'base_elements':base.report['elements'],'targeted_elements':refined.report['elements'],
                             'global_halving_reference_elements':8000 if mode=='volume' else 400,
                             'quality_accepted':True,'repeated_absolute_target_no_change':True,'stale_identity_rejected':True,
                             'base_directory':str(base.directory.relative_to(proof)),
                             'refined_directory':str(refined.directory.relative_to(proof)),
                             'plan':plan, 'seconds':time.monotonic()-started})
    result = {'schema':'atelier.rc7.adaptation.validation.v1','cases':rows,
              'scope':'axis-aligned rectangular blocks; complete parameter planes propagate refinement; full regeneration',
              'physical_solver_executed':False,'strict_local_multiblock_remesh':False}
    (proof/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'cases':len(rows),'accepted':True,'report':str(proof/'summary.json')}))

if __name__ == '__main__': main()
