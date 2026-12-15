"""The self-test must not pass when it checks nothing."""
import pytest

from leakyrag import selftest


def test_unknown_form_id_is_a_usage_error():
    with pytest.raises(SystemExit) as e:
        selftest.main(["--only", "F99"])
    assert e.value.code == 2
