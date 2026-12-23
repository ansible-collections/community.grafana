from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json
from datetime import datetime
from unittest import mock

import pytest

from ansible.errors import AnsibleRequiredOptionError
from ansible.plugins.loader import callback_loader

from ansible_collections.community.grafana.plugins.callback import (
    grafana_annotations,
)

GRAFANA_URL = "https://grafana.example.com/api/annotations"


@pytest.fixture
def open_url(mocker):
    return mocker.patch.object(grafana_annotations, "open_url")


@pytest.fixture
def display():
    return mock.Mock(verbosity=0)


@pytest.fixture
def make_callback(display):
    def _make(**options):
        options.setdefault("grafana_url", GRAFANA_URL)
        callback = callback_loader.get(
            "community.grafana.grafana_annotations", display=display
        )
        callback.set_options(direct=options)
        callback.playbook = "site.yml"
        return callback

    return _make


def sent_annotations(open_url):
    return [json.loads(c.kwargs["data"]) for c in open_url.call_args_list]


def failed_result(host="web1"):
    result = mock.Mock()
    result._task = "install packages"
    result._host.name = host
    result._result = {"msg": "boom"}
    return result


def test_to_millis():
    dt = datetime(2024, 1, 2, 3, 4, 5)
    assert grafana_annotations.to_millis(dt) == int(dt.strftime("%s")) * 1000


class TestCallbackOptions:
    def test_basic_auth(self, make_callback):
        callback = make_callback(grafana_user="alice", grafana_password="secret")

        assert callback.force_basic_auth is True
        assert "Authorization" not in callback.headers
        assert callback.grafana_user == "alice"
        assert callback.grafana_password == "secret"
        assert callback.validate_grafana_certs is True
        assert callback.http_agent == "Ansible (grafana_annotations callback)"

    def test_api_key(self, make_callback):
        callback = make_callback(grafana_api_key="token")

        assert callback.force_basic_auth is False
        assert callback.headers["Authorization"] == "Bearer token"

    def test_url_is_required(self, make_callback):
        with pytest.raises(AnsibleRequiredOptionError, match="grafana_url"):
            make_callback(grafana_url=None)


