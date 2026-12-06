"""Contract tests for MCP behaviour hints and the compact atom payload."""

import asyncio

from src.mcp_server.server import add_atoms, server

READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "list_projects", "list_elements", "list_structures", "list_result_files",
    "get_intercalation_constants", "get_channel_params", "get_plane_geometry",
    "get_carbon_coordinates", "read_inter_atoms", "get_distance_matrix",
    "generate_atoms_near_planes", "generate_atoms_opposite_centers",
    "generate_atoms_opposite_faces", "get_polygon_reference_sites",
    "generate_atoms_at_polygon_sites", "measure_polygon_site_distances",
    "measure_candidate_addition_distances", "validate_structure",
    "compare_structures", "load_run_checkpoint", "list_run_checkpoints",
})
WRITES_NEW_FILES_TOOLS: frozenset[str] = frozenset({
    "write_final_structure", "convert_csv_to_dat", "cut_intercalated_cell",
})


def test_every_tool_declares_behaviour_hints() -> None:
    """Every tool must say whether it is read-only, additive or able to overwrite."""
    tools = asyncio.run(server.list_tools())

    for tool in tools:
        assert tool.annotations is not None, tool.name
        assert tool.annotations.open_world_hint is False, tool.name
        assert tool.annotations.read_only_hint is not None, tool.name
        assert tool.annotations.destructive_hint is not None, tool.name

    by_name = {tool.name: tool.annotations for tool in tools}
    for name in READ_ONLY_TOOLS:
        assert by_name[name].read_only_hint is True, name
        assert by_name[name].destructive_hint is False, name
    for name in WRITES_NEW_FILES_TOOLS:
        assert by_name[name].read_only_hint is False, name
        assert by_name[name].destructive_hint is False, name
    for name in set(by_name) - READ_ONLY_TOOLS - WRITES_NEW_FILES_TOOLS:
        assert by_name[name].read_only_hint is False, name
        assert by_name[name].destructive_hint is True, name


def test_edit_result_returns_coordinates_and_ids_without_duplicate_records() -> None:
    """Atoms are returned once, as parallel `coordinates` and `atom_ids` lists."""
    result = add_atoms(
        "ar", "synthetic",
        new_atoms=[[0.0, 0.0, 0.0]],
        atoms=[[1.0, 1.0, 1.0]],
    )

    assert set(result) == {"num_of_atoms", "coordinates", "atom_ids"}
    assert len(result["coordinates"]) == len(result["atom_ids"]) == result["num_of_atoms"] == 2
