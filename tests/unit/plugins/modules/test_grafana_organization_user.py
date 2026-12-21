from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import (
    grafana_organization_user,
)

from ...common.grafana_mocks import FakeGrafana, grafana_args, json_headers
from ...common.utils import ModuleTestCase, run_module

USERS_PATH = "/api/orgs/1/users"

ADMIN = {
    "orgId": 1,
    "userId": 1,
    "login": "admin",
    "email": "admin@localhost",
    "role": "Admin",
}
JOHN = {
    "orgId": 1,
    "userId": 3,
    "login": "john",
    "email": "john@example.com",
    "role": "Viewer",
}


def user_args(**params):
    params.setdefault("login", "john")
    return grafana_args(**params)


@pytest.fixture
def api(mocker):
    api = FakeGrafana()
    mocker.patch.object(grafana_organization_user, "fetch_url", side_effect=api)
    return api


class TestGrafanaOrganizationUserModule(ModuleTestCase):
    def test_fails_without_login(self):
        result = run_module(
            grafana_organization_user.main, grafana_args(), expect_success=False
        )
        assert result["msg"] == "missing required arguments: login"

    def test_org_id_and_org_name_are_mutually_exclusive(self):
        result = run_module(
            grafana_organization_user.main,
            user_args(org_id=2, org_name="Main Org."),
            expect_success=False,
        )
        assert result["msg"] == "parameters are mutually exclusive: org_id|org_name"

    def test_add_user(self, api):
        api.route("POST", USERS_PATH, {"message": "User added to organization"})
        api.route("GET", USERS_PATH, [ADMIN, JOHN])

        result = run_module(grafana_organization_user.main, user_args())

        assert result["changed"] is True
        assert result["state"] == "present"
        assert result["user"] == JOHN
        add = api.sent("POST", USERS_PATH)[0]
        assert add.body == {"loginOrEmail": "john", "role": "Viewer"}
        assert add.headers == json_headers()

    def test_add_user_by_email(self, api):
        api.route("POST", USERS_PATH)
        api.route("GET", USERS_PATH, [ADMIN, JOHN])

        result = run_module(
            grafana_organization_user.main, user_args(login="john@example.com")
        )

        assert result["user"] == JOHN

    def test_user_already_member_with_same_role(self, api):
        api.route("POST", USERS_PATH, status=409)
        api.route("GET", USERS_PATH, [ADMIN, JOHN])

        result = run_module(grafana_organization_user.main, user_args())

        assert result == {"changed": False, "failed": False}
        assert not api.sent("PATCH", USERS_PATH + "/3")

    def test_update_user_role(self, api):
        api.route("POST", USERS_PATH, status=409)
        api.route("GET", USERS_PATH, [ADMIN, JOHN])
        api.route("GET", USERS_PATH, [ADMIN, dict(JOHN, role="Editor")])
        api.route("PATCH", USERS_PATH + "/3")

        result = run_module(grafana_organization_user.main, user_args(role="editor"))

        assert result["changed"] is True
        assert result["user"]["role"] == "Editor"
        assert api.sent("PATCH", USERS_PATH + "/3")[0].body == {"role": "Editor"}

    def test_update_user_role_fails(self, api):
        api.route("POST", USERS_PATH, status=409)
        api.route("GET", USERS_PATH, [ADMIN, JOHN])
        api.route("PATCH", USERS_PATH + "/3", status=500)

        result = run_module(
            grafana_organization_user.main,
            user_args(role="admin"),
            expect_success=False,
        )

        assert result["msg"].startswith("Unable to update organization user")

    def test_conflict_without_matching_user(self, api):
        api.route("POST", USERS_PATH, status=409)
        api.route("GET", USERS_PATH, [ADMIN])

        result = run_module(
            grafana_organization_user.main,
            user_args(),
            expect_success=False,
        )

        assert result["msg"] == (
            "Unable to update organization user: user is already a member but is missing from the organization's user list"
        )

    def test_add_user_fails(self, api):
        api.route("POST", USERS_PATH, {"message": "User not found"}, status=404)

        result = run_module(
            grafana_organization_user.main,
            user_args(),
            expect_success=False,
        )

        assert result["msg"].startswith("Unable to add user to organization")

    def test_list_users_fails(self, api):
        api.route("POST", USERS_PATH)
        api.route("GET", USERS_PATH, status=403)

        result = run_module(
            grafana_organization_user.main,
            user_args(),
            expect_success=False,
        )

        assert result["msg"].startswith("Unable to retrieve organization users")

    def test_remove_user(self, api):
        api.route("GET", USERS_PATH, [ADMIN, JOHN])
        api.route("DELETE", USERS_PATH + "/3")

        result = run_module(grafana_organization_user.main, user_args(state="absent"))

        assert result == {"changed": True, "failed": False, "state": "absent"}

    def test_remove_missing_user(self, api):
        api.route("GET", USERS_PATH, [ADMIN])

        result = run_module(grafana_organization_user.main, user_args(state="absent"))

        assert result == {"changed": False, "failed": False}
        assert not api.sent("DELETE", USERS_PATH + "/3")

    def test_remove_user_fails(self, api):
        api.route("GET", USERS_PATH, [ADMIN, JOHN])
        api.route("DELETE", USERS_PATH + "/3", status=500)

        result = run_module(
            grafana_organization_user.main,
            user_args(state="absent"),
            expect_success=False,
        )

        assert result["msg"].startswith("Unable to delete organization user")

    def test_organization_by_name(self, api):
        api.route("GET", "/api/orgs/name/TeamOrg", {"id": 4, "name": "TeamOrg"})
        api.route("POST", "/api/orgs/4/users")
        api.route("GET", "/api/orgs/4/users", [dict(JOHN, orgId=4)])

        result = run_module(
            grafana_organization_user.main, user_args(org_name="TeamOrg")
        )

        assert result["changed"] is True
        assert result["user"]["orgId"] == 4

    def test_organization_by_name_not_found(self, api):
        api.route("GET", "/api/orgs/name/TeamOrg", status=404)

        result = run_module(
            grafana_organization_user.main,
            user_args(org_name="TeamOrg"),
            expect_success=False,
        )

        assert result["msg"].startswith("Unable to retrieve organization")
