from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils import _rest_module
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._client import (
    GrafanaAPIError,
    GrafanaNotFoundError,
)

from ...common.grafana_mocks import FakeGrafana, auth_header, grafana_args
from ...common.utils import AnsibleFailJson, fail_json


class FakeModule:
    """The parts of AnsibleModule that GrafanaRestModule uses."""

    def __init__(self, params):
        self.params = params

    def fail_json(self, **kwargs):
        fail_json(**kwargs)


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


class TestHandleApiErrors:
    def test_no_error(self):
        module = FakeModule({})

        with handle_api_errors(module):
            pass

    @pytest.mark.parametrize("error_class", [GrafanaAPIError, GrafanaNotFoundError])
    def test_api_error_fails_module(self, error_class):
        module = FakeModule({})

        with pytest.raises(AnsibleFailJson) as exc:
            with handle_api_errors(module):
                raise error_class(
                    "boom", method="GET", url="https://x", status=500, body="secret"
                )

        assert exc.value.args[0] == {
            "msg": "boom",
            "method": "GET",
            "url": "https://x",
            "status": 500,
            "failed": True,
        }

    def test_other_errors_pass_through(self):
        with pytest.raises(KeyError):
            with handle_api_errors(FakeModule({})):
                raise KeyError("x")


class TestGrafanaRestModule:
    def test_basic_auth_switches_to_org_id(self, mocker):
        client = mocker.patch.object(_rest_module, "GrafanaClient")
        module = FakeModule(grafana_args(org_id=3, client_cert="/c", client_key="/k"))

        rest = GrafanaRestModule(module)

        assert rest.module is module
        assert rest.params is module.params
        assert rest.org_id == 3
        assert rest.client is client.return_value
        client.assert_called_once_with(
            url="https://grafana.example.com",
            api_key=None,
            username="admin",
            password="admin",
            validate_certs=True,
            use_proxy=True,
            client_cert="/c",
            client_key="/k",
        )
        client.return_value.switch_active_organization.assert_called_once_with(3)

    def test_api_key_skips_org_switch(self, mocker):
        client = mocker.patch.object(_rest_module, "GrafanaClient")
        params = {
            "url": "https://grafana.example.com",
            "grafana_api_key": "token",
            "org_id": 3,
            "validate_certs": False,
            "use_proxy": False,
        }

        rest = GrafanaRestModule(FakeModule(params))

        assert rest.org_id is None
        assert client.call_args.kwargs["api_key"] == "token"
        assert client.call_args.kwargs["validate_certs"] is False
        assert client.call_args.kwargs["use_proxy"] is False
        client.return_value.switch_active_organization.assert_not_called()

    def test_no_org(self, mocker):
        client = mocker.patch.object(_rest_module, "GrafanaClient")

        rest = GrafanaRestModule(FakeModule(grafana_args()))

        assert rest.org_id is None
        client.return_value.switch_active_organization.assert_not_called()

    def test_org_name_is_resolved(self, api):
        api.route("GET", "/api/user/orgs", [{"orgId": 5, "name": "Team"}])

        rest = GrafanaRestModule(FakeModule(grafana_args(org_id=1, org_name="Team")))

        assert rest.org_id == 5
        assert rest.client._request.headers["X-Grafana-Org-Id"] == 5
        assert api.sent("GET", "/api/user/orgs")[0].headers["Authorization"] == (
            auth_header()
        )

    def test_unknown_org_name_fails(self, api):
        api.route("GET", "/api/user/orgs", [{"orgId": 5, "name": "Team"}])

        with pytest.raises(AnsibleFailJson) as exc:
            GrafanaRestModule(FakeModule(grafana_args(org_name="Other")))

        assert exc.value.args[0]["msg"] == (
            "Unable to find an organization with the name Other"
        )

    def test_timeout_is_passed_to_the_client(self, mocker):
        client = mocker.patch.object(_rest_module, "GrafanaClient")

        GrafanaRestModule(FakeModule(grafana_args(timeout=1)))

        assert client.call_args.kwargs["timeout"] == 1

    @pytest.mark.parametrize("timeout", [0, -5])
    def test_timeout_below_one_fails(self, mocker, timeout):
        client = mocker.patch.object(_rest_module, "GrafanaClient")

        with pytest.raises(AnsibleFailJson) as exc:
            GrafanaRestModule(FakeModule(grafana_args(timeout=timeout)))

        assert exc.value.args[0]["msg"] == (
            "timeout must be at least 1 second, not %d" % timeout
        )
        client.assert_not_called()

    def test_org_lookup_error_is_raised(self, api):
        api.route("GET", "/api/user/orgs", status=401)

        with pytest.raises(GrafanaAPIError) as exc:
            GrafanaRestModule(FakeModule(grafana_args(org_name="Team")))

        assert exc.value.status == 401
