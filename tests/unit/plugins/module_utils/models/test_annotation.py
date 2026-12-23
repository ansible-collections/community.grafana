from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils.models._annotation import (
    Annotation,
    DesiredAnnotation,
    normalize_tags,
)
from ansible_collections.community.grafana.plugins.module_utils.models._comparison import (
    matches,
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
    return DesiredAnnotation(dict(options, **kwargs))


def test_normalize():
    assert normalize_tags(["b", "a : 1", "a:1"]) == ["a:1", "b"]
    reordered = existing(
        tags=["a", "b", "b", "ansible_correlation:run%3A1"], extra=True
    )
    assert matches(existing(), reordered)
    assert existing().to_output()["correlation_key"] == "run:1"


def test_partial_update():
    before = existing(dashboardUID="example", panelId=3)
    after = desired(tags=[]).update(before)
    assert not matches(before, after)
    assert after.id == before.id
    assert before.to_output()["tags"] == ["a", "b"]
    assert after.to_payload() == dict(
        text="Deploy", time=123, timeEnd=123, tags=["ansible_correlation:run%3A1"]
    )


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
