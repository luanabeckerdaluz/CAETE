import numpy as np
import pytest


@pytest.mark.parametrize("empty_selection", [[], None])
def test__ask_gridcells__empty_or_cancelled_raises_system_exit(
    caete_runner, _mock_questionary, loguru_records, empty_selection
):
    _mock_questionary(empty_selection, method="checkbox")

    with pytest.raises(SystemExit, match="You need to specify at least 1 region"):
        caete_runner._ask_gridcells()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert "You need to specify at least 1 region to run CAETÊ." in error_messages


def test__ask_gridcells__single_gridcells_builds_expected_grd_calls(
    monkeypatch, caete_runner, _mock_questionary
):
    caete_runner.run_name = "exp_teste"
    monkeypatch.setattr("CAETERun.grd", lambda x, y, run_name: (x, y, run_name))
    _mock_questionary(
        [
            "gridcell186-239 - central",
            "gridcell199-248 - south",
        ],
        method="checkbox",
    )

    caete_runner._ask_gridcells()

    assert caete_runner.gridcell_objs == [
        (239, 186, "exp_teste"),
        (248, 199, "exp_teste"),
    ]


@pytest.mark.parametrize(
    ("region", "mask_filename"),
    [
        ("Amazon Biome region", "mask_BIOMA.npy"),
        ("Pan-amazon region", "mask_raisg-360-720.npy"),
    ],
)
def test__ask_gridcells__region_mask_selects_false_cells_and_breaks(
    monkeypatch, tmp_path, caete_runner, _mock_questionary, region, mask_filename
):
    caete_runner.run_name = "exp_mask"
    monkeypatch.setattr("CAETERun.project_root", tmp_path)
    monkeypatch.setattr("CAETERun.grd", lambda x, y, run_name: (x, y, run_name))

    mask = np.ones((360, 720), dtype=bool)
    mask[10, 25] = False
    mask[300, 500] = False

    mask_dir = tmp_path / "input" / "mask"
    mask_dir.mkdir(parents=True)
    np.save(mask_dir / mask_filename, mask)

    _mock_questionary([region, "gridcell186-239 - central"], method="checkbox")

    caete_runner._ask_gridcells()

    assert caete_runner.gridcell_objs == [
        (25, 10, "exp_mask"),
        (500, 300, "exp_mask")
    ]


def test__ask_gridcells__invalid_region_raises_key_error(
    caete_runner, _mock_questionary, loguru_records
):
    _mock_questionary(["regiao_invalida"], method="checkbox")

    with pytest.raises(KeyError, match="Invalid region option"):
        caete_runner._ask_gridcells()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert "Internal Error: Invalid region option. Please contact support." in error_messages