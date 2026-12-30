#!/usr/bin/env python3
"""Deterministic crystal-cell and periodic-distance validation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from itertools import product
from pathlib import Path

import numpy as np


VERSION = "1.1"
AVOGADRO = 6.02214076e23
ANGSTROM3_TO_CM3 = 1e-24
ATOMIC_WEIGHTS = {
    "H": 1.008, "Li": 6.94, "B": 10.81, "C": 12.011, "N": 14.007, "O": 15.999,
    "F": 18.998403, "Na": 22.989769, "Mg": 24.305, "Al": 26.981538, "Si": 28.085,
    "P": 30.973762, "S": 32.06, "Cl": 35.45, "K": 39.0983, "Ca": 40.078,
    "Ti": 47.867, "V": 50.9415, "Cr": 51.9961, "Mn": 54.938044, "Fe": 55.845,
    "Co": 58.933194, "Ni": 58.6934, "Cu": 63.546, "Zn": 65.38, "Ga": 69.723,
    "Ge": 72.630, "As": 74.921595, "Se": 78.971, "Br": 79.904, "Sr": 87.62,
    "Zr": 91.224, "Nb": 92.90637, "Mo": 95.95, "Ru": 101.07, "Rh": 102.9055,
    "Pd": 106.42, "Ag": 107.8682, "Cd": 112.414, "In": 114.818, "Sn": 118.710,
    "Sb": 121.760, "Te": 127.60, "I": 126.90447, "Ba": 137.327, "La": 138.90547,
    "Ce": 140.116, "W": 183.84, "Pt": 195.084, "Au": 196.96657, "Pb": 207.2,
}


class StructureInputError(ValueError):
    pass


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _from_pymatgen(path: Path) -> tuple[dict, str]:
    try:
        import pymatgen.core
        from pymatgen.core import Structure
    except ImportError as exc:
        raise StructureInputError("CIF/POSCAR input requires optional pymatgen") from exc
    try:
        structure = Structure.from_file(str(path))
    except Exception as exc:
        raise StructureInputError(f"pymatgen could not parse {path}: {exc}") from exc
    sites = []
    for site in structure:
        for species, occupancy in site.species.items():
            sites.append({
                "element": species.symbol,
                "fractional": [float(value) for value in site.frac_coords],
                "occupancy": float(occupancy),
            })
    version = getattr(pymatgen.core, "__version__", "unknown")
    return {
        "structure_id": path.stem,
        "lattice_angstrom": structure.lattice.matrix.tolist(),
        "sites": sites,
    }, f"pymatgen-{version}"


ELEMENTS = frozenset("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr
Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu
Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg
Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og
""".split())


