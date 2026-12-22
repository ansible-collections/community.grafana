from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    SENSITIVE_VALUE,
)
from ansible_collections.community.grafana.plugins.module_utils.models._datasource import (
    Datasource,
)
from ansible_collections.community.grafana.plugins.modules import grafana_datasource
from ansible_collections.community.grafana.plugins.modules.grafana_datasource import (
    DatasourceModule,
)

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    auth_header,
    grafana_args,
)
from ...common.utils import ModuleTestCase, run_module, set_module_args

DS_NAME = "prometheus ds"
DS_UID = "abc123"
NAME_PATH = "/api/datasources/name/prometheus%20ds"
UID_PATH = "/api/datasources/uid/abc123"
DS_ARGS = grafana_args(
    name=DS_NAME, ds_type="prometheus", ds_url="https://prometheus.example.com"
)


def current_datasource(**overrides):
    """What Grafana returns for a datasource created from DS_ARGS."""
    ds = {
        "id": 7,
        "uid": DS_UID,
        "orgId": 1,
        "name": DS_NAME,
        "type": "prometheus",
        "typeLogoUrl": "public/app/plugins/datasource/prometheus/img/logo.svg",
        "access": "proxy",
        "url": "https://prometheus.example.com",
        "user": "",
        "database": "",
        "basicAuth": False,
        "basicAuthUser": "",
        "withCredentials": False,
        "isDefault": False,
        "jsonData": {},
        "secureJsonFields": {},
        "version": 3,
        "readOnly": False,
    }
    ds.update(overrides)
    return ds


def datasource_module(module_args, datasource=None):
    """A DatasourceModule built without API calls, for testing payloads."""
    with set_module_args(module_args):
        module = grafana_datasource.setup_module_object()
    dm = DatasourceModule.__new__(DatasourceModule)
    dm.module = module
    dm.params = module.params
    dm.existing_ds = Datasource(datasource) if datasource else None
    return dm


def desired(module_args, datasource=None):
    return datasource_module(module_args, datasource)._resolve_desired().to_dict()


@pytest.fixture
def api(mocker):
    return FakeGrafana().patch_client(mocker)


