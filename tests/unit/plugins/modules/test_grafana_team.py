from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_team

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    grafana_args,
    json_headers,
    mock_response,
)
from ...common.utils import ModuleTestCase, run_module, set_module_args

TEAM_ARGS = grafana_args(name="MyTestTeam", email="email@test.com")

TEAM_MEMBERS = [
    {
        "orgId": 1,
        "teamId": 2,
        "userId": 3,
        "email": "user1@email.com",
        "login": "user1",
        "avatarUrl": r"\/avatar\/1b3c32f6386b0185c40d359cdc733a79",
    },
    {
        "orgId": 1,
        "teamId": 2,
        "userId": 2,
        "email": "user2@email.com",
        "login": "user2",
        "avatarUrl": r"\/avatar\/cad3c68da76e45d10269e8ef02f8e73e",
    },
]


def lookup_org_resp():
    return mock_response([{"orgId": 1, "name": "Main Org.", "role": "Admin"}])


def status_after_org_switch(status):
    """fetch_url side effect: switching organization succeeds, every other call returns ``status``."""

    def side_effect(module, full_url, **kwargs):
        if "/api/user/using/" in full_url:
            return mock_response(status=200)
        return mock_response(status=status)

    return side_effect


@pytest.fixture
def mock_fetch_url(mocker):
    return mocker.patch.object(grafana_team, "fetch_url")


@pytest.fixture
def mock_get_version(mocker):
    return mocker.patch.object(
        grafana_team.GrafanaTeamInterface,
        "get_version",
        return_value={"major": 6, "minor": 0, "rev": 0},
    )


class TestGrafanaTeamModule(ModuleTestCase):
    """Run grafana_team.main() and check how it fails."""

    def test_module_setup_fails_without_params(self):
        result = run_module(grafana_team.main, {}, expect_success=False)
        assert result["msg"].startswith("missing required arguments:")
        for arg in ("name", "email", "url"):
            assert arg in result["msg"]

    @pytest.mark.parametrize(
        "module_args, missing",
        [
            pytest.param(
                {"email": "email@test.com", "url": GRAFANA_URL}, "name", id="name"
            ),
            pytest.param(
                {"name": "MyTestTeam", "url": GRAFANA_URL}, "email", id="email"
            ),
            pytest.param(
                {"name": "MyTestTeam", "email": "email@test.com"}, "url", id="url"
            ),
        ],
    )
    def test_module_setup_fails_without_required_arg(self, module_args, missing):
        result = run_module(grafana_team.main, module_args, expect_success=False)
        assert result["msg"] == "missing required arguments: " + missing

    def test_module_setup_fails_with_mutually_exclusive_auth_methods(self):
        module_args = {
            "name": "MyTestTeam",
            "email": "email@test.com",
            "url": GRAFANA_URL,
            "grafana_user": "admin",
            "grafana_api_key": "random_api_key",
        }
        result = run_module(grafana_team.main, module_args, expect_success=False)
        assert (
            result["msg"]
            == "parameters are mutually exclusive: url_username|grafana_api_key"
        )

    def test_module_fails_with_low_grafana_version(
        self, mock_fetch_url, mock_get_version
    ):
        mock_fetch_url.return_value = mock_response(status=200)
        mock_get_version.return_value = {"major": 4, "minor": 6, "rev": 0}

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)
        assert result["msg"] == "Teams API is available starting Grafana v5"

    def test_module_failure_with_unauthorized_resp(
        self, mock_fetch_url, mock_get_version
    ):
        mock_fetch_url.side_effect = status_after_org_switch(401)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)
        assert result["msg"].startswith("Unauthorized to perform action")

    def test_module_failure_with_permission_denied_resp(
        self, mock_fetch_url, mock_get_version
    ):
        mock_fetch_url.side_effect = status_after_org_switch(403)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)
        assert result["msg"].startswith("Permission Denied")

    def test_module_failure_with_lookup_org_resp(
        self, mock_fetch_url, mock_get_version
    ):
        mock_fetch_url.return_value = lookup_org_resp()

        result = run_module(
            grafana_team.main,
            dict(TEAM_ARGS, org_name="Other Org."),
            expect_success=False,
        )
        assert result["msg"].startswith(
            "Current user isn't member of organization: Other Org."
        )

    def test_module_failure_with_cant_switch_org_resp(
        self, mock_fetch_url, mock_get_version
    ):
        mock_fetch_url.return_value = mock_response(status=500)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)
        assert result["msg"].startswith("Unable to switch to organization")