def _static_poscar(path: Path) -> tuple[dict, str]:
    """Read an explicit-species static cell. See references/structure-contract.md."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    def tokens(n: int) -> list[str]:
        if n > len(lines) or not (values := lines[n - 1].split("!")[0].split("#")[0].split()):
            raise StructureInputError(f"POSCAR: missing field at line {n}")
        return values

    def numbers(values, n):
        try:
            array = np.array([float(v.replace("D", "E").replace("d", "e")) for v in values])
        except ValueError as exc:
            raise StructureInputError(f"POSCAR: invalid number at line {n}") from exc
        if not np.isfinite(array).all():
            raise StructureInputError(f"POSCAR: non-finite number at line {n}")
        return array

    scale = numbers(tokens(2), 2)
    axes = [tokens(n) for n in (3, 4, 5)]
    if not all(len(row) == 3 for row in axes):
        raise StructureInputError("POSCAR: expected three components on lines 3–5")
    cell = np.array([numbers(row, n) for n, row in enumerate(axes, 3)])
    if len(scale) == 1 and scale[0] < 0:
        volume = abs(float(np.linalg.det(cell)))
        if not math.isfinite(volume) or volume == 0:
            raise StructureInputError("POSCAR: singular or invalid cell for target volume")
        scale = np.array([(-scale[0] / volume) ** (1 / 3)])
    if len(scale) not in (1, 3) or not (scale > 0).all():
        raise StructureInputError("POSCAR: use one nonzero scale or three positive axis scales")
    cell *= scale
    if not np.isfinite(cell).all() or not math.isfinite(float(np.linalg.det(cell))):
        raise StructureInputError("POSCAR: invalid scaled lattice")

    symbols = tokens(6)
    if any(symbol not in ELEMENTS for symbol in symbols):
        raise StructureInputError("POSCAR: need explicit element symbols at line 6; do not guess from a title or POTCAR")
    counts = tokens(7)
    if len(symbols) != len(counts) or not all(s.isdecimal() and len(s) <= 6 for s in counts):
        raise StructureInputError("POSCAR: expected one integer count per species at line 7")
    amounts = list(map(int, counts))
    if min(amounts) < 1 or sum(amounts) > 1000:
        raise StructureInputError("POSCAR: positive counts and at most 1000 sites required")
    selective = tokens(8)[0].lower() in {"s", "selective"}
    mode_line = 9 if selective else 8
    mode = tokens(mode_line)[0].lower()
    if mode not in ("d", "direct", "c", "cartesian", "k", "kartesian"):
        raise StructureInputError(f"POSCAR: specify Direct or Cartesian at line {mode_line}")
    cartesian = not mode.startswith("d")
    positions, flags = [], []
    for n in range(mode_line + 1, mode_line + 1 + sum(amounts)):
        row = tokens(n)
        if len(row) != (6 if selective else 3):
            raise StructureInputError(f"POSCAR: expected xyz{' and three T/F flags' if selective else ''} at line {n}")
        positions.append(numbers(row[:3], n))
        if selective:
            if any(value.upper() not in {"T", "F"} for value in row[3:]):
                raise StructureInputError(f"POSCAR: invalid selective dynamics flags at line {n}")
            flags.append([v.upper() == "T" for v in row[3:]])
    if any(line.strip() for line in lines[mode_line + len(positions):]):
        raise StructureInputError("POSCAR: unexpected trailing rows; separate extra positions, velocities or restart data")
    fractional = np.asarray(positions)
    if cartesian:
        try:
            fractional = np.linalg.solve(cell.T, (fractional * scale).T).T
        except np.linalg.LinAlgError as exc:
            raise StructureInputError("POSCAR: singular cell, cannot interpret Cartesian positions") from exc
    elements = [symbol for symbol, count in zip(symbols, amounts) for _ in range(count)]
    return {
        "structure_id": path.stem,
        "lattice_angstrom": cell,
        "sites": [{"element": symbol, "fractional": pos} for symbol, pos in zip(elements, fractional)],
        "poscar": {
            "species_basis": "file_header_only_not_checked_against_POTCAR",
            "position_mode": "Cartesian" if cartesian else "Direct",
            "first_position_line": mode_line + 1,
            "selective_dynamics": flags if selective else None,
            "applied_xyz_scale": np.broadcast_to(scale, (3,)).tolist(),
        },
    }, "native-static-poscar"


def _load(path: Path, *, use_pymatgen: bool = False) -> tuple[dict, str]:
    if use_pymatgen:
        return _from_pymatgen(path)
    if path.suffix.lower() == ".json":
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StructureInputError(f"invalid structure JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise StructureInputError("structure JSON must be an object")
        return value, "native-json"
    if (path.name.upper() in {"POSCAR", "CONTCAR"} or
            path.suffix.lower() in {".vasp", ".poscar", ".contcar"}):
        return _static_poscar(path)
    return _from_pymatgen(path)


def _angle(a: np.ndarray, b: np.ndarray) -> float:
    denominator = np.linalg.norm(a) * np.linalg.norm(b)
    if denominator == 0:
        raise StructureInputError("lattice vectors must be non-zero")
    cosine = float(np.clip(np.dot(a, b) / denominator, -1.0, 1.0))
    return math.degrees(math.acos(cosine))


def _formula(composition: dict[str, float]) -> str:
    order = sorted(composition)
    if "C" in composition:
        order = ["C"] + (["H"] if "H" in composition else []) + [key for key in order if key not in {"C", "H"}]
    parts = []
    for element in order:
        amount = composition[element]
        rounded = round(amount)
        suffix = "" if math.isclose(amount, 1.0) else str(int(rounded) if math.isclose(amount, rounded) else round(amount, 4))
        parts.append(f"{element}{suffix}")
    return "".join(parts)


def _minimum_image_distance(
    delta: np.ndarray, lattice: np.ndarray, *, exclude_origin: bool
) -> tuple[float, np.ndarray]:
    """Return the distance and selected image for a well-conditioned 3D cell.

    Fractional coordinates may be outside [0, 1).  A first local search gives
    an upper bound; the smallest lattice singular value then gives a finite
    integer box containing every translation that could improve that bound.
    """
    singular_values = np.linalg.svd(lattice, compute_uv=False)
    sigma_min = float(singular_values.min())
    if sigma_min < 1e-8 or float(singular_values.max() / sigma_min) > 1e8:
        raise StructureInputError("lattice is too ill-conditioned for a reliable periodic-distance search")
    base = -np.rint(delta).astype(int)
    best = math.inf
    for offset in product((-1, 0, 1), repeat=3):
        translation = base + np.asarray(offset, dtype=int)
        if exclude_origin and np.all(translation == 0):
            continue
        distance = float(np.linalg.norm((delta + translation) @ lattice))
        if distance < best:
            best, image = distance, translation
    if not math.isfinite(best):
        raise StructureInputError("could not establish a periodic-distance bound")
    radius = best / sigma_min + 1e-12
    bounds = [
        range(math.ceil(-float(delta[index]) - radius), math.floor(-float(delta[index]) + radius) + 1)
        for index in range(3)
    ]
    candidates = math.prod(len(values) for values in bounds)
    if candidates > 2_000_000:
        raise StructureInputError("periodic-distance search is too large for this highly skewed cell")
    for translation_tuple in product(*bounds):
        translation = np.asarray(translation_tuple, dtype=int)
        if exclude_origin and np.all(translation == 0):
            continue
        distance = float(np.linalg.norm((delta + translation) @ lattice))
        if distance < best:
            best, image = distance, translation
    return best, image


def analyze(path: Path, *, use_pymatgen: bool = False) -> dict:
    raw, parser = _load(path, use_pymatgen=use_pymatgen)
    try:
        lattice = np.asarray(raw["lattice_angstrom"], dtype=float)
        sites = list(raw["sites"])
    except (KeyError, TypeError, ValueError) as exc:
        raise StructureInputError("structure requires lattice_angstrom and sites") from exc
    if lattice.shape != (3, 3) or not np.isfinite(lattice).all():
        raise StructureInputError("lattice_angstrom must be a finite 3x3 matrix")
    determinant = float(np.linalg.det(lattice))
    volume = abs(determinant)
    if not math.isfinite(volume) or volume < 1e-6:
        raise StructureInputError("lattice is singular or has negligible volume")
    if not sites or len(sites) > 1000:
        raise StructureInputError("sites must contain between 1 and 1000 entries")

    composition: dict[str, float] = {}
    site_entries = []
    warnings = []
    partial = False
    for index, site in enumerate(sites):
        try:
            element = str(site["element"])
            coordinate = np.asarray(site["fractional"], dtype=float)
            occupancy = float(site.get("occupancy", 1.0))
        except (KeyError, TypeError, ValueError) as exc:
            raise StructureInputError(f"invalid site at index {index}") from exc
        if element not in ELEMENTS:
            raise StructureInputError(f"invalid element token at site {index}: {element}")
        if coordinate.shape != (3,) or not np.isfinite(coordinate).all():
            raise StructureInputError(f"site {index} fractional coordinate must contain three finite numbers")
        if not (0 < occupancy <= 1):
            raise StructureInputError(f"site {index} occupancy must be in (0, 1]")
        partial = partial or occupancy < 1.0
        composition[element] = composition.get(element, 0.0) + occupancy
        wrapped = np.mod(coordinate, 1.0)
        wrapped[np.isclose(wrapped, 1.0, rtol=0, atol=1e-10)] = 0.0
        site_entries.append({
            "source_index": index,
            "element": element,
            "occupancy": occupancy,
            "fractional": wrapped,
        })
    if partial:
        warnings.append("partial occupancy present; no ordering was inferred")

    geometric_sites: list[dict] = []
    for entry in site_entries:
        matched = None
        for site in geometric_sites:
            difference = entry["fractional"] - site["fractional"]
            difference -= np.rint(difference)
            if np.max(np.abs(difference)) < 1e-8:
                matched = site
                break
        if matched is None:
            geometric_sites.append({
                "fractional": entry["fractional"],
                "source_indices": [entry["source_index"]],
                "occupancy_sum": entry["occupancy"],
            })
        else:
            matched["source_indices"].append(entry["source_index"])
            matched["occupancy_sum"] += entry["occupancy"]
            if matched["occupancy_sum"] > 1.0 + 1e-8:
                raise StructureInputError(
                    "co-located site occupancies exceed one; inspect duplicate or malformed disordered sites"
                )
    if any(len(site["source_indices"]) > 1 for site in geometric_sites):
        warnings.append("co-occupied site entries were consolidated for geometric distance checks")

    minimum = math.inf
    minimum_pair = None
    for i, first in enumerate(geometric_sites):
        for j in range(i, len(geometric_sites)):
            delta = geometric_sites[j]["fractional"] - first["fractional"]
            candidate, image = _minimum_image_distance(delta, lattice, exclude_origin=i == j)
            if candidate < minimum:
                minimum = candidate
                groups = [first["source_indices"], geometric_sites[j]["source_indices"]]
                minimum_pair = [indices[0] for indices in groups]
                selected_image = image.tolist()
                vector = ((delta + image) @ lattice).round(12).tolist()
                coordinates = [first["fractional"].tolist(), geometric_sites[j]["fractional"].tolist()]
    if minimum < 0.5:
        warnings.append("minimum periodic distance is below 0.5 angstrom; inspect duplicate or implausible sites")

    lengths = [float(np.linalg.norm(vector)) for vector in lattice]
    angles = [_angle(lattice[1], lattice[2]), _angle(lattice[0], lattice[2]), _angle(lattice[0], lattice[1])]
    unknown = sorted(element for element in composition if element not in ATOMIC_WEIGHTS)
    density = None
    if unknown:
        warnings.append(f"density unavailable; atomic weights missing for: {', '.join(unknown)}")
    else:
        mass_g_mol = sum(ATOMIC_WEIGHTS[element] * amount for element, amount in composition.items())
        density = mass_g_mol / AVOGADRO / (volume * ANGSTROM3_TO_CM3)

    return {
        "schema_version": "1.0",
        "executor": {"name": "analyze_structure", "version": VERSION, "parser": parser},
        "source": {"path": str(path), "sha256": _sha256(path)},
        **({"poscar": raw["poscar"]} if parser == "native-static-poscar" else {}),
        "structure_id": str(raw.get("structure_id") or path.stem),
        "cell": {
            "lattice_angstrom": lattice.tolist(),
            "lengths_angstrom": [round(value, 10) for value in lengths],
            "angles_degrees": [round(value, 10) for value in angles],
            "volume_angstrom3": round(volume, 10),
            "handedness": "right" if determinant > 0 else "left",
        },
        "composition": {
            "formula": _formula(composition),
            "amounts": composition,
            "site_entries": len(sites),
            "geometric_sites": len(geometric_sites),
        },
        "density_g_cm3": None if density is None else round(float(density), 10),
        "periodic_distance_check": {
            "minimum_distance_angstrom": round(minimum, 10),
            "site_indices": minimum_pair,
            "source_index_groups": groups,
            "wrapped_fractional": coordinates,
            "shift_of_second_wrapped_site": selected_image,
            "displacement_angstrom": vector,
            "search_images": "adaptive exact integer-lattice enumeration",
        },
        "warnings": warnings,
        "scientific_claim_status": "geometry_check_only",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Structure JSON, static POSCAR/CONTCAR, .vasp, or CIF")
    parser.add_argument("--pymatgen", action="store_true", help="Request pymatgen explicitly, e.g. for extended VASP files")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        if Path(args.input).resolve() == Path(args.output).resolve():
            raise StructureInputError("choose a separate file for the analysis")
        result = analyze(Path(args.input), use_pymatgen=args.pymatgen)
        Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, UnicodeError, StructureInputError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