class TestCreate(ModuleTestCase):
    def test_create(self, api):
        api.route("GET", NAME_PATH, status=404)
        api.route("POST", "/api/datasources", {"datasource": {"uid": DS_UID}})
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds created"
        assert result["datasource"]["id"] == 7
        assert result["diff"]["before"] is None
        assert result["diff"]["after"]["url"] == "https://prometheus.example.com"
        assert api.calls() == [
            ("GET", NAME_PATH),
            ("POST", "/api/datasources"),
            ("GET", UID_PATH),
        ]
        assert api.sent("POST", "/api/datasources")[0].body == {
            "name": DS_NAME,
            "type": "prometheus",
            "access": "proxy",
            "url": "https://prometheus.example.com",
            "database": "",
            "user": "",
            "withCredentials": False,
            "isDefault": False,
            "jsonData": {
                "tlsAuth": False,
                "tlsAuthWithCACert": False,
                "tlsSkipVerify": False,
            },
            "secureJsonData": {},
        }

    def test_create_with_uid(self, api):
        api.route("GET", UID_PATH, status=404)
        api.route("GET", NAME_PATH, status=404)
        api.route("POST", "/api/datasources", {"datasource": {"uid": DS_UID}})
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(grafana_datasource.main, dict(DS_ARGS, uid=DS_UID))

        assert result["changed"] is True
        assert api.sent("POST", "/api/datasources")[0].body["uid"] == DS_UID

    def test_create_as_default_updates_after_create(self, api):
        api.route("GET", NAME_PATH, status=404)
        api.route("POST", "/api/datasources", {"datasource": {"uid": DS_UID}})
        api.route("GET", UID_PATH, current_datasource(isDefault=False))
        api.route("GET", UID_PATH, current_datasource(isDefault=True))
        api.route("PUT", UID_PATH)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, is_default=True))

        assert result["changed"] is True
        assert result["datasource"]["isDefault"] is True
        put = api.sent("PUT", UID_PATH)[0].body
        assert put["isDefault"] is True
        assert put["uid"] == DS_UID
        assert put["version"] == 3

    def test_first_datasource_is_not_left_as_default(self, api):
        # Grafana makes the first datasource of an organization the default.
        api.route("GET", NAME_PATH, status=404)
        api.route("POST", "/api/datasources", {"datasource": {"uid": DS_UID}})
        api.route("GET", UID_PATH, current_datasource(isDefault=True))
        api.route("GET", UID_PATH, current_datasource(isDefault=False))
        api.route("PUT", UID_PATH)

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["datasource"]["isDefault"] is False
        assert api.sent("PUT", UID_PATH)[0].body["isDefault"] is False

    def test_removed_after_create_fails(self, api):
        api.route("GET", NAME_PATH, status=404)
        api.route("POST", "/api/datasources", {"datasource": {"uid": DS_UID}})
        api.route("GET", UID_PATH, status=404)

        result = run_module(
            grafana_datasource.main,
            dict(DS_ARGS, secure_json_data={"pw": "hunter2"}),
            expect_success=False,
        )

        assert result["msg"] == (
            "Datasource prometheus ds was saved, but it was removed before it "
            "could be read back."
        )
        assert result["uid"] == DS_UID
        assert result["datasource"]["secureJsonData"] == {"pw": SENSITIVE_VALUE}

    def test_create_check_mode(self, api):
        api.route("GET", NAME_PATH, status=404)

        result = run_module(
            grafana_datasource.main,
            dict(DS_ARGS, _ansible_check_mode=True, secure_json_data={"pw": "x"}),
        )

        assert result["changed"] is True
        assert result["datasource"]["name"] == DS_NAME
        assert result["datasource"]["secureJsonData"] == {"pw": SENSITIVE_VALUE}
        assert result["diff"]["after"]["secureJsonFields"] == ["pw"]
        assert api.calls() == [("GET", NAME_PATH)]

    def test_uid_not_found_without_name_fails(self, api):
        api.route("GET", UID_PATH, status=404)
        args = grafana_args(uid=DS_UID, ds_type="prometheus")

        result = run_module(grafana_datasource.main, args, expect_success=False)

        assert result["msg"] == (
            "Could not find a datasource with the UID abc123, so the name option "
            "must be provided to create a new datasource."
        )


