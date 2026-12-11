from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_organization

from ...common.grafana_mocks import FakeGrafana, grafana_args, json_headers
from ...common.utils import ModuleTestCase, run_module

ORG = {"id": 2, "name": "Team Org", "address": {}}


def org_args(**params):
    params.setdefault("name", "Team Org")
    return grafana_args(**params)


@pytest.fixture
def api(mocker):
    api = FakeGrafana()
    mocker.patch.object(grafana_organization, "fetch_url", side_effect=api)
    return api


class TestGrafanaOrganizationModule(ModuleTestCase):
    def test_fails_without_name(self):
        result = run_module(
            grafana_organization.main, grafana_args(), expect_success=False
        )
        assert result["msg"] == "missing required arguments: name"

    def test_does_not_accept_api_key(self):
        result = run_module(
            grafana_organization.main,
            org_args(grafana_api_key="secret"),
            expect_success=False,
        )
        assert "grafana_api_key" in result["msg"]

    def test_create_organization(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", status=404)
        api.route("GET", "/api/orgs/name/Team%20Org", ORG)
        api.route("POST", "/api/orgs", {"orgId": 2, "message": "Organization created"})

        result = run_module(grafana_organization.main, org_args())

        assert result["changed"] is True
        assert result["msg"] == "Organization Team Org created."
        assert result["org"] == ORG
        create = api.sent("POST", "/api/orgs")[0]
        assert create.body == {"name": "Team Org"}
        assert create.headers == json_headers()

    def test_organization_already_exists(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", ORG)

        result = run_module(grafana_organization.main, org_args())

        assert result["changed"] is False
        assert result["msg"] == "Organization Team Org already created."
        assert result["org"] == ORG
        assert api.calls() == [("GET", "/api/orgs/name/Team%20Org")]

    def test_delete_organization(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", ORG)
        api.route("DELETE", "/api/orgs/2", {"message": "Organization deleted"})

        result = run_module(grafana_organization.main, org_args(state="absent"))

        assert result["changed"] is True
        assert result["msg"] == "Organization deleted"

    def test_delete_missing_organization(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", status=404)

        result = run_module(grafana_organization.main, org_args(state="absent"))

        assert result == {"changed": False, "msg": "No org found, nothing to do"}

    def test_fails_when_permission_denied(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", status=403)

        result = run_module(grafana_organization.main, org_args(), expect_success=False)

        assert result["msg"] == "Permission Denied"

    def test_fails_when_unauthorized(self, api):
        api.route("GET", "/api/orgs/name/Team%20Org", status=401)

        result = run_module(grafana_organization.main, org_args(), expect_success=False)

        assert result["msg"].startswith(
            "Unauthorized to perform action 'GET' on "
            "'https://grafana.example.com/api/orgs/name/Team%20Org' header:"
        )

    def test_fails_on_server_error_with_body(self, api):
        api.route(
            "GET",
            "/api/orgs/name/Team%20Org",
            {"message": "database is locked"},
            status=500,
        )

        result = run_module(grafana_organization.main, org_args(), expect_success=False)

        assert result["msg"] == "Grafana Org API answered with HTTP 500"
        assert result["body"] == {"message": "database is locked"}

    def test_fails_when_grafana_is_unreachable(self, mocker):
        mocker.patch.object(
            grafana_organization,
            "fetch_url",
            return_value=(
                None,
                {
                    "status": -1,
                    "msg": "Connection refused",
                    "url": "https://grafana.example.com/api/orgs/name/Team%20Org",
                },
            ),
        )

        result = run_module(grafana_organization.main, org_args(), expect_success=False)

        assert result["msg"] == "Cannot connect to API Grafana Connection refused"
        assert result["status"] == -1
        assert result["url"] == "https://grafana.example.com/api/orgs/name/Team%20Org"