class TestGrafanaTeamInterface(ModuleTestCase):
    """Call GrafanaTeamInterface methods directly.

    The interface switches organization when it is created, so each method
    makes the second fetch_url call.
    """

    @pytest.fixture(autouse=True)
    def setup_interface(self, mock_fetch_url, mock_get_version):
        self.mock_fetch_url = mock_fetch_url
        self.headers = json_headers()

    def build_interface(self, state="present"):
        with set_module_args(dict(TEAM_ARGS, state=state)):
            self.module = grafana_team.setup_module_object()
        return grafana_team.GrafanaTeamInterface(self.module)

    def assert_last_call(self, path, method, data=None):
        assert self.mock_fetch_url.call_count == 2
        self.mock_fetch_url.assert_called_with(
            self.module,
            GRAFANA_URL + path,
            data=data,
            headers=self.headers,
            method=method,
        )

    def test_lookup_org_resp(self):
        self.mock_fetch_url.return_value = lookup_org_resp()
        grafana_iface = self.build_interface()

        res = grafana_iface.organization_by_name("Main Org.")

        self.assert_last_call("/api/user/orgs", "GET")
        assert res == 1

    def test_get_team_method_with_existing_team(self):
        self.mock_fetch_url.return_value = mock_response(
            {
                "totalCount": 1,
                "teams": [{"name": "MyTestTeam", "email": "email@test.com"}],
            }
        )
        grafana_iface = self.build_interface()

        res = grafana_iface.get_team("MyTestTeam")

        self.assert_last_call("/api/teams/search?name=MyTestTeam", "GET")
        assert res == {"email": "email@test.com", "name": "MyTestTeam"}

    def test_get_team_method_with_non_existing_team(self):
        self.mock_fetch_url.return_value = mock_response({"totalCount": 0, "teams": []})
        grafana_iface = self.build_interface()

        res = grafana_iface.get_team("MyTestTeam")

        self.assert_last_call("/api/teams/search?name=MyTestTeam", "GET")
        assert res is None

    def test_create_team_method(self):
        self.mock_fetch_url.return_value = mock_response(
            {"message": "Team created", "teamId": 2}
        )
        grafana_iface = self.build_interface()

        res = grafana_iface.create_team("MyTestTeam", "email@test.com")

        self.assert_last_call(
            "/api/teams",
            "POST",
            data=json.dumps(
                {"email": "email@test.com", "name": "MyTestTeam"}, sort_keys=True
            ),
        )
        assert res == {"message": "Team created", "teamId": 2}

    def test_update_team_method(self):
        self.mock_fetch_url.return_value = mock_response({"message": "Team updated"})
        grafana_iface = self.build_interface()

        res = grafana_iface.update_team(2, "MyTestTeam", "email@test.com")

        self.assert_last_call(
            "/api/teams/2",
            "PUT",
            data=json.dumps(
                {"email": "email@test.com", "name": "MyTestTeam"}, sort_keys=True
            ),
        )
        assert res == {"message": "Team updated"}

    def test_delete_team_method(self):
        self.mock_fetch_url.return_value = mock_response({"message": "Team deleted"})
        grafana_iface = self.build_interface(state="absent")

        res = grafana_iface.delete_team(2)

        self.assert_last_call("/api/teams/2", "DELETE")
        assert res == {"message": "Team deleted"}

    @pytest.mark.parametrize(
        "members, expected",
        [
            pytest.param(
                TEAM_MEMBERS, ["user1@email.com", "user2@email.com"], id="members"
            ),
            pytest.param([], [], id="no_members"),
        ],
    )
    def test_get_team_members_method(self, members, expected):
        self.mock_fetch_url.return_value = mock_response(members)
        grafana_iface = self.build_interface()

        res = grafana_iface.get_team_members(2)

        self.assert_last_call("/api/teams/2/members", "GET")
        assert res == expected

    def test_add_team_member_method(self, mocker):
        self.mock_fetch_url.return_value = mock_response(
            {"message": "Member added to Team"}
        )
        mocker.patch.object(
            grafana_team.GrafanaTeamInterface, "get_user_id_from_mail", return_value=42
        )
        grafana_iface = self.build_interface()

        res = grafana_iface.add_team_member(2, "another@test.com")

        self.assert_last_call(
            "/api/teams/2/members", "POST", data=json.dumps({"userId": 42})
        )
        assert res is None

    def test_delete_team_member_method(self, mocker):
        self.mock_fetch_url.return_value = mock_response(
            {"message": "Team Member removed"}
        )
        mocker.patch.object(
            grafana_team.GrafanaTeamInterface, "get_user_id_from_mail", return_value=42
        )
        grafana_iface = self.build_interface()

        res = grafana_iface.delete_team_member(2, "another@test.com")

        self.assert_last_call("/api/teams/2/members/42", "DELETE")
        assert res is None


