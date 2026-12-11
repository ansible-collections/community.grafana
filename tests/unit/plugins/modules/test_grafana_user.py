from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json
from unittest.mock import call

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_user

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    grafana_args,
    json_headers,
    mock_response,
)
from ...common.utils import (
    AnsibleFailJson,
    ModuleTestCase,
    run_module,
    set_module_args,
)

CREATED_USER = {
    "id": 2,
    "email": "robin@gotham.com",
    "name": "Robin",
    "login": "adrobinmin",
    "theme": "light",
    "orgId": 1,
    "isGrafanaAdmin": False,
    "isDisabled": False,
    "isExternal": False,
    "authLabels": None,
    "updatedAt": "2019-09-25T14:44:37+01:00",
    "createdAt": "2019-09-25T14:44:37+01:00",
}


class TestGrafanaUserInterface(ModuleTestCase):
    def setup_method(self):
        super().setup_method()
        self.headers = json_headers(password="changeme")

    def build_interface(self, **params):
        with set_module_args(grafana_args(url_password="changeme", **params)):
            module = grafana_user.setup_module_object()
        return module, grafana_user.GrafanaUserInterface(module)

    def test_create_user_existing_user(self, mocker):
        mock_fetch_url = mocker.patch.object(grafana_user, "fetch_url")
        mock_fetch_url.return_value = mock_response(
            {"message": "failed to create user"}, status=500
        )
        module, grafana_iface = self.build_interface(
            name="Joker",
            email="joker@gotham.com",
            login="joker",
            password="oups",
            state="present",
        )

        with pytest.raises(AnsibleFailJson):
            grafana_iface.create_user("Joker", "joker@gotham.com", "joker", "oups")

        mock_fetch_url.assert_called_once_with(
            module,
            GRAFANA_URL + "/api/admin/users",
            data=json.dumps(
                {
                    "name": "Joker",
                    "email": "joker@gotham.com",
                    "login": "joker",
                    "password": "oups",
                },
                sort_keys=True,
            ),
            headers=self.headers,
            method="POST",
        )

    def test_create_user_new_user(self, mocker):
        mock_fetch_url = mocker.patch.object(grafana_user, "fetch_url")
        mock_fetch_url.return_value = mock_response(CREATED_USER)
        module, grafana_iface = self.build_interface(
            name="Robin",
            email="robin@gotham.com",
            login="robin",
            password="oups",
            state="present",
        )

        result = grafana_iface.create_user("Robin", "robin@gotham.com", "robin", "oups")

        mock_fetch_url.assert_has_calls(
            [
                # create the user
                call(
                    module,
                    GRAFANA_URL + "/api/admin/users",
                    data=json.dumps(
                        {
                            "name": "Robin",
                            "email": "robin@gotham.com",
                            "login": "robin",
                            "password": "oups",
                        },
                        sort_keys=True,
                    ),
                    headers=self.headers,
                    method="POST",
                ),
                # look the created user up
                call(
                    module,
                    GRAFANA_URL + "/api/users/lookup?loginOrEmail=robin",
                    data=None,
                    headers=self.headers,
                    method="GET",
                ),
            ],
            any_order=False,
        )
        assert result == CREATED_USER

    def test_delete_user(self, mocker):
        mock_fetch_url = mocker.patch.object(grafana_user, "fetch_url")
        mock_fetch_url.return_value = mock_response({"message": "User deleted"})
        module, grafana_iface = self.build_interface(login="batman", state="absent")

        result = grafana_iface.delete_user(42)

        mock_fetch_url.assert_called_once_with(
            module,
            GRAFANA_URL + "/api/admin/users/42",
            data=None,
            headers=self.headers,
            method="DELETE",
        )
        assert result == {"message": "User deleted"}


LOOKUP = "/api/users/lookup?loginOrEmail=robin"
USER = {
    "id": 2,
    "email": "robin@gotham.com",
    "name": "Robin",
    "login": "robin",
    "isGrafanaAdmin": False,
}
USER_ARGS = grafana_args(
    name="Robin", email="robin@gotham.com", login="robin", password="pw"
)


@pytest.fixture
def api(mocker):
    api = FakeGrafana()
    mocker.patch.object(grafana_user, "fetch_url", side_effect=api)
    return api


