import pytest

from log_schema.synth import checkout_spec, generate


@pytest.fixture
def json_lines():
    return list(generate(checkout_spec(), "json", 1500, seed=11))


@pytest.fixture
def logfmt_lines():
    return list(generate(checkout_spec(), "logfmt", 1500, seed=12))
