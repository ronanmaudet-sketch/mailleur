"""La charge cohérente du cas de flexion doit conserver le profil parabolique."""
import unittest

from examples.cast3m_flexion.run_example import FORCE, GRIDS, HEIGHT, WIDTH, nodal_loads


class FlexionLoadsTest(unittest.TestCase):
    def test_resultant_and_work_for_linear_and_quadratic_displacements(self):
        for _, ny, nz in GRIDS:
            with self.subTest(ny=ny, nz=nz):
                loads = nodal_loads(ny, nz)
                self.assertAlmostEqual(sum(loads.values()), -FORCE)
                # Une rotation de la section autour de l'axe x fournit un travail nul.
                self.assertAlmostEqual(sum(f * (z - WIDTH/2) for (_, z), f in loads.items()), 0.)
                # Le champ quadratique virtuel s² distingue une traction parabolique
                # d'une charge uniforme de même résultante : intégrale de t_y*s² dA.
                work = sum(f * (y - HEIGHT/2)**2 for (y, _), f in loads.items())
                self.assertAlmostEqual(work, -FORCE * (HEIGHT/2)**2 / 5)
