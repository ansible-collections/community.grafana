from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_silence

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    grafana_args,
    json_headers,
    mock_response,
)
from ...common.utils import ModuleTestCase, run_module, set_module_args

SILENCE_ID = "470b7116-8f06-4bb6-9e6c-6258aa92218e"
MATCHERS = [
    {
        "isEqual": True,
        "isRegex": True,
        "name": "environment",
        "value": "test",
    }
]
SILENCE_ARGS = grafana_args(
    url_password="changeme",
    comment="a testcomment",
    created_by="me",
    starts_at="2029-07-29T08:45:45.000Z",
    ends_at="2029-07-29T08:55:45.000Z",
    matchers=MATCHERS,
    state="present",
)


class TestGrafanaSilenceInterface(ModuleTestCase):
    def setup_method(self):
        super().setup_method()
        self.headers = json_headers(password="changeme")

    def build_interface(self, mocker):
        mocker.patch.object(
            grafana_silence.GrafanaSilenceInterface,
            "get_version",
            return_value={"major": 10, "minor": 0, "rev": 0},
        )
        with set_module_args(SILENCE_ARGS):
            module = grafana_silence.setup_module_object()
        return module, grafana_silence.GrafanaSilenceInterface(module)

    def test_create_silence_new_silence(self, mocker):
        mock_fetch_url = mocker.patch.object(grafana_silence, "fetch_url")
        mock_fetch_url.return_value = mock_response({"silenceID": SILENCE_ID})
        mocker.patch.object(
            grafana_silence.GrafanaSilenceInterface,
            "get_silence",
            return_value=mock_response([]),
        )
        module, grafana_iface = self.build_interface(mocker)

        result = grafana_iface.create_silence(
            "a testcomment",
            "me",
            "2029-07-29T08:45:45.000Z",
            "2029-07-29T08:55:45.000Z",
            MATCHERS,
        )

        mock_fetch_url.assert_called_with(
            module,
            GRAFANA_URL + "/api/alertmanager/grafana/api/v2/silences",
            data=json.dumps(
                {
                    "comment": "a testcomment",
                    "createdBy": "me",
                    "startsAt": "2029-07-29T08:45:45.000Z",
                    "endsAt": "2029-07-29T08:55:45.000Z",
                    "matchers": MATCHERS,
                },
                sort_keys=True,
            ),
            headers=self.headers,
            method="POST",
        )
        assert result == {"silenceID": SILENCE_ID}

    def test_delete_silence(self, mocker):
        mock_fetch_url = mocker.patch.object(grafana_silence, "fetch_url")
        mock_fetch_url.return_value = mock_response({"message": "silence deleted"})
        module, grafana_iface = self.build_interface(mocker)

        result = grafana_iface.delete_silence(SILENCE_ID)

        mock_fetch_url.assert_called_with(
            module,
            GRAFANA_URL + "/api/alertmanager/grafana/api/v2/silence/" + SILENCE_ID,
            data=None,
            headers=self.headers,
            method="DELETE",
        )
        assert result == {"message": "silence deleted"}


SILENCES = "/api/alertmanager/grafana/api/v2/silences"
SILENCE = "/api/alertmanager/grafana/api/v2/silence/" + SILENCE_ID
EXISTING_SILENCE = {
    "id": SILENCE_ID,
    "comment": "a testcomment",
    "createdBy": "me",
    "startsAt": "2029-07-29T08:45:45.000Z",
    "endsAt": "2029-07-29T08:55:45.000Z",
    "matchers": MATCHERS,
}
OTHER_SILENCE = dict(EXISTING_SILENCE, id="other", comment="something else")


def build_api(mocker, version="10.4.0", switch_org=True):
    api = FakeGrafana()
    if switch_org:
        api.route("POST", "/api/user/using/1")
    if version:
        api.route("GET", "/api/health", {"version": version})
    mocker.patch.object(grafana_silence, "fetch_url", side_effect=api)
    return api


