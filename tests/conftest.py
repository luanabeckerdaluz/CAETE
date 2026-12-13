# tests/conftest.py
import pytest
from loguru import logger
from unittest.mock import MagicMock
from CAETERun import CAETERun


@pytest.fixture
def caete_runner():
    """Cria instância de CAETERun sem rodar __init__."""
    return CAETERun.__new__(CAETERun)


@pytest.fixture
def loguru_records():
    """Captura mensagens emitidas pelo Loguru durante um teste."""
    records = []
    sink_id = logger.add(
        lambda msg: records.append(msg.record),
        level="DEBUG",
    )
    try:
        yield records
    finally:
        logger.remove(sink_id)


@pytest.fixture
def _mock_questionary(monkeypatch):
    def _factory(return_value, method="select"):
        mock_question = MagicMock()
        mock_question.ask.return_value = return_value
        mock_method = MagicMock(return_value=mock_question)
        monkeypatch.setattr(f"CAETERun.questionary.{method}", mock_method)
        return mock_method

    return _factory