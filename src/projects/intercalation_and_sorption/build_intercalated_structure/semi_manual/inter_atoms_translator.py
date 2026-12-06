import numpy as np
from scipy.optimize import minimize

from src.interfaces import IPoints, ICarbonHoneycombChannel, ICarbonHoneycombPlane
from src.services.utils import Logger, ConstantsAtomParams
from src.entities import Points
from src.services.coordinate_operations import (
    PointsOrganizer,
    PointsRotator,
    PointsMover,
    DistanceMeasurer,
)
# from src.structure_visualizer import StructureVisualizer

from src.projects.carbon_honeycomb_actions import CarbonHoneycombUtils
from ..based_on_planes_configs import InterAtomsFilter


logger = Logger("AlAtomsTranslator")


class InterAtomsTranslator:
    @classmethod
    def translate_for_all_channels(
        cls,
        coordinates_carbon: IPoints,
        carbon_channels: list[ICarbonHoneycombChannel],
        inter_atoms_channel_coordinates: IPoints,
    ) -> IPoints:
        """
        Translate the atoms of the first channel to the 10 channel positions of the structure
        (2 full channels, 2 edge channels and 6 partial channels above and below),
        see `build_all_channels_translation_vectors`. Atoms outside the carbon structure
        are not removed here: use `PointsFilter.filter_inside_xy_hull` for that.
        """
        inter_atoms: np.ndarray = inter_atoms_channel_coordinates.points
        edge_channel_centers: list[np.ndarray] = cls.get_centers_of_edge_carbon_channels(coordinates_carbon)

        vectors: list[np.ndarray] = cls.build_all_channels_translation_vectors(
            center_1=carbon_channels[0].center,
            center_2=carbon_channels[1].center,
            center_3=edge_channel_centers[0],
            center_4=edge_channel_centers[1],
        )

        return Points(np.vstack([inter_atoms + vector for vector in vectors]))

    @staticmethod
    def build_all_channels_translation_vectors(
        center_1: np.ndarray,
        center_2: np.ndarray,
        center_3: np.ndarray,
        center_4: np.ndarray,
    ) -> list[np.ndarray]:
        """
        Return the 10 translation vectors (relative to channel 1) of all channel positions.

        Channel 1 is the main channel, 2 is the neighbour full channel, 3 and 4 are the left and right
        edge channels. With t12, t13, t14 = center_{2,3,4} - center_1 (XY only, Z is kept) the positions are:
        0, t12, t13, t14, 2*t12, t12 + t13, t12 + t14, -t12, -t13, -t14.
        """
        def xy_vector(center: np.ndarray) -> np.ndarray:
            vector: np.ndarray = np.array(center, dtype=np.float64) - np.array(center_1, dtype=np.float64)
            vector[2] = 0.0
            return vector

        t12: np.ndarray = xy_vector(center_2)
        t13: np.ndarray = xy_vector(center_3)
        t14: np.ndarray = xy_vector(center_4)

        return [
            np.zeros(3, dtype=np.float64),
            t12, t13, t14,
            2 * t12, t12 + t13, t12 + t14,
            -t12, -t13, -t14,
        ]

    @classmethod
    def translate_for_all_planes(
        cls,
        carbon_channel: ICarbonHoneycombChannel,
        inter_atoms_plane_coordinates: IPoints,
        number_of_planes: int,
        to_try_to_reflect_inter_atoms: bool,
        atom_params: ConstantsAtomParams,
    ) -> IPoints:

        planes: list[ICarbonHoneycombPlane] = carbon_channel.planes[:number_of_planes]

        # al_groups: list[np.ndarray] = cls._group_by_lines(al_plane_coordinates)
        plane_group_map: dict[int, np.ndarray] = cls._match_plane_with_group(
            inter_atoms_plane_coordinates, planes)

        all_inter_atoms_points: IPoints = cls._copy_inter_atoms_points_to_rest_planes(
            plane_group_map, carbon_channel, to_try_to_reflect_inter_atoms, atom_params)

        inter_atoms_points_upd: IPoints = InterAtomsFilter.replace_nearby_atoms_with_one_atom(
            all_inter_atoms_points, atom_params)

        return inter_atoms_points_upd

    @staticmethod
    def _match_plane_with_group(
        inter_atoms_plane_coordinates: IPoints,
        planes: list[ICarbonHoneycombPlane],
    ) -> dict[int, np.ndarray]:
        """ Returns the dict with the plane index and corresponding intercalated atomspoints. """

        plane_group_map: dict[int, list[np.ndarray]] = {
            plane_i: [] for plane_i in range(len(planes))
        }

        for atom in inter_atoms_plane_coordinates.points:
            min_dist: float = np.inf
            plane_indexes: list[int] = []

            for plane_i, plane in enumerate(planes):
                min_distances: np.ndarray = DistanceMeasurer.calculate_min_distances(np.array([atom]), plane.points)
                min_dist_plane: float = round(min(min_distances), 2)

                if min_dist_plane < min_dist:
                    min_dist: float = min_dist_plane
                    plane_indexes = [plane_i]

                elif min_dist == min_dist_plane:
                    plane_indexes.append(plane_i)

            for plane_i in plane_indexes:
                plane_group_map[plane_i].append(atom)

        # Filter plane groups with the max length
        plane_group_map = {
            key: value
            for key, value in plane_group_map.items()
            # if len(value) == max_len
            if value
        }

        return {
            key: np.array(value)
            for key, value
            in plane_group_map.items()
        }

    @classmethod
    def _copy_inter_atoms_points_to_rest_planes(
            cls,
            plane_group_map: dict[int, np.ndarray],
            carbon_channel: ICarbonHoneycombChannel,
            to_try_to_reflect_inter_atoms: bool,
            atom_params: ConstantsAtomParams,
    ) -> IPoints:
        planes: list[ICarbonHoneycombPlane] = carbon_channel.planes
        # channel_center: np.ndarray = carbon_channel.center
        all_inter_atoms_points: list[np.ndarray] = []
        min_allowed_dist = atom_params.MIN_ALLOWED_DIST_BETWEEN_ATOMS

        for plane_i, plane in enumerate(planes):
            if plane_i in plane_group_map:
                # Just add the related points
                all_inter_atoms_points.append(plane_group_map[plane_i])

                # Update the minimum allowed distance according to the built plane
                # (take 95% of the minimum distance for some margin)
                min_dist = np.min(
                    DistanceMeasurer.calculate_min_distances(
                        plane_group_map[plane_i], plane.points
                    )
                )
                if min_dist * 0.98 < min_allowed_dist:
                    min_allowed_dist = min_dist
                    logger.warning(
                        "Min allowed distance between intercalated atoms and carbon atoms "
                        f"is less than {atom_params.DIST_BETWEEN_ATOMS:.2f}: {min_allowed_dist:.2f}"
                    )

            # Get the index of the related plane
            group_i: int = plane_i % len(plane_group_map)

            if group_i not in plane_group_map:
                logger.warning(f"Group {group_i} not found in plane_group_map ({plane_group_map.keys()})")
                continue

            inter_atoms_points = Points(plane_group_map[group_i])
            # inter_atoms_points_moved: IPoints = cls._move_inter_atoms_to_other_plane(
            #     inter_atoms_points, channel_center,
            #     inter_atoms_points_plane=planes[group_i],
            #     target_plane=plane,
            # )

            # all_inter_atoms.append(inter_atoms_moved.points)
            # continue

            angle: float = (group_i - plane_i) * np.pi / 3
            # logger.info(f"Angle: {angle / np.pi * 180} degrees")

            inter_atoms_points_rotated: IPoints = PointsRotator.rotate_around_z_parallel_line(
                inter_atoms_points, line_point=carbon_channel.center, angle=angle)

            if to_try_to_reflect_inter_atoms:
                # Check if we need to reflect points
                inter_atoms_points_reflected: IPoints = PointsMover.reflect_through_vertical_axis(
                    inter_atoms_points_rotated)

                reflected_min_dists: np.ndarray = DistanceMeasurer.calculate_min_distances(
                    inter_atoms_points_reflected.points, plane.points)
                rotated_min_dists: np.ndarray = DistanceMeasurer.calculate_min_distances(
                    inter_atoms_points_rotated.points, plane.points)

                if np.min(reflected_min_dists) > min_allowed_dist and (
                        np.sum(reflected_min_dists) > np.sum(rotated_min_dists)):
                    all_inter_atoms_points.append(inter_atoms_points_reflected.points)
                else:
                    all_inter_atoms_points.append(inter_atoms_points_rotated.points)

            else:
                all_inter_atoms_points.append(inter_atoms_points_rotated.points)

        inter_atoms_points_ndarray: np.ndarray = np.concatenate(all_inter_atoms_points)
        return Points(inter_atoms_points_ndarray)

    @staticmethod
    def _move_inter_atoms_to_other_plane(
        inter_atoms_points: IPoints,
        channel_center: np.ndarray,
        inter_atoms_points_plane: ICarbonHoneycombPlane,
        target_plane: ICarbonHoneycombPlane,
    ) -> IPoints:
        """
        It does 3 steps:
        1) move inter_atoms from inter_atoms center to the center of the inter_atoms_plane,
        2) move inter_atoms from 1) step point to target_plane center,
        3) move inter_atoms from 2) step point in the direction to the channel_center on the distance,
        that equals length of the vector from 1) step (to keep the same distance betweenintercalated atoms and plane).
        """

        # Step 1: Move intercalated atoms to `inter_atoms_plane` center
        vector_1: np.ndarray = inter_atoms_points_plane.center - inter_atoms_points.center
        dist_from_plane: np.floating = np.linalg.norm(vector_1)

        # Step 2: Move from `inter_atoms_points_plane.center` to `target_plane.center`
        vector_2: np.ndarray = target_plane.center - inter_atoms_points_plane.center

        # Step 3: Move in the direction of `channel_center` to maintain distance
        direction_vector = channel_center - target_plane.center

        # Compute length and normalize direction vector
        direction_length: np.floating = np.linalg.norm(direction_vector)
        if direction_length == 0:
            return Points(points=inter_atoms_points.points + vector_1 + vector_2)  # No need to move further

        unit_direction = direction_vector / direction_length
        scaled_vector = unit_direction * dist_from_plane  # Keep the same distance

        # Compute final transformed points
        transformed_points: np.ndarray = inter_atoms_points.points + vector_1 + vector_2 + scaled_vector

        return Points(points=transformed_points)

    @classmethod
    def _adjust_inter_atoms(
        cls,
        inter_atoms_points: IPoints,
        plane: ICarbonHoneycombPlane,
    ) -> IPoints:
        """
        Rotate a bit to find the min distance variation 
        between inter_atoms points and the plane. 
        """
        init_angle: np.ndarray = np.array([0.0])

        result = minimize(
            cls._func_to_minimize,
            init_angle,
            args=(inter_atoms_points, plane),
            method="Powell",
            options={"disp": True},
        )

        result_angle: float = result.x.item()

        rotated_points: IPoints = PointsRotator.rotate_on_angle_related_center(
            inter_atoms_points, angle_z=result_angle)

        return rotated_points

    @staticmethod
    def _func_to_minimize(
        angle_z: np.ndarray,
        inter_atoms_points: IPoints,
        plane: ICarbonHoneycombPlane,
    ) -> np.floating:
        rotated_points: IPoints = PointsRotator.rotate_on_angle_related_center(
            inter_atoms_points, angle_z=angle_z[0])

        min_dists: np.ndarray = DistanceMeasurer.calculate_min_distances(
            rotated_points.points, plane.points)

        var_result: np.floating = np.var(min_dists)

        if np.any(min_dists < 1.0):
            # Avoid situations whenintercalated atoms are too close to the plane
            return var_result * 10

        return var_result

    @classmethod
    def get_centers_of_edge_carbon_channels(
        cls,
        coordinates_carbon: IPoints,
    ) -> list[np.ndarray]:
        """
        Takes the lines with the points with the same Y coordinate,
        takes left and right (with the min and max X coordinate) parallel segments from the lines
        and returns the centers of the segment pairs.
        """
        # Get honeycomb planes groups filtered by same Y coordinate
        honeycomb_planes_groups = cls._get_honeycomb_planes_groups(coordinates_carbon)

        # Find X boundaries
        all_x_coords = [key[0] for group in honeycomb_planes_groups for key in group.keys()]
        min_x = min(all_x_coords)
        max_x = max(all_x_coords)

        # Get centers for left (min_x) and right (max_x) edge channels
        left_center = cls._get_edge_channel_center(honeycomb_planes_groups, min_x)
        right_center = cls._get_edge_channel_center(honeycomb_planes_groups, max_x)

        return [left_center, right_center]

    @staticmethod
    def _get_honeycomb_planes_groups(
        coordinates_carbon: IPoints,
    ) -> list[dict[tuple[np.float32, np.float32], np.ndarray]]:
        """Get honeycomb plane groups filtered by same Y coordinate within each group."""
        # Get the lines with the points with the same Y coordinate
        groups_by_xy_lines = PointsOrganizer.group_by_the_xy_lines(
            PointsOrganizer.group_by_unique_xy(coordinates_carbon.points),
            epsilon=1e-1,
            min_points_in_line=3,
        )

        honeycomb_planes_groups = CarbonHoneycombUtils.split_xy_groups_by_max_distances(
            groups_by_xy_lines, max_distance_between_xy_groups=3
        )

        # Filter groups where both keys have the same Y coordinate
        return [
            group for group in honeycomb_planes_groups
            if len(group.keys()) >= 2
            and np.round(list(group.keys())[0][1], 3) == np.round(list(group.keys())[1][1], 3)
        ]

    @classmethod
    def _get_edge_channel_center(
        cls,
        honeycomb_planes_groups: list[dict[tuple[np.float32, np.float32], np.ndarray]],
        target_x: np.floating,
    ) -> np.ndarray:
        """Get the center of an edge channel at the specified X boundary."""
        # Filter groups containing the target X coordinate
        filtered_groups = [
            group for group in honeycomb_planes_groups
            if any(np.round(key[0], 3) == np.round(target_x, 3) for key in group.keys())
        ]

        # Extract and concatenate all coordinates from filtered groups
        coordinates = np.concatenate([
            point for group in filtered_groups for point in group.values()
        ])

        return cls._calculate_center_from_unique_coordinates(coordinates)

    @staticmethod
    def _calculate_center_from_unique_coordinates(
        coordinates: np.ndarray,
    ) -> np.ndarray:
        """Calculate center as mean of unique x, y, z coordinates (rounded to 4 decimals)."""
        unique_x = np.unique(np.round(coordinates[:, 0], 4))
        unique_y = np.unique(np.round(coordinates[:, 1], 4))
        unique_z = np.unique(np.round(coordinates[:, 2], 4))

        return np.array([np.mean(unique_x), np.mean(unique_y), np.mean(unique_z)])
