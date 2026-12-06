import numpy as np
from scipy.spatial import ConvexHull

from src.interfaces import IPoints
from src.entities import Points
from ..distance_measurer import DistanceMeasurer


class PointsFilter:
    @classmethod
    def filter_coordinates_related_to_plane(
            cls,
            points: IPoints,
            A: float, B: float, C: float, D: float,
            direction: bool,
            min_distance: float = 0,
    ) -> IPoints:
        """
        A, B, C, D are the parameters from the
        Ax + By + Cz + D = 0 plane equation.
        """

        signed_distances: float = DistanceMeasurer.calculate_signed_distance_from_plane(
            points.points, A, B, C, D)

        if direction:
            # Keep points above the plane at the minimum distance
            result_points: np.ndarray = points.points[signed_distances >= min_distance]
        else:
            # Keep points below the plane at the minimum distance
            result_points = points.points[signed_distances <= -min_distance]

        return Points(result_points)

    @staticmethod
    def filter_by_min_max_z(
            points_to_filter: IPoints,
            z_min: float | np.floating,
            z_max: float | np.floating,
            move_align_z: bool = False,
    ) -> IPoints:
        """Filter points_to_filter by min and max z coordinate of points_with_min_max_z."""

        if len(points_to_filter.points) == 0:
            return points_to_filter

        filtered_points: np.ndarray = points_to_filter.points[points_to_filter.points[:, 2] >= z_min]

        if len(filtered_points) == 0:
            return Points(filtered_points)

        if move_align_z:
            # Move intercalated atoms along Oz down to align
            # the lowest intercalated atom with the channel bottom
            move_to: np.float32 = np.min(filtered_points[:, 2]) - z_min
            filtered_points[:, 2] = filtered_points[:, 2] - move_to

        filtered_points = filtered_points[filtered_points[:, 2] <= z_max]

        return Points(filtered_points)

    @staticmethod
    def filter_inside_xy_hull(
            points: IPoints,
            reference_points: IPoints,
            margin: float = 0.0,
    ) -> IPoints:
        """
        Keep the points whose XY projection lies inside the convex hull of the XY projection
        of `reference_points`, with every hull edge pushed outward by `margin` along its normal
        (mitred corners). Points on the boundary are kept; Z is ignored.
        """
        if len(points.points) == 0:
            return points

        reference_xy: np.ndarray = np.unique(np.round(reference_points.points[:, :2], 6), axis=0)
        hull_vertices: np.ndarray = reference_xy[ConvexHull(reference_xy).vertices]  # counter-clockwise

        xy: np.ndarray = points.points[:, :2]
        is_inside: np.ndarray = np.ones(len(xy), dtype=bool)
        epsilon: float = 1e-6

        for i, start in enumerate(hull_vertices):
            edge: np.ndarray = hull_vertices[(i + 1) % len(hull_vertices)] - start
            outward_normal: np.ndarray = np.array([edge[1], -edge[0]]) / np.linalg.norm(edge)
            is_inside &= (xy - start) @ outward_normal <= margin + epsilon

        return Points(points.points[is_inside])
