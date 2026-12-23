from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible_collections.community.grafana.plugins.module_utils.models._comparison import (
    matches,
)


class ExampleModel:
    def __init__(self, name, version):
        self.name = name
        self.version = version

    def _comparable(self):
        return self.name


def test_matches_ignores_fields_outside_comparison():
    assert matches(ExampleModel("a", 1), ExampleModel("a", 2))


def test_matches_detects_changed_value():
    assert not matches(ExampleModel("a", 1), ExampleModel("b", 1))
