"""Test semantic caching without downloading a heavyweight model runtime."""
import sys
import types
from unittest import mock

import envfix.embeddings


def test_graceful_degradation_when_missing():
    original_model = envfix.embeddings._model
    envfix.embeddings._model = None
    try:
        with mock.patch.dict("sys.modules", {"sentence_transformers": None}):
            assert envfix.embeddings.get_embedding("test") is None
            assert envfix.embeddings.cosine_similarity([1.0], [1.0]) == 0.0
    finally:
        envfix.embeddings._model = original_model


def test_successful_embedding():
    mock_model = mock.MagicMock()
    mock_model.encode.return_value.tolist.return_value = [0.1, 0.2, 0.3]
    mock_st_class = mock.MagicMock(return_value=mock_model)
    fake_module = types.ModuleType("sentence_transformers")
    fake_module.SentenceTransformer = mock_st_class
    fake_module.util = mock.MagicMock()

    original_model = envfix.embeddings._model
    envfix.embeddings._model = None
    try:
        with mock.patch.dict("sys.modules", {"sentence_transformers": fake_module}):
            result = envfix.embeddings.get_embedding("hello error")
            assert result == [0.1, 0.2, 0.3]
            envfix.embeddings.get_embedding("second error")
        mock_st_class.assert_called_once_with("all-MiniLM-L6-v2")
    finally:
        envfix.embeddings._model = original_model


def test_cosine_similarity():
    fake_module = types.ModuleType("sentence_transformers")
    fake_module.util = mock.MagicMock()
    fake_module.util.cos_sim.return_value.item.return_value = 0.95

    with mock.patch.dict("sys.modules", {"sentence_transformers": fake_module}):
        score = envfix.embeddings.cosine_similarity([1.0], [1.0])

    assert score == 0.95
    fake_module.util.cos_sim.assert_called_once_with([1.0], [1.0])