def test_diff_members_function():
    res = grafana_team.diff_members(
        ["foo@example.com", "bar@example.com"],
        ["bar@example.com", "random@example.com"],
    )
    assert res == {"to_del": ["random@example.com"], "to_add": ["foo@example.com"]}


SEARCH = "/api/teams/search?name=MyTestTeam"
TEAM = {"id": 2, "name": "MyTestTeam", "email": "email@test.com"}
NO_TEAM = {"totalCount": 0, "teams": []}
ONE_TEAM = {"totalCount": 1, "teams": [TEAM]}
MEMBERS = "/api/teams/2/members"


def lookup_path(email):
    return "/api/users/lookup?loginOrEmail=" + email.replace("@", "%40")


def members_resp(*emails):
    return [{"email": email} for email in emails]


@pytest.fixture
def api(mocker):
    api = FakeGrafana()
    api.route("POST", "/api/user/using/1")
    api.route("GET", "/api/health", {"version": "11.0.0"})
    mocker.patch.object(grafana_team, "fetch_url", side_effect=api)
    return api


class TestGrafanaTeamWorkflow(ModuleTestCase):
    """Run grafana_team.main() against a fake Grafana API."""

    def test_create(self, api):
        api.route("GET", SEARCH, NO_TEAM)
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("POST", "/api/teams", {"message": "Team created", "teamId": 2})
        api.route("GET", MEMBERS, [])

        result = run_module(grafana_team.main, TEAM_ARGS)

        assert result["changed"] is True
        assert result["team"] == dict(TEAM, members=[])
        assert api.sent("POST", "/api/teams")[0].body == {
            "email": "email@test.com",
            "name": "MyTestTeam",
        }

    def test_unchanged(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, members_resp("a@test.com"))

        result = run_module(grafana_team.main, TEAM_ARGS)

        assert result["changed"] is False
        assert result["team"]["members"] == ["a@test.com"]

    def test_email_updated(self, api):
        new_team = dict(TEAM, email="new@test.com")
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", SEARCH, {"totalCount": 1, "teams": [new_team]})
        api.route("PUT", "/api/teams/2", {"message": "Team updated"})
        api.route("GET", MEMBERS, members_resp("a@test.com"))

        result = run_module(grafana_team.main, dict(TEAM_ARGS, email="new@test.com"))

        assert result["changed"] is True
        assert result["team"] == dict(new_team, members=["a@test.com"])
        assert api.sent("PUT", "/api/teams/2")[0].body == {
            "email": "new@test.com",
            "name": "MyTestTeam",
        }

    def test_members_added_without_enforce(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, members_resp("b@test.com", "c@test.com"))
        api.route("GET", lookup_path("a@test.com"), {"id": 10})
        api.route("POST", MEMBERS)

        result = run_module(
            grafana_team.main, dict(TEAM_ARGS, members=["a@test.com", "b@test.com"])
        )

        assert result["changed"] is True
        assert api.sent("POST", MEMBERS)[0].body == {"userId": 10}
        assert not [r for r in api.requests if r.method == "DELETE"]

    def test_members_enforced(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, members_resp("b@test.com", "c@test.com"))
        api.route("GET", lookup_path("a@test.com"), {"id": 10})
        api.route("GET", lookup_path("c@test.com"), {"id": 11})
        api.route("POST", MEMBERS)
        api.route("DELETE", MEMBERS + "/11")

        result = run_module(
            grafana_team.main,
            dict(TEAM_ARGS, members=["a@test.com", "b@test.com"], enforce_members=True),
        )

        assert result["changed"] is True
        assert len(api.sent("DELETE", MEMBERS + "/11")) == 1

    def test_members_already_match(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, members_resp("a@test.com"))

        result = run_module(
            grafana_team.main,
            dict(TEAM_ARGS, members=["a@test.com"], enforce_members=True),
        )

        assert result["changed"] is False

    def test_unknown_member(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, [])
        api.route("GET", lookup_path("ghost@test.com"), status=404)

        result = run_module(
            grafana_team.main,
            dict(TEAM_ARGS, members=["ghost@test.com"]),
            expect_success=False,
        )

        assert result["msg"] == "User 'ghost@test.com' does not exists"

    def test_delete(self, api):
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("DELETE", "/api/teams/2", {"message": "Team deleted"})

        result = run_module(grafana_team.main, dict(TEAM_ARGS, state="absent"))

        assert result["changed"] is True
        assert result["message"] == "Team deleted"

    def test_delete_missing(self, api):
        api.route("GET", SEARCH, NO_TEAM)

        result = run_module(grafana_team.main, dict(TEAM_ARGS, state="absent"))

        assert result["changed"] is False
        assert result["message"] == "No team found"

    def test_several_teams_found(self, api):
        api.route("GET", SEARCH, {"totalCount": 2, "teams": [TEAM, TEAM]})

        with pytest.raises(AssertionError, match="Expected 1 team, got 2"):
            run_module(grafana_team.main, TEAM_ARGS)

    @pytest.mark.parametrize(
        "status, message",
        [
            pytest.param(409, "Team name is taken", id="409"),
            pytest.param(500, "Grafana Teams API answered with HTTP 500", id="500"),
        ],
    )
    def test_create_errors(self, api, status, message):
        api.route("GET", SEARCH, NO_TEAM)
        api.route("POST", "/api/teams", {"message": "error"}, status=status)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)

        assert result["msg"] == message

    def test_version_missing_from_health(self, mocker):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/health", {"database": "ok"})
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)

        assert result["msg"] == "Failed to retrieve version from '/api/health'"

    def test_skip_version_check(self, mocker):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, [])
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

        run_module(grafana_team.main, dict(TEAM_ARGS, skip_version_check=True))

        assert api.sent("GET", "/api/health") == []

    def test_api_key_skips_organization_switch(self, mocker):
        api = FakeGrafana()
        api.route("GET", "/api/health", {"version": "11.0.0"})
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, [])
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)
        module_args = {
            "url": GRAFANA_URL,
            "grafana_api_key": "secret-key",
            "name": "MyTestTeam",
            "email": "email@test.com",
        }

        run_module(grafana_team.main, module_args)

        assert api.requests[0].headers["Authorization"] == "Bearer secret-key"
        assert api.sent("POST", "/api/user/using/1") == []

    def test_org_name_is_resolved(self, mocker):
        api = FakeGrafana()
        api.route("GET", "/api/user/orgs", [{"orgId": 4, "name": "Ops"}])
        api.route("POST", "/api/user/using/4")
        api.route("GET", "/api/health", {"version": "11.0.0"})
        api.route("GET", SEARCH, ONE_TEAM)
        api.route("GET", MEMBERS, [])
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

        run_module(grafana_team.main, dict(TEAM_ARGS, org_name="Ops"))

        assert len(api.sent("POST", "/api/user/using/4")) == 1

    def test_server_error_returns_error_body(self, mocker):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/health", {"version": "11.0.0"})
        api.route("GET", SEARCH, {"message": "internal error"}, status=500)
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)

        assert result["msg"] == "Grafana Teams API answered with HTTP 500"
        assert result["body"] == {"message": "internal error"}

    def test_connection_error_returns_underlying_message(self, mocker):
        err = "Request failed: <urlopen error [Errno -2] Name or service not known>"
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", "/api/health", {"version": "11.0.0"})
        api.route("GET", SEARCH, status=-1, info={"msg": err})
        mocker.patch.object(grafana_team, "fetch_url", side_effect=api)

        result = run_module(grafana_team.main, TEAM_ARGS, expect_success=False)

        assert result["msg"] == "Grafana Teams API answered with HTTP -1"
        assert result["body"] == err
