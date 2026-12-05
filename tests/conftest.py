import tomllib

import pytest

from cost_alloc.generate import MAPPING_TOML, RULES_TOML, Spec, build, write
from cost_alloc.mapping import Mapping
from cost_alloc.rules import parse_rules


@pytest.fixture
def synth_rules():
    rs, issues = parse_rules(tomllib.loads(RULES_TOML))
    assert rs is not None, issues
    return rs


@pytest.fixture
def synth_mapping():
    return Mapping.from_dict(tomllib.loads(MAPPING_TOML))


@pytest.fixture(scope="session")
def sample(tmp_path_factory):
    """A 90-day synthetic data set on disk, shared by the slower tests."""
    out = tmp_path_factory.mktemp("sample")
    spec = build(Spec(seed=11, days=90))
    return write(out, spec)


def rules_from(text: str):
    return parse_rules(tomllib.loads(text))