class TestGrafanaSilenceModule(ModuleTestCase):
    def test_create(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, [OTHER_SILENCE])
        api.route("POST", SILENCES, {"silenceID": SILENCE_ID})
        api.route("GET", SILENCE, EXISTING_SILENCE)

        result = run_module(grafana_silence.main, SILENCE_ARGS)

        assert result["changed"] is True
        assert result["silence"] == EXISTING_SILENCE
        assert api.sent("POST", SILENCES)[0].body == {
            "comment": "a testcomment",
            "createdBy": "me",
            "startsAt": "2029-07-29T08:45:45.000Z",
            "endsAt": "2029-07-29T08:55:45.000Z",
            "matchers": MATCHERS,
        }

    def test_create_on_grafana_8_renames_id(self, mocker):
        api = build_api(mocker, version="8.5.0")
        api.route("GET", SILENCES, [])
        api.route("POST", SILENCES, {"id": SILENCE_ID}, status=202)
        api.route("GET", SILENCE, EXISTING_SILENCE)

        result = run_module(grafana_silence.main, SILENCE_ARGS)

        assert result["changed"] is True
        assert len(api.sent("GET", SILENCE)) == 1

    def test_already_exists(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, [OTHER_SILENCE, EXISTING_SILENCE])

        result = run_module(grafana_silence.main, SILENCE_ARGS)

        assert result["changed"] is False
        assert SILENCE_ID in result["msg"]
        assert api.sent("POST", SILENCES) == []

    def test_delete(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, [EXISTING_SILENCE])
        api.route("DELETE", SILENCE, {"message": "silence deleted"})

        result = run_module(grafana_silence.main, dict(SILENCE_ARGS, state="absent"))

        assert result["changed"] is True
        assert len(api.sent("DELETE", SILENCE)) == 1

    def test_delete_missing(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, [OTHER_SILENCE])

        result = run_module(grafana_silence.main, dict(SILENCE_ARGS, state="absent"))

        assert result["changed"] is False
        assert result["msg"] == "Silence does not exist"

    def test_old_grafana_version(self, mocker):
        build_api(mocker, version="7.5.0")

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"] == "Silences API is available starting with Grafana v8"

    def test_version_missing_from_health(self, mocker):
        api = build_api(mocker, version=None)
        api.route("GET", "/api/health", {"database": "ok"})

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"] == "Failed to retrieve version from '/api/health'"

    def test_skip_version_check(self, mocker):
        api = build_api(mocker, version=None)
        api.route("GET", SILENCES, [EXISTING_SILENCE])

        run_module(grafana_silence.main, dict(SILENCE_ARGS, skip_version_check=True))

        assert api.sent("GET", "/api/health") == []

    def test_api_key_skips_organization_switch(self, mocker):
        api = build_api(mocker, switch_org=False)
        api.route("GET", SILENCES, [EXISTING_SILENCE])
        module_args = dict(SILENCE_ARGS, grafana_api_key="secret-key")
        del module_args["url_username"]
        del module_args["url_password"]

        run_module(grafana_silence.main, module_args)

        assert api.requests[0].headers["Authorization"] == "Bearer secret-key"
        assert api.sent("POST", "/api/user/using/1") == []

    def test_org_name_is_resolved(self, mocker):
        api = build_api(mocker, switch_org=False)
        api.route("GET", "/api/user/orgs", [{"orgId": 4, "name": "Ops"}])
        api.route("POST", "/api/user/using/4")
        api.route("GET", SILENCES, [EXISTING_SILENCE])

        run_module(grafana_silence.main, dict(SILENCE_ARGS, org_name="Ops"))

        assert len(api.sent("POST", "/api/user/using/4")) == 1

    @pytest.mark.parametrize(
        "status, message",
        [
            pytest.param(401, "Unauthorized to perform action 'GET'", id="401"),
            pytest.param(403, "Permission Denied", id="403"),
            pytest.param(500, "Grafana Silences API answered with HTTP 500", id="500"),
        ],
    )
    def test_http_errors(self, mocker, status, message):
        api = build_api(mocker)
        api.route("GET", SILENCES, {"message": "error"}, status=status)

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"].startswith(message)

    def test_bad_request_returns_response_info(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, [])
        api.route("POST", SILENCES, {"message": "bad matcher"}, status=400)

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"] == {
            "status": 400,
            "body": b'{"message": "bad matcher"}',
        }

    def test_server_error_returns_error_body(self, mocker):
        api = build_api(mocker)
        api.route("GET", SILENCES, {"message": "internal error"}, status=500)

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"] == "Grafana Silences API answered with HTTP 500"
        assert result["body"] == {"message": "internal error"}

    def test_connection_error_returns_underlying_message(self, mocker):
        err = "Request failed: <urlopen error [Errno -2] Name or service not known>"
        api = build_api(mocker)
        api.route("GET", SILENCES, status=-1, info={"msg": err})

        result = run_module(grafana_silence.main, SILENCE_ARGS, expect_success=False)

        assert result["msg"] == "Grafana Silences API answered with HTTP -1"
        assert result["body"] == err
