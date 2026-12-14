import pytest


@pytest.mark.parametrize(
    ("selected", "expected_allom", "expected_allom_nutri"),
    [
        ("allom + nutry_cycle", True, True),
        ("allom", True, False),
        ("nutry cycle", False, False),
    ],
)
def test__ask_caete_version__all_valid_modes(
    _mock_questionary, caete_runner, selected, expected_allom, expected_allom_nutri
):
    _mock_questionary(return_value = selected, method = "select")

    caete_runner._ask_caete_version()

    assert caete_runner.version == selected
    assert caete_runner.allom is expected_allom
    assert caete_runner.allom_nutri is expected_allom_nutri


def test__ask_caete_version__choices(caete_runner, _mock_questionary):
    mock_select = _mock_questionary(return_value = "allom", method = "select")

    caete_runner._ask_caete_version()

    _, kwargs = mock_select.call_args

    assert kwargs["choices"] is not None
    assert [choice.value for choice in kwargs["choices"]] == [
        "allom + nutry_cycle",
        "allom",
        "nutry cycle",
    ]


def test__ask_caete_version__aborted_raises_system_exit(
    _mock_questionary, caete_runner, loguru_records
):
    _mock_questionary(return_value = None, method = "select")

    with pytest.raises(SystemExit, match="Execution aborted by user"):
        caete_runner._ask_caete_version()

    error_messages = [
        r["message"] for r in loguru_records if r["level"].name == "ERROR"
    ]
    assert "Execution aborted by user" in error_messages
