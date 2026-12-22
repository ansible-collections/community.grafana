from __future__ import absolute_import, division, print_function

__metaclass__ = type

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