class TestGrafanaUserModule(ModuleTestCase):
    def test_create(self, api):
        api.route("GET", LOOKUP, status=404)
        api.route("GET", LOOKUP, USER)
        api.route("POST", "/api/admin/users", {"id": 2, "message": "User created"})

        result = run_module(grafana_user.main, USER_ARGS)

        assert result["changed"] is True
        assert result["user"] == USER
        assert api.sent("POST", "/api/admin/users")[0].body == {
            "name": "Robin",
            "email": "robin@gotham.com",
            "login": "robin",
            "password": "pw",
        }
        assert ("PUT", "/api/users/2") not in api.calls()

    def test_create_admin(self, api):
        api.route("GET", LOOKUP, status=404)
        api.route("GET", LOOKUP, USER)
        api.route("GET", LOOKUP, dict(USER, isGrafanaAdmin=True))
        api.route("POST", "/api/admin/users")
        api.route("PUT", "/api/admin/users/2/permissions")
        api.route("PUT", "/api/users/2")

        result = run_module(grafana_user.main, dict(USER_ARGS, is_admin=True))

        assert result["changed"] is True
        assert result["user"]["isGrafanaAdmin"] is True
        assert api.sent("PUT", "/api/admin/users/2/permissions")[0].body == {
            "isGrafanaAdmin": True
        }

    def test_unchanged(self, api):
        api.route("GET", LOOKUP, USER)

        result = run_module(grafana_user.main, USER_ARGS)

        assert result["changed"] is False
        assert api.calls() == [("GET", LOOKUP)]

    def test_update_details(self, api):
        api.route("GET", LOOKUP, dict(USER, email="old@gotham.com"))
        api.route("GET", LOOKUP, USER)
        api.route("PUT", "/api/users/2")

        result = run_module(grafana_user.main, USER_ARGS)

        assert result["changed"] is True
        assert api.sent("PUT", "/api/users/2")[0].body == {
            "email": "robin@gotham.com",
            "name": "Robin",
            "login": "robin",
        }
        assert api.sent("PUT", "/api/admin/users/2/permissions") == []

    def test_delete(self, api):
        api.route("GET", LOOKUP, USER)
        api.route("DELETE", "/api/admin/users/2", {"message": "User deleted"})

        result = run_module(
            grafana_user.main, grafana_args(login="robin", state="absent")
        )

        assert result["changed"] is True
        assert result["message"] == "User deleted"

    def test_delete_missing(self, api):
        api.route("GET", LOOKUP, status=404)

        result = run_module(
            grafana_user.main, grafana_args(login="robin", state="absent")
        )

        assert result["changed"] is False
        assert result["message"] == "No user found, nothing to do"

    def test_create_without_password(self, api):
        api.route("GET", LOOKUP, status=404)
        module_args = dict(USER_ARGS)
        del module_args["password"]

        result = run_module(grafana_user.main, module_args, expect_success=False)

        assert result["msg"] == "missing required arguments: password"
        assert api.sent("POST", "/api/admin/users") == []

    def test_present_requires_name_and_email(self, api):
        result = run_module(
            grafana_user.main, grafana_args(login="robin"), expect_success=False
        )
        assert "name" in result["msg"]
        assert "email" in result["msg"]

    def test_server_error_includes_body(self, api):
        api.route("GET", LOOKUP, status=404)
        api.route(
            "POST", "/api/admin/users", {"message": "failed to create user"}, status=500
        )

        result = run_module(grafana_user.main, USER_ARGS, expect_success=False)

        assert result["msg"] == "Grafana Users API answered with HTTP 500"
        assert result["body"] == {"message": "failed to create user"}

    @pytest.mark.parametrize(
        "status, message",
        [
            pytest.param(401, "Unauthorized to perform action 'GET'", id="401"),
            pytest.param(403, "Permission Denied", id="403"),
        ],
    )
    def test_http_errors(self, api, status, message):
        api.route("GET", LOOKUP, status=status)

        result = run_module(grafana_user.main, USER_ARGS, expect_success=False)

        assert result["msg"].startswith(message)


@pytest.mark.parametrize(
    "target, is_admin, expected",
    [
        pytest.param(USER, False, False, id="same"),
        pytest.param(USER, True, True, id="admin_changed"),
        pytest.param(dict(USER, name="Dick"), False, True, id="name_changed"),
    ],
)
def test_is_user_update_required(target, is_admin, expected):
    assert (
        grafana_user.is_user_update_required(
            target, "robin@gotham.com", "Robin", "robin", is_admin
        )
        is expected
    )