class TestCallbackEvents:
    def test_playbook_on_start(self, make_callback, open_url):
        callback = make_callback(grafana_user="alice", grafana_password="secret")
        playbook = mock.Mock(_file_name="deploy.yml")

        callback.v2_playbook_on_start(playbook)

        open_url.assert_called_once()
        call = open_url.call_args
        assert call.args == (GRAFANA_URL,)
        assert call.kwargs["method"] == "POST"
        assert call.kwargs["url_username"] == "alice"
        assert call.kwargs["url_password"] == "secret"
        assert call.kwargs["force_basic_auth"] is True
        assert call.kwargs["validate_certs"] is True
        annotation = sent_annotations(open_url)[0]
        assert annotation["time"] == grafana_annotations.to_millis(callback.start_time)
        assert annotation["tags"] == [
            "ansible",
            "ansible_event_start",
            "deploy.yml",
            callback.hostname,
        ]
        assert annotation["text"].startswith("Started playbook deploy.yml")

    def test_task_failures_off_by_default(self, make_callback, open_url):
        make_callback().v2_runner_on_failed(failed_result())
        open_url.assert_not_called()

    def test_check_mode_off_by_default(self, make_callback, monkeypatch):
        monkeypatch.setattr(grafana_annotations.context, "CLIARGS", {"check": True})
        assert make_callback().disabled

    def test_preview_per_panel(self, make_callback, open_url, monkeypatch):
        monkeypatch.setattr(grafana_annotations.context, "CLIARGS", {"check": True})
        callback = make_callback(
            annotate_check_mode=True,
            task_failure_annotations=True,
            grafana_panel_ids=[1, 2],
        )
        callback.v2_runner_on_failed(failed_result())
        assert [a["tags"].count("preview") for a in sent_annotations(open_url)] == [
            1,
            1,
        ]

    def test_runner_on_failed(self, make_callback, open_url):
        callback = make_callback(task_failure_annotations=True)

        callback.v2_runner_on_failed(failed_result())

        annotation = sent_annotations(open_url)[0]
        assert annotation["tags"] == [
            "ansible",
            "ansible_event_failure",
            "site.yml",
            callback.hostname,
        ]
        assert "'install packages' failed on web1" in annotation["text"]
        assert "boom" in annotation["text"]
        assert "dashboardId" not in annotation

    @pytest.mark.parametrize("task_no_log", [True, False])
    def test_no_log(self, make_callback, open_url, task_no_log):
        result = failed_result()
        result._task = mock.Mock(no_log=task_no_log)
        result._task.__str__ = mock.Mock(return_value="private name")
        result._result["_ansible_no_log"] = not task_no_log
        make_callback(task_failure_annotations=True).v2_runner_on_failed(result)
        text = sent_annotations(open_url)[0]["text"]
        assert "private name" not in text
        assert "boom" not in text
        assert "[no_log]" in text

    def test_runner_on_failed_ignore_errors(self, make_callback, open_url):
        callback = make_callback(task_failure_annotations=True)

        callback.v2_runner_on_failed(failed_result(), ignore_errors=True)

        open_url.assert_not_called()

    def test_annotation_per_panel(self, make_callback, open_url):
        callback = make_callback(
            grafana_dashboard_id="12",
            grafana_panel_ids=["1", "4"],
            task_failure_annotations=True,
        )

        callback.v2_playbook_on_start(mock.Mock(_file_name="site.yml"))
        callback.v2_runner_on_failed(failed_result())
        callback.v2_playbook_on_stats(mock.Mock(processed={}))

        annotations = sent_annotations(open_url)
        assert [a["panelId"] for a in annotations] == [1, 4] * 3
        assert all(a["dashboardId"] == 12 for a in annotations)

    @pytest.mark.parametrize(
        "errors, status",
        [pytest.param(0, "OK", id="ok"), pytest.param(2, "FAILED", id="failed")],
    )
    def test_playbook_on_stats(self, make_callback, open_url, errors, status):
        callback = make_callback(grafana_dashboard_id="12")
        stats = mock.Mock(processed={"web1": 1})
        stats.summarize.return_value = {"ok": 3, "failures": errors}

        callback.v2_playbook_on_stats(stats)

        annotation = sent_annotations(open_url)[0]
        assert annotation["isRegion"] is True
        assert annotation["dashboardId"] == 12
        assert annotation["timeEnd"] >= annotation["time"]
        assert annotation["tags"] == [
            "ansible",
            "ansible_report",
            "site.yml",
            callback.hostname,
            "ansible_status_" + status.lower(),
        ]
        assert "Status: %s" % status in annotation["text"]
        assert '"web1": {"ok": 3, "failures": %d}' % errors in annotation["text"]

    @pytest.mark.parametrize(
        "first, other, status",
        [
            ({"ok": 1}, {"ignored": 1}, "OK"),
            ({"ok": 1}, {"rescued": 1}, "RESCUED"),
            ({"rescued": 1}, {"unreachable": 1}, "UNREACHABLE"),
            ({"unreachable": 1}, {"failures": 1}, "FAILED"),
        ],
    )
    def test_mixed_hosts(self, make_callback, open_url, first, other, status):
        stats = mock.Mock(processed={"web1": 1, "web2": 1})
        stats.summarize.side_effect = [first, other]
        make_callback().v2_playbook_on_stats(stats)
        assert "Status: %s" % status in sent_annotations(open_url)[0]["text"]

    def test_send_error_is_reported(self, make_callback, open_url, display):
        open_url.side_effect = Exception("connection refused")
        callback = make_callback(task_failure_annotations=True)

        callback.v2_runner_on_failed(failed_result())

        display.error.assert_called_once_with(
            "Could not submit message to Grafana: connection refused"
        )
