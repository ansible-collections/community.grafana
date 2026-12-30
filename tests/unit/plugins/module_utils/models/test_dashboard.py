from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.models._dashboard import (
    Dashboard,
    DesiredDashboard,
)


def existing_dashboard():
    """A dashboard as a lookup by uid returns it."""
    return Dashboard(
        {
            "dashboard": {"uid": "abc", "id": 7, "title": "Nodes", "version": 3},
            "meta": {"folderUid": "infra", "folderTitle": "Infra", "url": "/d/abc"},
        }
    )


def test_search_result_output():
    output = Dashboard({"uid": "abc", "id": 7, "title": "Nodes"}).to_output()

    assert output["uid"] == "abc"
    assert output["folderUid"] is None
    assert output["folderTitle"] == "General"
    assert output["version"] is None
    assert output["model"] is None


def test_desired_drops_managed_fields():
    exported = {"uid": "abc", "title": "Nodes", "id": 123, "version": 7}

    desired = DesiredDashboard(exported)

    assert desired.model == {"uid": "abc", "title": "Nodes"}
    assert desired.to_output()["model"] == {"uid": "abc", "title": "Nodes"}
    # The dashboard JSON given is not changed.
    assert exported["id"] == 123


def test_update_without_changes_matches():
    existing = existing_dashboard()

    updated = DesiredDashboard({"title": "Nodes"}).update(existing)

    assert updated.matches(existing)
    assert updated.uid == "abc"
    assert updated.version == 4
    assert updated.folder_uid == "infra"


def test_update_moves_folder():
    existing = existing_dashboard()
    root = {"uid": "general", "title": "General"}

    updated = DesiredDashboard({"title": "Nodes"}, root).update(existing)

    assert not updated.matches(existing)
    assert updated.folder_uid == ""


def test_update_without_existing_uses_root_folder():
    created = DesiredDashboard({"title": "Nodes"}).update()

    assert created.folder_uid == ""
    assert created.to_output()["folderTitle"] == "General"


def test_lookup_output():
    dashboard = Dashboard(
        {
            "dashboard": {
                "uid": "abc",
                "id": 7,
                "title": "Nodes",
                "version": 3,
                "tags": ["linux"],
            },
            "meta": {
                "folderUid": "infra",
                "folderTitle": "Infra",
                "url": "/d/abc/nodes",
                "provisioned": True,
            },
        }
    )

    assert dashboard.to_output() == {
        "uid": "abc",
        "id": 7,
        "title": "Nodes",
        "url": "/d/abc/nodes",
        "version": 3,
        "tags": ["linux"],
        "folderUid": "infra",
        "folderTitle": "Infra",
        "provisioned": True,
        "model": dashboard.model,
    }


def test_version_from_meta():
    dashboard = Dashboard({"dashboard": {"uid": "abc"}, "meta": {"version": 5}})

    assert dashboard.to_output()["version"] == 5


def test_empty_lookup():
    dashboard = Dashboard({"dashboard": None, "meta": None})

    assert dashboard.model == {}
    assert dashboard.meta == {}
    assert dashboard.uid is None
    assert dashboard.to_output()["tags"] == []


def test_to_dict_is_the_response():
    response = {"dashboard": {"uid": "abc"}, "meta": {}}

    assert Dashboard(response).to_dict() is response


@pytest.mark.parametrize(
    "model, label",
    [({"uid": "abc", "title": "Nodes"}, "Nodes"), ({"uid": "abc"}, "with uid abc")],
)
def test_label(model, label):
    assert DesiredDashboard(model).label == label


@pytest.mark.parametrize(
    "folder_uid, expected",
    [(None, ""), ("", ""), ("general", ""), ("infra", "infra")],
)
def test_folder_uid(folder_uid, expected):
    dashboard = Dashboard({"dashboard": {}, "meta": {"folderUid": folder_uid}})

    assert dashboard.folder_uid == expected


@pytest.mark.parametrize(
    "model, folder_uid, same",
    [
        pytest.param({"title": "A", "id": 9, "version": 9}, "", True, id="managed"),
        pytest.param({"title": "A"}, "general", True, id="root-folder"),
        pytest.param({"title": "A"}, "infra", False, id="folder"),
        pytest.param({"title": "B"}, "", False, id="title"),
        pytest.param({"title": "A", "tags": []}, "", False, id="new-key"),
    ],
)
def test_matches(model, folder_uid, same):
    existing = Dashboard({"dashboard": {"title": "A", "id": 1, "version": 1}})
    other = Dashboard({"dashboard": model, "meta": {"folderUid": folder_uid}})

    assert other.matches(existing) is same
    assert existing.matches(other) is same


def test_comparable_state():
    dashboard = existing_dashboard()

    assert dashboard.comparable_state() == ("infra", {"uid": "abc", "title": "Nodes"})


def test_diff_is_the_output():
    dashboard = existing_dashboard()

    assert dashboard._to_diff() == dashboard.to_output()


def test_diff_model_of_an_update():
    existing = existing_dashboard()
    updated = DesiredDashboard({"title": "New"}).update(existing)

    diff = Dashboard.diff_model(existing, updated)

    assert diff["before"]["title"] == "Nodes"
    assert diff["before"]["version"] == 3
    assert diff["after"]["title"] == "New"
    assert diff["after"]["version"] == 4


def test_update_replaces_the_whole_model():
    existing = Dashboard(
        {"dashboard": {"uid": "abc", "id": 7, "title": "Old", "tags": ["x"]}}
    )
    model = {"title": "New"}

    updated = DesiredDashboard(model).update(existing)

    # The version is not known, so it counts from zero.
    assert updated.model == {"uid": "abc", "id": 7, "title": "New", "version": 1}
    assert model == {"title": "New"}


def test_update_with_a_folder():
    existing = existing_dashboard()
    folder = {"uid": "ops", "title": "Ops"}

    output = DesiredDashboard({"title": "Nodes"}, folder).update(existing).to_output()

    assert output["folderUid"] == "ops"
    assert output["folderTitle"] == "Ops"
    assert output["url"] == "/d/abc"
    assert existing.folder_uid == "infra"


@pytest.mark.parametrize("uid", [None, ""])
def test_update_with_an_empty_uid(uid):
    existing = existing_dashboard()

    updated = DesiredDashboard({"title": "Nodes", "uid": uid}).update(existing)

    assert updated.uid == "abc"
    assert updated.matches(existing)
