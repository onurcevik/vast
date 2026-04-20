import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vast.services import transcriber


@pytest.fixture(autouse=True)
def clear_model_cache() -> None:
    transcriber.reset_model_cache_for_tests()
    yield
    transcriber.reset_model_cache_for_tests()


def test_transcribe_calls_whisper(tmp_path: Path) -> None:
    fake_model = MagicMock()
    fake_model.transcribe.return_value = {"text": " hello world "}

    mock_whisper_mod = MagicMock()
    mock_whisper_mod.load_model.return_value = fake_model

    wav = tmp_path / "a.wav"
    wav.write_bytes(b"fake")

    with patch.dict(sys.modules, {"whisper": mock_whisper_mod}):
        out = transcriber.transcribe(wav, "tiny")

    assert out == "hello world"
    mock_whisper_mod.load_model.assert_called_once_with("tiny")
    fake_model.transcribe.assert_called_once_with(str(wav))


def test_transcribe_caches_model(tmp_path: Path) -> None:
    fake_model = MagicMock()
    fake_model.transcribe.return_value = {"text": "x"}

    mock_whisper_mod = MagicMock()
    mock_whisper_mod.load_model.return_value = fake_model

    wav = tmp_path / "a.wav"
    wav.write_bytes(b"fake")

    with patch.dict(sys.modules, {"whisper": mock_whisper_mod}):
        transcriber.transcribe(wav, "tiny")
        transcriber.transcribe(wav, "tiny")

    assert mock_whisper_mod.load_model.call_count == 1
