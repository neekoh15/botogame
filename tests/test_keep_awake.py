import pytest

from ogame_bot.keep_awake import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, keep_awake

ES_DISPLAY_REQUIRED = 0x00000002


class _Recorder:
    def __init__(self, result: int = 1) -> None:
        self.calls: list[int] = []
        self.result = result

    def __call__(self, flags: int) -> int:
        self.calls.append(flags)
        return self.result


def test_enter_requires_system_but_not_display() -> None:
    rec = _Recorder()
    with keep_awake(rec):
        assert rec.calls[0] & ES_SYSTEM_REQUIRED
        assert rec.calls[0] & ES_CONTINUOUS
        assert not rec.calls[0] & ES_DISPLAY_REQUIRED
    assert rec.calls[-1] == ES_CONTINUOUS


def test_exit_resets_even_when_body_raises() -> None:
    rec = _Recorder()
    with pytest.raises(RuntimeError), keep_awake(rec):
        raise RuntimeError("boom")
    assert rec.calls[-1] == ES_CONTINUOUS


def test_failure_does_not_raise() -> None:
    rec = _Recorder(result=0)
    with keep_awake(rec):
        pass
    assert len(rec.calls) == 2


def test_non_windows_is_noop() -> None:
    with keep_awake(platform="linux"):
        pass
