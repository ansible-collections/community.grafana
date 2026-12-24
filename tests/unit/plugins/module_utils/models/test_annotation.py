from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.models._annotation import (
    Annotation,
    DesiredAnnotation,
    normalize_tags,
)


def existing(**kwargs):
    row = dict(
        id=1, text="Deploy", time=123, tags=["b", "a", "ansible_correlation:run%3A1"]
    )
    return Annotation.from_response(dict(row, **kwargs))


def desired(**kwargs):
    options = dict(
        text=None,
        tags=None,
        time=None,
        time_end=None,
        dashboard_uid=None,
        panel_id=None,
        correlation_key=None,
    )
    return DesiredAnnotation.from_params(dict(options, **kwargs))


def test_normalize():
    assert normalize_tags(["b", "a : 1", "a:1"]) == ["a:1", "b"]
    reordered = existing(
        tags=["a", "b", "b", "ansible_correlation:run%3A1"], extra=True
    )
    assert existing().matches(reordered)
    assert existing().to_output()["correlation_key"] == "run:1"


def test_partial_update():
    before = existing(dashboardUID="example", panelId=3)
    after = desired(tags=[]).update(before)
    assert not after.matches(before)
    assert after.id == before.id
    assert before.to_output()["tags"] == ["a", "b"]
    assert after.to_payload(before) == {"tags": ["ansible_correlation:run%3A1"]}


def test_new_annotation():
    marker = desired(
        text="Start", time=50, dashboard_uid="example", panel_id=1
    ).update()
    assert "id" not in marker.to_output()
    assert marker.to_payload() == dict(
        text="Start", time=50, timeEnd=50, dashboardUID="example", panelId=1, tags=[]
    )


@pytest.mark.parametrize("end, expected", [(123, 200), (300, 300)])
def test_change_start(end, expected):
    assert (
        desired(time=200).update(existing(timeEnd=end)).to_output()["time_end"]
        == expected
    )


def test_cannot_move_panel():
    with pytest.raises(ValueError, match="panel_id"):
        desired(panel_id=2).update(existing(panelId=1))


def test_preserve_reserved_tags():
    reserved = [
        "ansible_correlation:A",
        "ansible_correlation:B",
        "ansible_correlation:legacy/foo",
    ]
    before = existing(tags=["old"] + reserved)
    assert desired(text="Done").update(before).to_payload(before) == {"text": "Done"}
    assert desired(tags=["new"]).update(before).to_payload(before) == {
        "tags": ["new"] + reserved
    }
    assert desired(correlation_key="run/2").update(before).to_payload(before) == {
        "tags": ["old", "ansible_correlation:run%2F2"]
    }


def test_partial_time_update():
    point = existing()
    region = existing(timeEnd=300)
    assert desired(time=200).update(point).to_payload(point) == {
        "time": 200,
        "timeEnd": 200,
    }
    assert desired(time=200).update(region).to_payload(region) == {"time": 200}


def test_requested_fields():
    request = DesiredAnnotation.from_params(
        dict(text="Deploy", grafana_api_key="secret", url="ignored")
    )
    assert "grafana_api_key" not in request.fields
    assert "url" not in request.fields
    assert request.update(existing()).matches(existing(id=99))