class TestUpdate(ModuleTestCase):
    def test_unchanged(self, api):
        api.route("GET", NAME_PATH, current_datasource())

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is False
        assert result["msg"] == "Datasource prometheus ds unchanged"
        assert "diff" not in result
        assert result["datasource"]["id"] == 7
        assert api.calls() == [("GET", NAME_PATH)]

    def test_found_by_uid(self, api):
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(grafana_datasource.main, dict(DS_ARGS, uid=DS_UID))

        assert result["changed"] is False
        assert api.calls() == [("GET", UID_PATH)]

    def test_update(self, api):
        api.route("GET", NAME_PATH, current_datasource(url="https://old.example.com"))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, current_datasource(version=4))

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds updated"
        assert result["diff"]["before"]["url"] == "https://old.example.com"
        assert result["diff"]["after"]["url"] == "https://prometheus.example.com"
        assert result["datasource"]["version"] == 4
        put = api.sent("PUT", UID_PATH)[0].body
        assert put["url"] == "https://prometheus.example.com"
        assert put["version"] == 3
        assert put["uid"] == DS_UID
        assert "secureJsonData" not in put
        # Read only fields are not sent back.
        for field in ("id", "orgId", "typeLogoUrl", "readOnly", "secureJsonFields"):
            assert field not in put

    def test_rename_by_uid(self, api):
        api.route("GET", UID_PATH, current_datasource(name="old name"))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(grafana_datasource.main, dict(DS_ARGS, uid=DS_UID))

        assert result["changed"] is True
        assert result["diff"]["before"]["name"] == "old name"
        assert result["datasource"]["name"] == DS_NAME
        assert api.sent("PUT", UID_PATH)[0].body["name"] == DS_NAME

    def test_update_by_uid_without_name(self, api):
        api.route("GET", UID_PATH, current_datasource())
        args = grafana_args(uid=DS_UID, ds_type="prometheus")

        result = run_module(grafana_datasource.main, args)

        # Neither the name nor the url is set, so both keep their value.
        assert result["changed"] is False
        assert result["datasource"]["name"] == DS_NAME

    def test_removed_after_update_fails(self, api):
        api.route("GET", NAME_PATH, current_datasource(url="https://old.example.com"))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, status=404)

        result = run_module(grafana_datasource.main, DS_ARGS, expect_success=False)

        assert "was saved, but it was removed" in result["msg"]
        assert result["uid"] == DS_UID
        assert result["datasource"]["url"] == "https://prometheus.example.com"

    def test_update_conflict_fails(self, api):
        api.route("GET", NAME_PATH, current_datasource(url="https://old.example.com"))
        api.route(
            "PUT",
            UID_PATH,
            {"message": "Datasource has already been updated by someone else"},
            status=409,
        )

        result = run_module(grafana_datasource.main, DS_ARGS, expect_success=False)

        assert result["status"] == 409
        assert "already been updated by someone else" in result["msg"]

    def test_update_check_mode(self, api):
        api.route("GET", NAME_PATH, current_datasource(url="https://old.example.com"))

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, _ansible_check_mode=True)
        )

        assert result["changed"] is True
        assert result["datasource"]["url"] == "https://prometheus.example.com"
        assert result["datasource"]["id"] == 7
        assert api.calls() == [("GET", NAME_PATH)]

    def test_json_data_is_merged(self, api):
        api.route("GET", NAME_PATH, current_datasource(jsonData={"httpMethod": "GET"}))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, json_data={"timeInterval": "30s"})
        )

        assert result["changed"] is True
        assert api.sent("PUT", UID_PATH)[0].body["jsonData"] == {
            "httpMethod": "GET",
            "timeInterval": "30s",
        }

    def test_json_data_already_set(self, api):
        api.route(
            "GET",
            NAME_PATH,
            current_datasource(jsonData={"httpMethod": "GET", "timeInterval": "30s"}),
        )

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, json_data={"timeInterval": "30s"})
        )

        assert result["changed"] is False

    def test_secret_already_set_is_not_sent(self, api):
        api.route("GET", NAME_PATH, current_datasource(secureJsonFields={"pw": True}))

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, secure_json_data={"pw": "x"})
        )

        assert result["changed"] is False

    def test_new_secret_is_sent(self, api):
        api.route("GET", NAME_PATH, current_datasource(secureJsonFields={"pw": True}))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(
            grafana_datasource.main,
            dict(DS_ARGS, secure_json_data={"pw": "x", "token": "y"}),
        )

        assert result["changed"] is True
        assert api.sent("PUT", UID_PATH)[0].body["secureJsonData"] == {"token": "y"}
        assert result["diff"]["before"]["secureJsonFields"] == ["pw"]
        assert result["diff"]["after"]["secureJsonFields"] == ["pw", "token"]

    def test_enforce_secure_data(self, api):
        api.route("GET", NAME_PATH, current_datasource(secureJsonFields={"pw": True}))
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, current_datasource())

        result = run_module(
            grafana_datasource.main,
            dict(DS_ARGS, secure_json_data={"pw": "x"}, enforce_secure_data=True),
        )

        assert result["changed"] is True
        assert api.sent("PUT", UID_PATH)[0].body["secureJsonData"] == {"pw": "x"}
        assert result["diff"]["before"] == result["diff"]["after"]
        assert "'x'" not in str(result)

    def test_renamed_type_is_kept_on_update(self, api):
        existing = current_datasource(
            type="grafana-postgresql-datasource", url="https://old.example.com"
        )
        api.route("GET", NAME_PATH, existing)
        api.route("PUT", UID_PATH)
        api.route("GET", UID_PATH, existing)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, ds_type="postgres"))

        assert result["changed"] is True
        assert api.sent("PUT", UID_PATH)[0].body["type"] == (
            "grafana-postgresql-datasource"
        )

    def test_renamed_type_unchanged(self, api):
        api.route(
            "GET", NAME_PATH, current_datasource(type="grafana-postgresql-datasource")
        )

        result = run_module(grafana_datasource.main, dict(DS_ARGS, ds_type="postgres"))

        assert result["changed"] is False

    def test_uid_cannot_change(self, api):
        api.route("GET", UID_PATH.replace(DS_UID, "other"), status=404)
        api.route("GET", NAME_PATH, current_datasource(password="plain"))

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, uid="other"), expect_success=False
        )

        assert result["msg"].startswith(
            "Datasource prometheus ds has the uid abc123, not other."
        )
        assert result["datasource"]["password"] == SENSITIVE_VALUE

    def test_returned_datasource_is_sanitized(self, api):
        api.route(
            "GET",
            NAME_PATH,
            current_datasource(
                basicAuthPassword="plain", jsonData={"apiToken": "plain"}
            ),
        )

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, json_data={"apiToken": "plain"})
        )

        assert result["changed"] is False
        assert result["datasource"]["basicAuthPassword"] == SENSITIVE_VALUE
        assert result["datasource"]["jsonData"]["apiToken"] == SENSITIVE_VALUE


