from pathlib import Path
import pytest
from CAETERun import CAETERun


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
PLS_ATTRS_1000_CSV = FIXTURES_DIR / "pls_attrs-1000.csv"


def test__load_existing_pls__success(monkeypatch, loguru_records):
    assert PLS_ATTRS_1000_CSV.is_file()
    assert PLS_ATTRS_1000_CSV.stat().st_size > 0

    expected_table = {"rows": 1000}

    def _fake_read_pls_table(path: Path):
        assert path == PLS_ATTRS_1000_CSV
        return expected_table

    monkeypatch.setattr("CAETERun.read_pls_table", _fake_read_pls_table)

    result = CAETERun._load_existing_pls_table(PLS_ATTRS_1000_CSV)

    assert result == expected_table
    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]
    assert f"PLS table was successfully read from file '{PLS_ATTRS_1000_CSV}'" in successes


def test__load_existing_pls__uppercase_csv_extension_success(
    tmp_path, monkeypatch, loguru_records
):
    uppercase_csv = tmp_path / "PLS_ATTRS.CSV"
    uppercase_csv.write_text("col1,col2\n1,2\n")

    expected_table = {"rows": 1}
    monkeypatch.setattr("CAETERun.read_pls_table", lambda path: expected_table)

    result = CAETERun._load_existing_pls_table(uppercase_csv)

    assert result == expected_table
    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]
    assert f"PLS table was successfully read from file '{uppercase_csv}'" in successes


def test__load_existing_pls__missing_file_raises_file_not_found(
    tmp_path, loguru_records
):
    missing_path = tmp_path / "nao_existe.csv"

    with pytest.raises(FileNotFoundError, match="does not exist."):
        CAETERun._load_existing_pls_table(missing_path)

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"File '{missing_path}' does not exist." in errors


def test__load_existing_pls__directory_instead_of_file_raises_file_not_found(
    tmp_path, loguru_records
):
    folder_path = tmp_path / "pasta.csv"
    folder_path.mkdir()

    with pytest.raises(FileNotFoundError, match="does not exist."):
        CAETERun._load_existing_pls_table(folder_path)

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    assert f"File '{folder_path}' does not exist." in errors


@pytest.mark.parametrize(
    ("filename", "expected_ext_label"),
    [
        ("tabela.txt", ".txt"),
        ("tabela.parquet", ".parquet"),
        ("tabela_sem_extensao", "no extension"),
    ],
)
def test__load_existing_pls__non_csv_raises_value_error(
    tmp_path, loguru_records, filename, expected_ext_label
):
    bad_file = tmp_path / filename
    bad_file.write_text("conteudo qualquer")

    with pytest.raises(ValueError, match="must be a .csv file"):
        CAETERun._load_existing_pls_table(bad_file)

    errors = [r["message"] for r in loguru_records if r["level"].name == "ERROR"]
    expected_msg = (
        f"File '{bad_file}' must be a .csv file, "
        f"got '{expected_ext_label}'."
    )
    assert expected_msg in errors