"""An independent set of equivalent cells and failure cases for the materials pack."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_optional_packs_fast_install import ROOT, load_module

mat = load_module(
    ROOT / "packs/materials/skills/zju-materials-computation/scripts/analyze_structure.py",
    "static_cell",
)


class StaticCellTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "POSCAR"

    def cell(self, scale="2", positions="Direct\n0 0 0\n0.25 0.5 0",
             symbols="Na Cl", counts="1 1", axes="2 0 0\n1 2 0\n0 0 3"):
        self.source.write_text(
            f"test cell\n{scale}\n{axes}\n{symbols}\n{counts}\n{positions}\n", encoding="utf-8-sig"
        )
        with patch.object(mat, "_from_pymatgen", side_effect=AssertionError("unexpected fallback")):
            return mat.analyze(self.source)

    def test_direct_and_cartesian_nonorthogonal_cell(self):
        direct = self.cell()
        cart = self.cell(positions="Cartesian\n0 0 0\n1 1 0")
        self.assertEqual(direct["cell"], cart["cell"])
        self.assertEqual(96, direct["cell"]["volume_angstrom3"])
        self.assertEqual("ClNa", direct["composition"]["formula"])
        self.assertEqual("native-static-poscar", direct["executor"]["parser"])
        self.assertEqual(cart["periodic_distance_check"], direct["periodic_distance_check"])
        self.assertEqual([0.25, 0.5, 0.0], cart["periodic_distance_check"]["wrapped_fractional"][1])

    def test_negative_volume_and_axis_scaling(self):
        self.assertEqual(self.cell()["cell"], self.cell(scale="-96")["cell"])
        cart = self.cell("2 3 4", positions="K\n0 0 0\n1.0D+00 1 0")
        self.assertEqual([[4, 0, 0], [2, 6, 0], [0, 0, 12]], cart["cell"]["lattice_angstrom"])
        self.assertEqual([0.25, 0.5, 0.0], cart["periodic_distance_check"]["wrapped_fractional"][1])

    def test_selective_dynamics_retained(self):
        result = self.cell(positions="Selective dynamics\nDirect\n0 0 0 T T F\n0.25 0.5 0 f t f")
        self.assertEqual(10, result["poscar"]["first_position_line"])
        self.assertEqual([[True, True, False], [False, True, False]], result["poscar"]["selective_dynamics"])

    def test_fractional_near_boundary_not_merged(self):
        result = self.cell(positions="Direct\n0 0 0\n0.999995 0 0")["periodic_distance_check"]
        self.assertEqual([-1, 0, 0], result["shift_of_second_wrapped_site"])
        self.assertAlmostEqual(0.00002, result["minimum_distance_angstrom"], places=9)
        self.assertEqual([-0.00002, 0.0, 0.0], result["displacement_angstrom"])

    def test_missing_or_ambiguous_fields(self):
        for kwargs, reason in [
            ({"symbols": "1 1"}, "element symbols"),
            ({"symbols": "Xx Cl"}, "element symbols"),
            ({"counts": "2"}, "one integer"),
            ({"scale": "0"}, "scale"),
            ({"scale": "-1 1 1"}, "scale"),
            ({"positions": "Direct\n0 0 0"}, "missing field"),
            ({"positions": "Direct\n0 0 0\n0 0 0.5\n1 1 1"}, "trailing"),
            ({"positions": "Direct\n0 0 0\nnan 1 1"}, "non-finite"),
            ({"positions": "S\nC\n0 0 0 Y Y N\n0 1 1 F T T"}, "flags"),
            ({"positions": "xyz\n0 0 0\n0 0 0.5"}, "Direct or Cartesian"),
            ({"positions": "Cartesian\n0 0 0\n0 0 0.5", "axes": "1 0 0\n1 0 0\n0 0 1"}, "singular"),
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(mat.StructureInputError, reason):
                self.cell(**kwargs)

    def test_shared_site_indices_and_own_image(self):
        source = self.source.with_suffix(".json")
        source.write_text(json.dumps({
            "lattice_angstrom": [[3, 0, 0], [0, 4, 0], [0, 0, 5]],
            "sites": [
                {"element": "K", "occupancy": 0.3, "fractional": [0, 0, 0]},
                {"element": "Na", "occupancy": 0.7, "fractional": [1, 0, 0]},
            ],
        }), encoding="utf-8")
        result = mat.analyze(source)["periodic_distance_check"]
        self.assertEqual(3.0, result["minimum_distance_angstrom"])
        self.assertEqual([[0, 1], [0, 1]], result["source_index_groups"])
        self.assertNotEqual([0, 0, 0], result["shift_of_second_wrapped_site"])

    def test_explicit_parser_choice(self):
        self.cell()
        with patch.object(mat, "_from_pymatgen", return_value=({}, "optional")) as lookup:
            self.assertEqual(({}, "optional"), mat._load(self.source, use_pymatgen=True))
            lookup.assert_called_once_with(self.source)
