"""Engine settings must not be discarded on constructor errors."""
from pathlib import Path

import pytest
import yaml

from transcribe.engines import registry
from transcribe.pipeline.engine_run import build_engine


def test_internal_type_error_propagates_without_retrying_defaults(monkeypatch):
    calls = []
    error = TypeError('decoder initialization failed')

    class BrokenEngine:
        def __init__(self, device='cpu', beam_size=5):
            calls.append(beam_size)
            if beam_size != 5:
                raise error

    monkeypatch.setitem(registry._REGISTRY, 'broken_test', BrokenEngine)
    with pytest.raises(TypeError) as raised:
        build_engine('broken_test', 'cpu', {'engines': {'broken_test': {'beam_size': 3}}})
    assert raised.value is error
    assert calls == [3]


def test_unknown_engine_still_raises_key_error():
    with pytest.raises(KeyError, match='Unknown engine'):
        build_engine('does_not_exist', 'cpu', {})


def test_production_config_constructs_active_engines_without_loading_models():
    config = yaml.safe_load((Path(__file__).parents[1] / 'transcribe/config.yaml').read_text(encoding='utf-8'))
    engine = build_engine(config['engine_a'], 'cpu', config)
    assert engine._beam_size == config['engines']['faster_whisper']['beam_size']
    assert engine._recover_short_spans is True
    assert build_engine(config['engine_b'], 'cpu', config) is not None
