from pathlib import Path
import joblib
import pytest
from caete import grd


def _make_gridcell_list(out_dir, coords=((295, 175), (300, 176)), input_parent=None):
    cells = [grd(x, y, out_dir) for x, y in coords]
    if input_parent is not None:
        for cell in cells:
            cell.input_fpath = Path(input_parent) / f"input_{cell.xyname}.pbz2"
    return cells


def test__load_gridcells_state__success_when_matching_existing_gridcells(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    inputs_dir = tmp_path / "pbz2_data"
    inputs_dir.mkdir()

    caete_runner.gridcell_objs = _make_gridcell_list(
        tmp_path, coords=((300, 176), (295, 175)), input_parent=inputs_dir
    )
    saved_cells = _make_gridcell_list(
        tmp_path, coords=((295, 175), (300, 176)), input_parent=inputs_dir
    )

    pkz_path = tmp_path / "matching.pkz"
    joblib.dump(saved_cells, pkz_path, compress=("zlib", 1), protocol=4)

    caete_runner.load_gridcells_state("matching.pkz")

    assert [item.xyname for item in caete_runner.gridcell_objs] == [
        item.xyname for item in saved_cells
    ]
    assert caete_runner.input_pbz2_files_folder_path == inputs_dir

    infos = [r["message"] for r in loguru_records if r["level"].name == "INFO"]
    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]

    assert f"Reading gridcells objects from state file: {pkz_path}..." in infos
    assert f"State restored from state file {pkz_path}!" in successes


def test__load_gridcells_state__empty_current_gridcells_raises_value_error(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.gridcell_objs = []

    saved_cells = _make_gridcell_list(tmp_path, coords=((295, 175), (300, 176)))
    pkz_path = tmp_path / "state_01.pkz"
    joblib.dump(saved_cells, pkz_path, compress=("zlib", 1), protocol=4)

    with pytest.raises(ValueError, match="Gridcells mismatch between current run"):
        caete_runner.load_gridcells_state("state_01.pkz")

    assert caete_runner.gridcell_objs == []

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert "Gridcells mismatch between current run (0) and loaded state (2)!" in errors


def test__load_gridcells_state__missing_file_raises_file_not_found(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    missing_path = tmp_path / "nao_existe.pkz"

    with pytest.raises(FileNotFoundError, match="does not exist!"):
        caete_runner.load_gridcells_state("nao_existe.pkz")

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"Pkz state file {missing_path} does not exist!" in errors


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"not_a_list": True},
        ("tuple", "not_list"),
        "just_a_string",
        [grd(295, 175, Path("/tmp")), "not_a_grd"],
    ],
)
def test__load_gridcells_state__invalid_content_raises_type_error(
    tmp_path, caete_runner, loguru_records, invalid_payload
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.gridcell_objs = _make_gridcell_list(tmp_path, coords=((295, 175),))

    pkz_path = tmp_path / "invalid_payload.pkz"
    joblib.dump(invalid_payload, pkz_path, compress=("zlib", 1), protocol=4)

    with pytest.raises(TypeError, match="must be a list of grd instances!"):
        caete_runner.load_gridcells_state("invalid_payload.pkz")

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert "loaded_gridcell_objs must be a list of grd instances!" in errors


def test__load_gridcells_state__gridcell_ids_mismatch_raises_value_error(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.gridcell_objs = _make_gridcell_list(tmp_path, coords=((295, 175),))
    loaded_cells = _make_gridcell_list(tmp_path, coords=((295, 175), (300, 176)))

    pkz_path = tmp_path / "mismatch.pkz"
    joblib.dump(loaded_cells, pkz_path, compress=("zlib", 1), protocol=4)

    with pytest.raises(ValueError, match="Gridcells mismatch between current run"):
        caete_runner.load_gridcells_state("mismatch.pkz")

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert (
        "Gridcells mismatch between current run (1) and loaded state (2)!" in errors
    )