class TestDelete(ModuleTestCase):
    def test_delete(self, api):
        api.route("GET", NAME_PATH, current_datasource())
        api.route("DELETE", UID_PATH)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, state="absent"))

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds deleted."
        assert result["datasource"] is None
        assert result["diff"]["before"]["uid"] == DS_UID
        assert result["diff"]["after"] is None
        assert len(api.sent("DELETE", UID_PATH)) == 1

    def test_delete_by_uid(self, api):
        api.route("GET", UID_PATH, current_datasource())
        api.route("DELETE", UID_PATH)

        result = run_module(
            grafana_datasource.main, grafana_args(uid=DS_UID, state="absent")
        )

        assert result["changed"] is True

    def test_delete_check_mode(self, api):
        api.route("GET", NAME_PATH, current_datasource())

        result = run_module(
            grafana_datasource.main,
            dict(DS_ARGS, state="absent", _ansible_check_mode=True),
        )

        assert result["changed"] is True
        assert api.sent("DELETE", UID_PATH) == []

    def test_delete_missing(self, api):
        api.route("GET", NAME_PATH, status=404)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, state="absent"))

        assert result["changed"] is False
        assert result["datasource"] is None
        assert result["msg"] == "Datasource prometheus ds does not exist."

    def test_delete_fails(self, api):
        api.route("GET", NAME_PATH, current_datasource())
        api.route("DELETE", UID_PATH, {"message": "read-only"}, status=403)

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, state="absent"), expect_success=False
        )

        assert result["status"] == 403
        assert result["method"] == "DELETE"

    def test_uid_not_found_does_not_delete_by_name(self, api):
        api.route("GET", UID_PATH, status=404)
        api.route("GET", NAME_PATH, current_datasource(uid="other"))

        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, uid=DS_UID, state="absent")
        )

        assert result["changed"] is False
        assert result["msg"] == "Datasource with uid abc123 does not exist."
        assert api.sent("DELETE", "/api/datasources/uid/other") == []


