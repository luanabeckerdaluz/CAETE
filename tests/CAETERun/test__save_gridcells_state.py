import joblib
import pytest
from caete import grd


def _make_gridcell_list(out_dir, coords=((295, 175), (300, 176))):
    return [grd(x, y, out_dir) for x, y in coords]


@pytest.mark.parametrize("state_basename", ["state_01", "state_01.pkz"])
def test__save_gridcells_state__success(
    tmp_path, caete_runner, loguru_records, state_basename
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.last_state_pkz_filename = None
    grid_list = _make_gridcell_list(tmp_path, coords=((295, 175), (300, 176)))
    caete_runner.gridcell_objs = grid_list

    caete_runner.save_gridcells_state(state_basename)

    expected_path = tmp_path / "state_01.pkz"
    assert expected_path.is_file()
    assert expected_path.stat().st_size > 0

    loaded = joblib.load(expected_path)
    assert isinstance(loaded, list)
    assert len(loaded) == 2
    assert all(isinstance(item, grd) for item in loaded)

    infos = [r["message"] for r in loguru_records if r["level"].name == "INFO"]
    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]

    assert f"Saving gridcells objects state in file: {expected_path}..." in infos
    assert f"State file {expected_path} was saved!" in successes


def test__save_gridcells_state__overwrites_when_matches_last_state_filename(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.last_state_pkz_filename = "last_state.pkz"

    state_path = tmp_path / "last_state.pkz"
    joblib.dump(
        _make_gridcell_list(tmp_path, coords=((295, 175),)),
        state_path,
        compress=("zlib", 1),
        protocol=4,
    )

    new_list = _make_gridcell_list(tmp_path, coords=((295, 175), (300, 176), (305, 177)))
    caete_runner.gridcell_objs = new_list

    caete_runner.save_gridcells_state("last_state")

    loaded = joblib.load(state_path)
    assert isinstance(loaded, list)
    assert len(loaded) == 3
    assert all(isinstance(item, grd) for item in loaded)

    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]
    assert f"State file {state_path} was saved!" in successes


def test__save_gridcells_state__raises_file_exists_when_not_last_state(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.last_state_pkz_filename = "other_state.pkz"
    caete_runner.gridcell_objs = _make_gridcell_list(tmp_path, coords=((295, 175),))

    existing_path = tmp_path / "existing_state.pkz"
    existing_path.write_bytes(b"already-exists")

    with pytest.raises(FileExistsError, match="already exist!"):
        caete_runner.save_gridcells_state("existing_state")

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert (
        f"State file {existing_path!r} already exist! "
        "Please remove it or set a new state filename."
    ) in errors


@pytest.mark.parametrize("bad_basename", [None, 123, ["state_01"], ("state_01",)])
def test__save_gridcells_state__non_string_raises_value_error(
    caete_runner, loguru_records, bad_basename
):
    with pytest.raises(ValueError, match="Invalid state basename"):
        caete_runner.save_gridcells_state(bad_basename)

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"Invalid state basename (expected str): {bad_basename!r}" in errors


@pytest.mark.parametrize("bad_name", ["", "state.01", "state/01", "state 01", ".pkz"])
def test__save_gridcells_state__invalid_stem_raises_value_error(
    caete_runner, loguru_records, bad_name
):
    with pytest.raises(ValueError, match="Invalid state name"):
        caete_runner.save_gridcells_state(bad_name)

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"Invalid state name: {bad_name!r}" in errors