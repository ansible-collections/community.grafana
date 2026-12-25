from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import (
    grafana_contact_point,
)

from ...common.grafana_mocks import FakeGrafana, grafana_args, json_headers
from ...common.utils import ModuleTestCase, run_module

CP_PATH = "/api/v1/provisioning/contact-points"

EMAIL_CP = {
    "uid": "email",
    "name": "E-Mail",
    "type": "email",
    "disableResolveMessage": False,
    "settings": {"addresses": "a@example.com;b@example.com", "singleEmail": False},
}
OTHER_CP = {
    "uid": "other",
    "name": "Other",
    "type": "webhook",
    "disableResolveMessage": False,
    "settings": {"url": "https://hooks.example.com"},
}

WEBHOOK_CP = {
    "uid": "webhook",
    "name": "Webhook",
    "type": "webhook",
    "disableResolveMessage": False,
    "settings": {"url": "[REDACTED]"},
}


def email_args(**params):
    args = {
        "uid": "email",
        "name": "E-Mail",
        "type": "email",
        "email_addresses": ["a@example.com", "b@example.com"],
    }
    args.update(params)
    return grafana_args(**args)


def webhook_args(**params):
    args = {
        "uid": "webhook",
        "name": "Webhook",
        "type": "webhook",
        "webhook_url": "https://hooks.example.com",
    }
    args.update(params)
    return grafana_args(**args)


def fake_grafana(*contact_points):
    """Grafana with the organization switch routed.

    Each argument is the list of contact points one GET returns, in order.
    """
    api = FakeGrafana()
    api.route("POST", "/api/user/using/1")
    for cps in contact_points:
        api.route("GET", CP_PATH, cps)
    return api


@pytest.fixture
def patch_fetch_url(mocker):
    def _patch(api):
        return mocker.patch.object(grafana_contact_point, "fetch_url", side_effect=api)

    return _patch


class TestGrafanaContactPointArguments(ModuleTestCase):
    def test_fails_without_uid(self):
        result = run_module(
            grafana_contact_point.main, grafana_args(), expect_success=False
        )
        assert result["msg"] == "missing required arguments: uid"

    def test_present_requires_name_and_type(self):
        result = run_module(
            grafana_contact_point.main, grafana_args(uid="email"), expect_success=False
        )
        assert (
            result["msg"]
            == "state is present but all of the following are missing: name, type"
        )

    def test_type_requires_its_settings(self):
        result = run_module(
            grafana_contact_point.main,
            grafana_args(uid="slack", name="Slack", type="slack", slack_token="x"),
            expect_success=False,
        )
        assert result["msg"] == (
            "type is slack but all of the following are missing: "
            "slack_recipient, slack_url"
        )