class TestConnection(ModuleTestCase):
    def test_basic_auth_and_org_header(self, api):
        api.route("GET", NAME_PATH, current_datasource())

        run_module(grafana_datasource.main, dict(DS_ARGS, org_id=2))

        headers = api.requests[0].headers
        assert headers["Authorization"] == auth_header()
        assert headers["X-Grafana-Org-Id"] == 2

    def test_api_key(self, api):
        api.route("GET", NAME_PATH, current_datasource())
        args = {
            "url": GRAFANA_URL,
            "grafana_api_key": "token",
            "name": DS_NAME,
            "ds_type": "prometheus",
            "ds_url": "https://prometheus.example.com",
        }

        run_module(grafana_datasource.main, args)

        headers = api.requests[0].headers
        assert headers["Authorization"] == "Bearer token"
        assert "X-Grafana-Org-Id" not in headers

    def test_org_name(self, api):
        api.route("GET", "/api/user/orgs", [{"orgId": 4, "name": "Team"}])
        api.route("GET", NAME_PATH, current_datasource())

        run_module(grafana_datasource.main, dict(DS_ARGS, org_name="Team"))

        assert api.requests[1].headers["X-Grafana-Org-Id"] == 4

    def test_api_error(self, api):
        api.route("GET", NAME_PATH, {"message": "database is locked"}, status=500)

        result = run_module(grafana_datasource.main, DS_ARGS, expect_success=False)

        assert result["msg"] == (
            "Grafana API answered with HTTP 500 for GET %s%s: database is locked"
            % (GRAFANA_URL, NAME_PATH)
        )
        assert result["status"] == 500
        assert result["method"] == "GET"

    def test_timeout_below_one_fails(self, api):
        result = run_module(
            grafana_datasource.main, dict(DS_ARGS, timeout=0), expect_success=False
        )

        assert result["msg"] == "timeout must be at least 1 second, not 0"

    @pytest.mark.parametrize(
        "args, message",
        [
            pytest.param(
                grafana_args(name=DS_NAME), "state is present but all of the", id="type"
            ),
            pytest.param(
                grafana_args(ds_type="prometheus"), "one of the following", id="name"
            ),
            pytest.param(
                dict(DS_ARGS, tls_client_cert="cert"),
                "parameters are required together: tls_client_cert, tls_client_key",
                id="tls-key",
            ),
            pytest.param(
                dict(DS_ARGS, tls_ca_cert="ca", tls_skip_verify=True),
                "mutually exclusive: tls_ca_cert|tls_skip_verify",
                id="tls-ca-and-skip",
            ),
        ],
    )
    def test_invalid_options(self, args, message):
        result = run_module(grafana_datasource.main, args, expect_success=False)

        assert message in result["msg"]


class TestDesiredState:
    def test_only_set_fields(self):
        result = desired(DS_ARGS, datasource=current_datasource())

        assert result == {
            "name": DS_NAME,
            "type": "prometheus",
            "access": "proxy",
            "url": "https://prometheus.example.com",
            "database": "",
            "user": "",
            "withCredentials": False,
            "isDefault": False,
            "jsonData": {},
            "secureJsonData": {},
        }

    def test_all_fields(self):
        args = dict(
            DS_ARGS,
            uid="u",
            access="direct",
            database="db",
            user="reader",
            basic_auth=True,
            basic_auth_user="ba",
            with_credentials=True,
            is_default=True,
            json_data={"a": 1},
            secure_json_data={"b": "2"},
        )

        result = desired(args, datasource=current_datasource())

        assert result == {
            "name": DS_NAME,
            "uid": "u",
            "type": "prometheus",
            "access": "direct",
            "url": "https://prometheus.example.com",
            "database": "db",
            "user": "reader",
            "basicAuth": True,
            "basicAuthUser": "ba",
            "withCredentials": True,
            "isDefault": True,
            "jsonData": {"a": 1},
            "secureJsonData": {"b": "2"},
        }

    def test_deprecated_aliases(self):
        args = dict(
            DS_ARGS,
            additional_json_data={"a": 1},
            additional_secure_json_data={"b": "2"},
        )

        result = desired(args, datasource=current_datasource())

        assert result["jsonData"] == {"a": 1}
        assert result["secureJsonData"] == {"b": "2"}

    def test_json_data_overrides_deprecated_options(self):
        args = dict(
            DS_ARGS,
            time_interval="10s",
            json_data={"timeInterval": "5s"},
            password="old",
            secure_json_data={"password": "new"},
        )

        result = desired(args, datasource=current_datasource())

        assert result["jsonData"]["timeInterval"] == "5s"
        assert result["secureJsonData"] == {"password": "new"}


