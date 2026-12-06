"""Filling of all channels: translation vectors, the outline filter and stale saved params."""

import numpy as np
import pytest
from scipy.spatial.distance import pdist

from src.entities import MvpParams, Points
from src.mvp.general.general_model import GeneralModel
from src.projects.intercalation_and_sorption.build_intercalated_structure.semi_manual.inter_atoms_translator import (
    InterAtomsTranslator,
)
from src.services.coordinate_operations import PointsFilter


# Hexagonal lattice of channel centers (side of the lattice triangle is 13.25 A as for the A3 structure)
LATTICE_STEP: float = 13.25
HALF_STEP_X: float = LATTICE_STEP * 3 ** 0.5 / 2
Z_CENTER: float = 5.76


def _center(x: float, y: float, z: float = Z_CENTER) -> np.ndarray:
    return np.array([x, y, z], dtype=np.float64)


def _build_vectors(sign: float) -> list[np.ndarray]:
    """Channel 2 above (sign=1) or below (sign=-1) channel 1; 3 and 4 between them."""
    return InterAtomsTranslator.build_all_channels_translation_vectors(
        center_1=_center(0.0, 0.0),
        center_2=_center(0.0, sign * LATTICE_STEP, z=Z_CENTER + 0.05),
        center_3=_center(-HALF_STEP_X, sign * LATTICE_STEP / 2, z=Z_CENTER - 0.08),
        center_4=_center(HALF_STEP_X, sign * LATTICE_STEP / 2),
    )


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_translation_vectors_cover_ten_distinct_positions(sign: float) -> None:
    vectors: list[np.ndarray] = _build_vectors(sign)

    assert len(vectors) == 10
    assert all(vector[2] == 0.0 for vector in vectors)

    positions: set[tuple[float, float]] = {(round(float(v[0]), 3), round(float(v[1]), 3)) for v in vectors}
    assert len(positions) == 10

    h: float = LATTICE_STEP / 2
    expected: set[tuple[float, float]] = {
        (0.0, 0.0), (0.0, sign * 2 * h), (-HALF_STEP_X, sign * h), (HALF_STEP_X, sign * h),
        (0.0, sign * 4 * h), (-HALF_STEP_X, sign * 3 * h), (HALF_STEP_X, sign * 3 * h),
        (0.0, -sign * 2 * h), (HALF_STEP_X, -sign * h), (-HALF_STEP_X, -sign * h),
    }
    assert positions == {(round(x, 3), round(y, 3)) for x, y in expected}


def test_translation_vectors_form_a_hexagonal_lattice() -> None:
    """Every position has a lattice neighbour at distance LATTICE_STEP (no stray vector)."""
    xy: np.ndarray = np.array([vector[:2] for vector in _build_vectors(1.0)])
    for i, point in enumerate(xy):
        distances: np.ndarray = np.linalg.norm(np.delete(xy, i, axis=0) - point, axis=1)
        assert np.isclose(distances.min(), LATTICE_STEP, atol=1e-6)


@pytest.fixture
def square_reference() -> Points:
    return Points(np.array([[0.0, 0.0, 1.0], [10.0, 0.0, 2.0], [10.0, 10.0, 3.0], [0.0, 10.0, 4.0]]))


def test_hull_filter_without_margin(square_reference: Points) -> None:
    points: Points = Points(np.array([[5.0, 5.0, 0.0], [10.0, 5.0, 0.0], [10.1, 5.0, 0.0], [5.0, -0.1, 0.0]]))

    kept: np.ndarray = PointsFilter.filter_inside_xy_hull(points, square_reference).points

    assert kept.tolist() == [[5.0, 5.0, 0.0], [10.0, 5.0, 0.0]]


def test_hull_filter_margin_is_inclusive_and_mitred(square_reference: Points) -> None:
    points: Points = Points(np.array([
        [11.0, 5.0, 0.0],     # exactly on the enlarged boundary: kept
        [11.05, 5.0, 0.0],    # just outside: removed
        [-1.0, -1.0, 7.0],    # corner of the mitred outline: kept
        [11.0, 11.0, -3.0],   # opposite corner: kept, Z is ignored
        [11.1, 11.1, 0.0],    # beyond the corner: removed
    ]))

    kept: np.ndarray = PointsFilter.filter_inside_xy_hull(points, square_reference, margin=1.0).points

    assert kept.tolist() == [[11.0, 5.0, 0.0], [-1.0, -1.0, 7.0], [11.0, 11.0, -3.0]]


def test_hull_filter_of_empty_points(square_reference: Points) -> None:
    empty: Points = Points(np.empty((0, 3)))

    assert len(PointsFilter.filter_inside_xy_hull(empty, square_reference, margin=1.0).points) == 0


def test_filled_channels_have_no_duplicates_and_keep_original_channels() -> None:
    """Atoms of one channel translated to all positions never coincide and all stay inside the outline."""
    atoms: np.ndarray = np.array([
        [0.0, 2.0, 0.36], [1.9, -1.3, 0.36], [-1.9, -1.3, 0.36], [0.0, 2.0, 4.68],
    ])
    vectors: list[np.ndarray] = _build_vectors(1.0)
    all_atoms: np.ndarray = np.vstack([atoms + vector for vector in vectors])

    assert pdist(all_atoms).min() > 3.0

    outline: Points = Points(np.array([
        [-HALF_STEP_X - 1, 0.0, 0.0], [-HALF_STEP_X - 1, 3 * LATTICE_STEP / 2, 0.0],
        [0.0, 2 * LATTICE_STEP, 0.0], [HALF_STEP_X + 1, 3 * LATTICE_STEP / 2, 0.0],
        [HALF_STEP_X + 1, 0.0, 0.0], [0.0, -LATTICE_STEP / 2, 0.0],
    ]))
    kept: np.ndarray = PointsFilter.filter_inside_xy_hull(Points(all_atoms), outline, margin=1.0).points
    first_four_channels: np.ndarray = np.vstack([atoms + vector for vector in vectors[:4]])

    assert len(kept) < len(all_atoms)
    kept_set: set[tuple[float, ...]] = {tuple(np.round(row, 6)) for row in kept}
    assert all(tuple(np.round(row, 6)) in kept_set for row in first_four_channels)


def test_old_saved_params_with_removed_flag_are_still_loaded() -> None:
    saved: dict = {
        "number_of_planes": 4,
        "to_remove_inter_atoms_with_min_and_max_x_coordinates": False,
    }

    params = GeneralModel._parse_mvp_params(saved)

    assert isinstance(params, MvpParams)
    assert params.number_of_planes == 4
    assert not hasattr(params, "to_remove_inter_atoms_with_min_and_max_x_coordinates")