class TestGrafanaContactPointModule(ModuleTestCase):
    def test_create_contact_point(self, patch_fetch_url):
        api = fake_grafana([OTHER_CP])
        api.route("POST", CP_PATH, EMAIL_CP, status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args())

        assert result["changed"] is True
        assert result["state"] == "present"
        assert result["contact_point"] == EMAIL_CP
        create = api.sent("POST", CP_PATH)[0]
        assert create.body == {
            "uid": "email",
            "name": "E-Mail",
            "type": "email",
            "disableResolveMessage": False,
            "settings": {"addresses": "a@example.com;b@example.com"},
        }
        assert create.headers == dict(
            json_headers(), **{"X-Disable-Provenance": "true"}
        )

    def test_create_contact_point_fails(self, patch_fetch_url):
        api = fake_grafana([])
        api.route("POST", CP_PATH, {"message": "bad request"}, status=400)
        patch_fetch_url(api)

        with pytest.raises(
            grafana_contact_point.GrafanaAPIException,
            match="Unable to create contact point",
        ):
            run_module(grafana_contact_point.main, email_args())

    def test_update_unchanged(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP], [EMAIL_CP])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args())

        assert result["changed"] is False
        assert result["contact_point"] == EMAIL_CP
        assert "diff" not in result
        assert (
            "X-Disable-Provenance" not in api.sent("PUT", CP_PATH + "/email")[0].headers
        )

    def test_update_without_provisioning(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP], [EMAIL_CP])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args(provisioning=False))

        assert result["changed"] is False
        put = api.sent("PUT", CP_PATH + "/email")[0]
        assert put.headers["X-Disable-Provenance"] == "true"

    def test_update_changed(self, patch_fetch_url):
        updated = dict(EMAIL_CP, name="Mail")
        api = fake_grafana([EMAIL_CP], [updated])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args(name="Mail"))

        assert result["changed"] is True
        assert result["contact_point"] == updated
        assert result["diff"] == {"before": EMAIL_CP, "after": updated}
        assert api.sent("PUT", CP_PATH + "/email")[0].body["name"] == "Mail"

    def test_update_provisioned_contact_point(self, patch_fetch_url):
        provisioned = dict(EMAIL_CP, provenance="api")
        api = fake_grafana([provisioned], [provisioned])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args())

        put = api.sent("PUT", CP_PATH + "/email")[0]
        assert "X-Disable-Provenance" not in put.headers
        # provenance is ignored on both sides of the comparison.
        assert result["changed"] is False
        assert result["contact_point"] == EMAIL_CP
        assert "diff" not in result

    def test_update_provisioned_contact_point_changed(self, patch_fetch_url):
        provisioned = dict(EMAIL_CP, provenance="api")
        updated = dict(provisioned, name="Mail")
        api = fake_grafana([provisioned], [updated])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(grafana_contact_point.main, email_args(name="Mail"))

        assert result["changed"] is True
        assert result["contact_point"] == dict(EMAIL_CP, name="Mail")
        assert result["diff"] == {
            "before": provisioned,
            "after": dict(EMAIL_CP, name="Mail"),
        }

    def test_update_keeps_existing_secrets(self, patch_fetch_url):
        api = fake_grafana([WEBHOOK_CP], [WEBHOOK_CP])
        api.route("PUT", CP_PATH + "/webhook", status=202)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main,
            webhook_args(
                webhook_url="https://new.example.com",
                webhook_password="pw",
                enforce_secure_data=False,
            ),
        )

        settings = api.sent("PUT", CP_PATH + "/webhook")[0].body["settings"]
        # The url is already set, so Grafana keeps it; the password is new.
        assert settings == {"url": "[REDACTED]", "password": "pw"}
        assert result["changed"] is False
        assert "diff" not in result

    def test_update_sends_secrets_by_default(self, patch_fetch_url):
        api = fake_grafana([WEBHOOK_CP], [WEBHOOK_CP])
        api.route("PUT", CP_PATH + "/webhook", status=202)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main,
            webhook_args(webhook_url="https://new.example.com"),
        )

        settings = api.sent("PUT", CP_PATH + "/webhook")[0].body["settings"]
        assert settings == {"url": "https://new.example.com"}
        assert result["changed"] is True
        assert result["diff"] == {"before": WEBHOOK_CP, "after": WEBHOOK_CP}

    def test_update_enforce_secure_data_without_secrets(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP], [EMAIL_CP])
        api.route("PUT", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main, email_args(enforce_secure_data=True)
        )

        assert result["changed"] is False

    def test_cannot_disable_provisioning(self, patch_fetch_url):
        patch_fetch_url(fake_grafana([dict(EMAIL_CP, provenance="api")]))

        result = run_module(
            grafana_contact_point.main,
            email_args(provisioning=False),
            expect_success=False,
        )

        assert result["msg"] == (
            "Unable to update contact point 'email': provisioning cannot be "
            "disabled if it's already enabled"
        )

    def test_update_fails(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP])
        api.route("PUT", CP_PATH + "/email", status=500)
        patch_fetch_url(api)

        with pytest.raises(
            grafana_contact_point.GrafanaAPIException,
            match="Unable to update contact point 'email'",
        ):
            run_module(grafana_contact_point.main, email_args())

    def test_delete_contact_point(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP])
        api.route("DELETE", CP_PATH + "/email", status=202)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main, grafana_args(uid="email", state="absent")
        )

        assert result == {
            "changed": True,
            "failed": False,
            "contact_point": EMAIL_CP,
            "state": "absent",
        }

    def test_delete_contact_point_already_gone(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP])
        api.route("DELETE", CP_PATH + "/email", status=404)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main, grafana_args(uid="email", state="absent")
        )

        assert result == {"changed": False, "failed": False, "state": "absent"}

    def test_delete_contact_point_fails(self, patch_fetch_url):
        api = fake_grafana([EMAIL_CP])
        api.route("DELETE", CP_PATH + "/email", status=500)
        patch_fetch_url(api)

        with pytest.raises(
            grafana_contact_point.GrafanaAPIException,
            match="Unable to delete contact point 'email'",
        ):
            run_module(
                grafana_contact_point.main, grafana_args(uid="email", state="absent")
            )

    def test_delete_missing_contact_point(self, patch_fetch_url):
        api = fake_grafana([OTHER_CP])
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main, grafana_args(uid="email", state="absent")
        )

        assert result == {"changed": False, "failed": False, "state": "absent"}
        assert api.calls() == [("POST", "/api/user/using/1"), ("GET", CP_PATH)]

    def test_api_key_skips_organization_switch(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("GET", CP_PATH, [])
        patch_fetch_url(api)
        module_args = {
            "url": "https://grafana.example.com",
            "grafana_api_key": "secret",
            "uid": "email",
            "state": "absent",
        }

        result = run_module(grafana_contact_point.main, module_args)

        assert result["changed"] is False
        assert api.requests[0].headers["Authorization"] == "Bearer secret"

    def test_switches_to_organization_by_name(self, patch_fetch_url):
        api = FakeGrafana()
        api.route(
            "GET",
            "/api/user/orgs",
            [{"orgId": 1, "name": "Main Org."}, {"orgId": 4, "name": "Team Org"}],
        )
        api.route("POST", "/api/user/using/4")
        api.route("GET", CP_PATH, [])
        patch_fetch_url(api)

        run_module(
            grafana_contact_point.main,
            grafana_args(uid="email", state="absent", org_name="Team Org"),
        )

        assert ("POST", "/api/user/using/4") in api.calls()

    def test_organization_switch_fails(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1", status=401)
        patch_fetch_url(api)

        with pytest.raises(
            grafana_contact_point.GrafanaAPIException,
            match="Unable to switch to organization '1'",
        ):
            run_module(grafana_contact_point.main, email_args())

    def test_fails_when_api_is_missing(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", CP_PATH, status=404)
        patch_fetch_url(api)

        result = run_module(
            grafana_contact_point.main, email_args(), expect_success=False
        )

        assert result["msg"] == (
            "Unable to get contact point: API endpoint not found - please check "
            "your Grafana version"
        )

    def test_fails_to_list_contact_points(self, patch_fetch_url):
        api = FakeGrafana()
        api.route("POST", "/api/user/using/1")
        api.route("GET", CP_PATH, status=500)
        patch_fetch_url(api)

        with pytest.raises(
            grafana_contact_point.GrafanaAPIException,
            match="Unable to get contact point 'email'",
        ):
            run_module(grafana_contact_point.main, email_args())


class TestGrafanaContactPointPayload(ModuleTestCase):
    """Check the settings each type sends to Grafana."""

    @pytest.mark.parametrize(
        "module_params, expected_type, expected_settings",
        [
            pytest.param(
                {
                    "type": "alertmanager",
                    "alertmanager_url": "https://am.example.com",
                    "alertmanager_username": "user",
                    "alertmanager_password": "pass",
                },
                "prometheus-alertmanager",
                {
                    "url": "https://am.example.com",
                    "basicAuthUser": "user",
                    "basicAuthPassword": "pass",
                },
                id="alertmanager",
            ),
            pytest.param(
                {
                    "type": "dingding",
                    "dingding_url": "https://ding.example.com",
                    "dingding_message_type": "action_card",
                },
                "dingding",
                {"url": "https://ding.example.com", "msgType": "actionCard"},
                id="dingding",
            ),
            pytest.param(
                {
                    "type": "discord",
                    "discord_url": "https://discord.example.com",
                    "discord_use_username": True,
                },
                "discord",
                {
                    "url": "https://discord.example.com",
                    "use_discord_username": True,
                },
                id="discord",
            ),
            pytest.param(
                {
                    "type": "email",
                    "email_addresses": ["a@example.com"],
                    "email_single": True,
                    "email_subject": "Alert",
                },
                "email",
                {"addresses": "a@example.com", "singleEmail": True, "subject": "Alert"},
                id="email",
            ),
            pytest.param(
                {
                    "type": "kafka",
                    "kafka_rest_proxy_url": "https://kafka.example.com",
                    "kafka_topic": "alerts",
                },
                "kafka",
                {
                    "apiVersion": "v2",
                    "kafkaRestProxy": "https://kafka.example.com",
                    "kafkaTopic": "alerts",
                },
                id="kafka",
            ),
            pytest.param(
                {
                    "type": "pushover",
                    "pushover_api_token": "token",
                    "pushover_user_key": "key",
                    "pushover_devices": ["phone", "tablet"],
                },
                "pushover",
                {
                    "apiToken": "token",
                    "userKey": "key",
                    "device": "phone;tablet",
                    "uploadImage": True,
                },
                id="pushover",
            ),
            pytest.param(
                {
                    "type": "pushover",
                    "pushover_api_token": "token",
                    "pushover_user_key": "key",
                    "pushover_priority": 1,
                },
                "pushover",
                {
                    "apiToken": "token",
                    "userKey": "key",
                    "priority": "1",
                    "uploadImage": True,
                },
                id="pushover-priority",
            ),
            pytest.param(
                {
                    "type": "slack",
                    "slack_recipient": "#alerts",
                    "slack_token": "token",
                    "slack_url": "https://slack.example.com",
                    "slack_mention_users": ["alice", "bob"],
                    "slack_mention_groups": ["ops"],
                },
                "slack",
                {
                    "recipient": "#alerts",
                    "token": "token",
                    "url": "https://slack.example.com",
                    "mentionUsers": "alice,bob",
                    "mentionGroups": "ops",
                },
                id="slack",
            ),
            pytest.param(
                {
                    "type": "webhook",
                    "webhook_url": "https://hooks.example.com",
                    "webhook_http_method": "PUT",
                    "webhook_max_alerts": 0,
                },
                "webhook",
                # Falsy values are not sent.
                {"url": "https://hooks.example.com", "httpMethod": "PUT"},
                id="webhook",
            ),
        ],
    )
    def test_settings(
        self, patch_fetch_url, module_params, expected_type, expected_settings
    ):
        api = fake_grafana([])
        api.route("POST", CP_PATH, status=202)
        patch_fetch_url(api)
        module_params = dict(module_params, uid="cp", name="Contact point")

        run_module(grafana_contact_point.main, grafana_args(**module_params))

        body = api.sent("POST", CP_PATH)[0].body
        assert body["type"] == expected_type
        assert body["settings"] == expected_settings

    def test_disable_resolve_message(self, patch_fetch_url):
        api = fake_grafana([])
        api.route("POST", CP_PATH, status=202)
        patch_fetch_url(api)

        run_module(grafana_contact_point.main, email_args(disable_resolve_message=True))

        assert api.sent("POST", CP_PATH)[0].body["disableResolveMessage"] is True
