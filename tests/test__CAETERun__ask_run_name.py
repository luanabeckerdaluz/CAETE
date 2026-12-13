import pytest


def test__ask_run_name__valid(monkeypatch, tmp_path, caete_runner, _mock_questionary):
    monkeypatch.setattr("CAETERun.project_root", tmp_path)
    _mock_questionary("exp_amazonia_01", method="text")

    caete_runner._ask_run_name()

    assert caete_runner.run_name == "exp_amazonia_01"
    assert caete_runner.run_outputs_path == tmp_path / "outputs" / "exp_amazonia_01"


@pytest.mark.parametrize("empty_input", ["", None])
def test__ask_run_name__empty_or_cancelled_raises_system_exit(
    caete_runner, _mock_questionary, loguru_records, empty_input
):
    _mock_questionary(empty_input, method="text")

    with pytest.raises(SystemExit, match="Run name is empty!"):
        caete_runner._ask_run_name()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert "Run name is empty!" in error_messages


def test__ask_run_name__existing_folder_raises_system_exit(
    monkeypatch, tmp_path, caete_runner, _mock_questionary, loguru_records
):
    monkeypatch.setattr("CAETERun.project_root", tmp_path)
    existing_dir = tmp_path / "outputs" / "exp_duplicado"
    existing_dir.mkdir(parents=True)

    _mock_questionary("exp_duplicado", method="text")

    expected_msg = (
        f"Folder '{existing_dir}' already exists. "
        "Please delete it or set a new run name!"
    )

    with pytest.raises(SystemExit, match="already exists"):
        caete_runner._ask_run_name()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert expected_msg in error_messages