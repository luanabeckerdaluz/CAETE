import numpy as np


def test__create_pls_table__success(tmp_path, caete_runner, loguru_records):
    caete_runner.run_outputs_path = tmp_path
    caete_runner.npls = 10

    caete_runner._create_pls_table()

    expected_csv = tmp_path / "pls_attrs-10.csv"
    assert caete_runner.pls_table_path == expected_csv
    assert caete_runner.pls_table_path.is_file()
    assert caete_runner.pls_table_path.stat().st_size > 0

    assert isinstance(caete_runner.pls_table, np.ndarray)
    assert caete_runner.pls_table.ndim == 2
    assert caete_runner.pls_table.shape[1] == 10
    assert caete_runner.npls == 10
    assert caete_runner.pls_table_traits == caete_runner.pls_table.shape[0]

    infos = [r["message"] for r in loguru_records if r["level"].name == "INFO"]
    successes = [r["message"] for r in loguru_records if r["level"].name == "SUCCESS"]

    assert f"Creating a new PLS table on folder {tmp_path}'..." in infos
    assert any(
        msg.startswith(f"PLS table was created in '{caete_runner.pls_table_path}' after ")
        for msg in successes
    )


def test__create_pls_table__creates_missing_output_dir(tmp_path, caete_runner, loguru_records):
    missing_dir = tmp_path / "pasta_inexistente"
    caete_runner.run_outputs_path = missing_dir
    caete_runner.npls = 10

    caete_runner._create_pls_table()

    assert missing_dir.is_dir()
    assert caete_runner.pls_table_path == missing_dir / "pls_attrs-10.csv"
    assert caete_runner.pls_table_path.is_file()
    assert caete_runner.pls_table_path.stat().st_size > 0
    assert caete_runner.pls_table.shape[1] == 10

    infos = [r["message"] for r in loguru_records if r["level"].name == "INFO"]
    assert f"Creating a new PLS table on folder {missing_dir}'..." in infos