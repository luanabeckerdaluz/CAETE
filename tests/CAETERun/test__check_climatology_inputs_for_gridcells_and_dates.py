from types import SimpleNamespace
import cftime
import pytest
from datetime import timedelta


TIME_UNITS = "days since 1860-01-01 00:00:00"
CALENDAR = "proleptic_gregorian"


def _make_gridcells(tmp_path, xy_names, existing_indices=None):
    """Cria gridcells falsos e arquivos .pbz2 opcionais dentro de tmp_path."""
    if existing_indices is None:
        existing_indices = set(range(len(xy_names)))

    gridcells = []
    for idx, xy in enumerate(xy_names):
        fpath = tmp_path / f"input_data_{xy}.pbz2"
        if idx in existing_indices:
            fpath.write_text("dummy")
        gridcells.append(SimpleNamespace(xyname=xy, input_fpath=fpath))
    return gridcells


def _make_stime(
    calendar=CALENDAR,
    units=TIME_UNITS,
    start_offset=0,
    end_offset=365,
):
    """Monta um input_stime com cftime usando proleptic_gregorian."""
    base_dt = cftime.datetime(1860, 1, 1, 0, 0, 0, calendar=calendar)
    start_int = int(
        cftime.date2num(
            base_dt + timedelta(days=start_offset),
            units=units,
            calendar=calendar,
        )
    )
    end_int = int(
        cftime.date2num(
            base_dt + timedelta(days=end_offset),
            units=units,
            calendar=calendar,
        )
    )
    return {
        "time_index": [start_int, end_int],
        "units": units,
        "calendar": calendar,
    }


def test__check_climatology_inputs__valid_with_dates(tmp_path, caete_runner, loguru_records):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1", "grd_2"])
    # 1860 é bissexto em proleptic_gregorian: +365 dias = 1860-12-31
    caete_runner.input_stime = _make_stime(
        calendar=CALENDAR,
        units=TIME_UNITS,
        start_offset=0,
        end_offset=365,
    )

    caete_runner._check_climatology_inputs(
        start_date_str="1860-01-10",
        end_date_str="1860-12-20",
        check_dates=True,
    )

    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]
    assert "All pbz2 input data files are available for all gridcells!" in successes


def test__check_climatology_inputs__check_dates_false_ignores_missing_date_args(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1"])

    caete_runner._check_climatology_inputs(
        start_date_str=None,
        end_date_str=None,
        check_dates=False,
    )

    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]
    assert "All pbz2 input data files are available for all gridcells!" in successes


@pytest.mark.parametrize(
    ("start_str", "end_str"),
    [
        (None, "1860-12-31"),
        ("1860-01-01", None),
        (None, None),
    ],
)
def test__check_climatology_inputs__missing_dates_when_check_dates_true(
    tmp_path, caete_runner, loguru_records, start_str, end_str
):
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1"])

    with pytest.raises(ValueError, match="INTERNAL ERROR"):
        caete_runner._check_climatology_inputs(
            start_date_str=start_str,
            end_date_str=end_str,
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert any("INTERNAL ERROR" in msg for msg in errors)


def test__check_climatology_inputs__missing_pbz2_up_to_five_lists_ids(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(
        tmp_path, ["100-200", "200-300", "300-400"], existing_indices={1}
    )

    with pytest.raises(ValueError, match=r"\['100-200', '300-400'\]"):
        caete_runner._check_climatology_inputs(
            start_date_str="1860-01-01",
            end_date_str="1860-12-31",
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert "Input file 'input_data_...pbz2' is missing for gridcells ['100-200', '300-400']" in errors


def test__check_climatology_inputs__missing_pbz2_more_than_five_shows_count(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    names = [f"cell_{i}" for i in range(7)]
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, names, existing_indices=set())

    with pytest.raises(ValueError, match="7 gridcells!"):
        caete_runner._check_climatology_inputs(
            start_date_str="1860-01-01",
            end_date_str="1860-12-31",
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert "Input file 'input_data_...pbz2' is missing for 7 gridcells!" in errors


@pytest.mark.parametrize("bad_start", ["1860/01/01", "2020-02-30", "invalid"])
def test__check_climatology_inputs__invalid_start_date_format(
    tmp_path, caete_runner, loguru_records, bad_start
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1"])

    with pytest.raises(ValueError, match="Invalid start date"):
        caete_runner._check_climatology_inputs(
            start_date_str=bad_start,
            end_date_str="1860-12-31",
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"Invalid start date '{bad_start}'. Expected format is 'YYYY-MM-DD'." in errors


@pytest.mark.parametrize("bad_end", ["31-12-1860", "1860-13-01", "", 999])
def test__check_climatology_inputs__invalid_end_date_format(
    tmp_path, caete_runner, loguru_records, bad_end
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1"])

    with pytest.raises(ValueError, match="Invalid end date"):
        caete_runner._check_climatology_inputs(
            start_date_str="1860-01-01",
            end_date_str=bad_end,
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"Invalid end date '{bad_end}'. Expected format is 'YYYY-MM-DD'." in errors


def test__check_climatology_inputs__dates_outside_climate_range(
    tmp_path, caete_runner, loguru_records
):
    caete_runner.caete_date_format = "%Y-%m-%d"
    caete_runner.gridcell_objs = _make_gridcells(tmp_path, ["grd_1"])
    caete_runner.input_stime = _make_stime(
        calendar=CALENDAR,
        units=TIME_UNITS,
        start_offset=0,
        end_offset=365,
    )

    with pytest.raises(ValueError):
        caete_runner._check_climatology_inputs(
            start_date_str="1859-06-01",
            end_date_str="1861-01-10",
            check_dates=True,
        )

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert len(errors) == 1
    assert "Run start date (1859-06-01) is earlier than climate first available date (1860-01-01)." in errors[0]
    assert "Run end date (1861-01-10) is later than climate last available date (1860-12-31)." in errors[0]