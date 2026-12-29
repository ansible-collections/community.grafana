from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.models._model import (
    GrafanaModel,
)


class Thing(GrafanaModel):
    """A minimal model, whose comparable state is its name."""

    def comparable_state(self):
        return self.response.get("name")

    def to_output(self):
        return {"uid": self.uid, "name": self.response.get("name")}


class FixedThing(Thing):
    """A model whose fields Grafana fixes."""

    WRITABLE_FIELDS = ("name", "url")


class OpenThing(Thing):
    """A model that can have any field, kept under "body"."""

    MANAGED_FIELDS = ("id", "version")

    @property
    def fields(self):
        return self.response["body"]


def test_is_abstract():
    with pytest.raises(TypeError):
        GrafanaModel({})  # pylint: disable=abstract-class-instantiated


def test_setting_both_field_lists_fails():
    with pytest.raises(TypeError, match="Both"):

        class Both(Thing):  # pylint: disable=unused-variable
            WRITABLE_FIELDS = ("name",)
            MANAGED_FIELDS = ("id",)


def test_inheriting_the_other_field_list_fails():
    with pytest.raises(TypeError, match="Mixed"):

        class Mixed(OpenThing):  # pylint: disable=unused-variable
            WRITABLE_FIELDS = ("name",)


def test_uid_is_read_from_fields():
    assert Thing({"uid": "a"}).uid == "a"
    assert OpenThing({"uid": "a", "body": {"uid": "b"}}).uid == "b"
    assert Thing({}).uid is None


def test_writable_values_defaults_to_every_field():
    assert Thing({"uid": "a", "name": "x"}).writable_values() == {
        "uid": "a",
        "name": "x",
    }


def test_writable_values_keeps_only_writable_fields():
    thing = FixedThing({"id": 1, "name": "x", "readOnly": True})

    assert thing.writable_values() == {"name": "x"}


def test_writable_values_leaves_out_managed_fields():
    thing = OpenThing({"meta": {}, "body": {"id": 1, "version": 2, "any": "x"}})

    assert thing.writable_values() == {"any": "x"}


def test_writable_values_is_a_copy():
    thing = Thing({"name": "x"})

    thing.writable_values()["name"] = "y"

    assert thing.to_dict() == {"name": "x"}


@pytest.mark.parametrize(
    "other, same",
    [({"uid": "b", "name": "x"}, True), ({"uid": "a", "name": "y"}, False)],
)
def test_matches_compares_comparable_state(other, same):
    assert Thing(other).matches(Thing({"uid": "a", "name": "x"})) is same


def test_to_dict_is_the_response():
    response = {"uid": "a"}

    assert Thing(response).to_dict() is response


def test_diff_defaults_to_output():
    thing = Thing({"uid": "a", "name": "x", "secret": "s"})

    assert thing._to_diff() == {"uid": "a", "name": "x"}


def test_diff_model_of_a_delete():
    thing = Thing({"uid": "a", "name": "x"})

    assert Thing.diff_model(thing, None) == {
        "before": {"uid": "a", "name": "x"},
        "after": None,
    }


def test_diff_model_of_a_create():
    thing = Thing({"uid": "a", "name": "x"})

    assert Thing.diff_model(None, thing) == {
        "before": None,
        "after": {"uid": "a", "name": "x"},
    }


def test_diff_model_of_an_update():
    before = Thing({"uid": "a", "name": "x"})
    after = Thing({"uid": "a", "name": "y"})

    assert Thing.diff_model(before, after) == {
        "before": {"uid": "a", "name": "x"},
        "after": {"uid": "a", "name": "y"},
    }