class TestDeprecatedOptions:
    """Options deprecated in 3.1.0, turned into payload values."""

    TLS_OFF = {"tlsAuth": False, "tlsAuthWithCACert": False, "tlsSkipVerify": False}

    def test_no_defaults_for_existing_datasource(self):
        result = desired(
            dict(DS_ARGS, ds_type="elasticsearch"), datasource=current_datasource()
        )

        assert result["jsonData"] == {}

    def test_defaults_when_any_option_is_set(self):
        result = desired(
            dict(DS_ARGS, ds_type="elasticsearch", interval="Daily"),
            datasource=current_datasource(),
        )

        assert result["jsonData"] == dict(
            self.TLS_OFF,
            timeField="@timestamp",
            maxConcurrentShardRequests=256,
            interval="Daily",
            esVersion="7.10.0",
        )

    def test_time_interval(self):
        result = desired(dict(DS_ARGS, time_interval="15s"))

        assert result["jsonData"] == dict(self.TLS_OFF, timeInterval="15s")

    def test_time_interval_ignored_for_other_types(self):
        result = desired(dict(DS_ARGS, ds_type="loki", time_interval="15s"))

        assert result["jsonData"] == self.TLS_OFF

    def test_password(self):
        result = desired(dict(DS_ARGS, password="pw"))

        assert result["secureJsonData"] == {"password": "pw"}
        assert "basicAuth" not in result

    def test_basic_auth_password_turns_on_basic_auth(self):
        result = desired(dict(DS_ARGS, basic_auth_user="u", basic_auth_password="pw"))

        assert result["basicAuth"] is True
        assert result["secureJsonData"] == {"basicAuthPassword": "pw"}

    def test_basic_auth_option_wins(self):
        result = desired(
            dict(
                DS_ARGS, basic_auth_user="u", basic_auth_password="pw", basic_auth=False
            )
        )

        assert result["basicAuth"] is False

    def test_basic_auth_password_without_user(self):
        result = desired(dict(DS_ARGS, basic_auth_password="pw"))

        assert "basicAuth" not in result
        assert result["secureJsonData"] == {"basicAuthPassword": "pw"}

    def test_tls_client_auth(self):
        result = desired(
            dict(
                DS_ARGS,
                tls_client_cert="cert",
                tls_client_key="key",
                tls_servername="grafana.local",
                tls_ca_cert="ca",
            )
        )

        assert result["jsonData"] == {
            "tlsAuth": True,
            "tlsAuthWithCACert": True,
            "tlsSkipVerify": False,
            "serverName": "grafana.local",
        }
        assert result["secureJsonData"] == {
            "tlsClientCert": "cert",
            "tlsClientKey": "key",
            "tlsCACert": "ca",
        }

    def test_tls_skip_verify(self):
        result = desired(dict(DS_ARGS, tls_skip_verify=True))

        assert result["jsonData"] == dict(self.TLS_OFF, tlsSkipVerify=True)

    @pytest.mark.parametrize(
        "es_version, expected, has_shard_requests",
        [
            pytest.param("7.7+", "7.7.0", True, id="7.7+"),
            pytest.param("8.0+", "8.0.0", True, id="8.0+"),
            pytest.param("8.15.1", "8.15.1", True, id="semver"),
            pytest.param("56", 56, True, id="int-56"),
            pytest.param("5", 5, False, id="int-below-56"),
        ],
    )
    def test_elasticsearch(self, es_version, expected, has_shard_requests):
        result = desired(dict(DS_ARGS, ds_type="elasticsearch", es_version=es_version))

        assert result["jsonData"]["esVersion"] == expected
        assert ("maxConcurrentShardRequests" in result["jsonData"]) is (
            has_shard_requests
        )
        assert "interval" not in result["jsonData"]

    @pytest.mark.parametrize(
        "resolution, expected",
        [("second", 1), ("millisecond", 2)],
    )
    def test_opentsdb(self, resolution, expected):
        result = desired(dict(DS_ARGS, ds_type="opentsdb", tsdb_resolution=resolution))

        assert result["jsonData"] == dict(
            self.TLS_OFF, tsdbVersion=1, tsdbResolution=expected
        )

    def test_postgres(self):
        result = desired(dict(DS_ARGS, ds_type="postgres"))

        assert result["jsonData"] == dict(self.TLS_OFF, sslmode="disable")

    def test_zabbix(self):
        result = desired(
            dict(
                DS_ARGS,
                ds_type="alexanderzobnin-zabbix-datasource",
                trends=True,
                zabbix_user="z",
                zabbix_password="zp",
            )
        )

        assert result["jsonData"] == dict(
            self.TLS_OFF, trends=True, username="z", password="zp"
        )

    def test_zabbix_trends_off(self):
        # Sent as false, because jsonData is merged into the existing one.
        result = desired(
            dict(DS_ARGS, ds_type="alexanderzobnin-zabbix-datasource", trends=False),
            datasource=current_datasource(jsonData={"trends": True}),
        )

        assert result["jsonData"]["trends"] is False

    def test_zabbix_trends_not_set(self):
        result = desired(
            dict(DS_ARGS, ds_type="alexanderzobnin-zabbix-datasource"),
        )

        assert "trends" not in result["jsonData"]

    def test_alertmanager(self):
        result = desired(
            dict(DS_ARGS, ds_type="alertmanager", alertmanager_implementation="mimir")
        )

        assert result["jsonData"] == dict(
            self.TLS_OFF, implementation="mimir", handleGrafanaManagedAlerts=False
        )

    def test_cloudwatch(self):
        result = desired(
            dict(
                DS_ARGS,
                ds_type="cloudwatch",
                aws_credentials_profile="profile",
                aws_access_key="ak",
                aws_secret_key="sk",
                aws_assume_role_arn="arn:aws:iam::1:role/x",
                aws_custom_metrics_namespaces="ns",
            )
        )

        assert result["database"] == "profile"
        assert result["jsonData"] == dict(
            self.TLS_OFF,
            authType="keys",
            defaultRegion="us-east-1",
            customMetricsNamespaces="ns",
            assumeRoleArn="arn:aws:iam::1:role/x",
        )
        assert result["secureJsonData"] == {"accessKey": "ak", "secretKey": "sk"}

    def test_cloudwatch_database_option_wins(self):
        result = desired(
            dict(
                DS_ARGS,
                ds_type="cloudwatch",
                database="db",
                aws_credentials_profile="profile",
            )
        )

        assert result["database"] == "db"
        assert result["secureJsonData"] == {}

    def test_azure(self):
        result = desired(
            dict(
                DS_ARGS,
                ds_type="grafana-azure-monitor-datasource",
                azure_tenant="t",
                azure_client="c",
                azure_secret="s",
            )
        )

        assert result["jsonData"] == dict(
            self.TLS_OFF,
            tenantId="t",
            clientId="c",
            cloudName="azuremonitor",
            clientsecret="clientsecret",
        )
        assert result["secureJsonData"] == {"clientSecret": "s"}

    def test_azure_existing_datasource(self):
        result = desired(
            dict(DS_ARGS, ds_type="grafana-azure-monitor-datasource"),
            datasource=current_datasource(),
        )

        assert result["jsonData"] == {}
        assert result["secureJsonData"] == {}
