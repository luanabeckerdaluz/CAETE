from unittest.mock import MagicMock
import pytest
from loguru import logger
from CAETERun import CAETERun


def _mock_questionary(monkeypatch, return_value, method="select"):
    mock_question = MagicMock()
    mock_question.ask.return_value = return_value
    mock_method = MagicMock(return_value=mock_question)
    monkeypatch.setattr(f"CAETERun.questionary.{method}", mock_method)
    return mock_method


@pytest.mark.parametrize(
    ("selected", "expected_allom", "expected_allom_nutri"),
    [
        ("allom + nutry_cycle", True, True),
        ("allom", True, False),
        ("nutry cycle", False, False),
    ],
)
def test_ask_caete_version_all_valid_modes(
    monkeypatch, caete_runner, selected, expected_allom, expected_allom_nutri
):
    _mock_questionary(monkeypatch, return_value = selected, method = "select")

    caete_runner._ask_caete_version()

    assert caete_runner.version == selected
    assert caete_runner.allom is expected_allom
    assert caete_runner.allom_nutri is expected_allom_nutri


def test_ask_caete_version_choices_structure(monkeypatch, caete_runner):
    mock_select = _mock_questionary(monkeypatch, return_value = "allom", method = "select")

    caete_runner._ask_caete_version()

    _, kwargs = mock_select.call_args

    assert kwargs["choices"] is not None
    assert [choice.value for choice in kwargs["choices"]] == [
        "allom + nutry_cycle",
        "allom",
        "nutry cycle",
    ]


def test_ask_caete_version_aborted_raises_system_exit(
    monkeypatch, caete_runner, loguru_records
):
    _mock_questionary(monkeypatch, return_value = None, method = "select")

    with pytest.raises(SystemExit, match="Execution aborted by user"):
        caete_runner._ask_caete_version()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert "Execution aborted by user" in error_messages
