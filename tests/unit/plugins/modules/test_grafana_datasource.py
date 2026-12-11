from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.modules import grafana_datasource

from ...common.grafana_mocks import (
    GRAFANA_URL,
    FakeGrafana,
    auth_header,
    grafana_args,
)
from ...common.utils import ModuleTestCase, run_module, set_module_args

DS_NAME = "prometheus ds"
DS_PATH = "/api/datasources/name/prometheus%20ds"
DS_ARGS = grafana_args(
    name=DS_NAME, ds_type="prometheus", ds_url="https://prometheus.example.com"
)


def build_payload(module_args):
    with set_module_args(module_args):
        module = grafana_datasource.setup_module_object()
    return grafana_datasource.get_datasource_payload(module.params)


def current_datasource(**overrides):
    """What Grafana returns for a datasource created from DS_ARGS."""
    ds = build_payload(DS_ARGS)
    ds.update(id=7, version=3, readOnly=False, typeLogoUrl="logo.svg")
    ds.pop("secureJsonData")
    ds.update(overrides)
    return ds


@pytest.fixture
def api(mocker):
    api = FakeGrafana()
    api.route("POST", "/api/user/using/1")
    mocker.patch.object(grafana_datasource, "fetch_url", side_effect=api)
    return api


class TestGrafanaDatasourceModule(ModuleTestCase):
    def test_create(self, api):
        api.route("GET", DS_PATH, status=404)
        api.route("GET", DS_PATH, current_datasource())
        api.route("POST", "/api/datasources")

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds created"
        assert result["datasource"]["id"] == 7
        assert api.calls() == [
            ("POST", "/api/user/using/1"),
            ("GET", DS_PATH),
            ("POST", "/api/datasources"),
            ("GET", DS_PATH),
        ]
        assert api.sent("POST", "/api/datasources")[0].body == build_payload(DS_ARGS)

    def test_create_as_default_updates_after_create(self, api):
        api.route("GET", DS_PATH, status=404)
        api.route("GET", DS_PATH, current_datasource(isDefault=False))
        api.route("GET", DS_PATH, current_datasource(isDefault=True))
        api.route("POST", "/api/datasources")
        api.route("PUT", "/api/datasources/7")

        result = run_module(grafana_datasource.main, dict(DS_ARGS, is_default=True))

        assert result["changed"] is True
        assert result["datasource"]["isDefault"] is True
        assert api.sent("PUT", "/api/datasources/7")[0].body["isDefault"] is True

    def test_unchanged(self, api):
        api.route("GET", DS_PATH, current_datasource())

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is False
        assert result["msg"] == "Datasource prometheus ds unchanged"
        assert api.sent("PUT", "/api/datasources/7") == []

    def test_update(self, api):
        api.route("GET", DS_PATH, current_datasource(url="https://old.example.com"))
        api.route("PUT", "/api/datasources/7")

        result = run_module(grafana_datasource.main, DS_ARGS)

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds updated"
        assert result["diff"]["before"]["url"] == "https://old.example.com"
        assert result["diff"]["after"]["url"] == "https://prometheus.example.com"
        assert len(api.sent("PUT", "/api/datasources/7")) == 1

    def test_delete(self, api):
        api.route("GET", DS_PATH, current_datasource())
        api.route("DELETE", DS_PATH)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, state="absent"))

        assert result["changed"] is True
        assert result["msg"] == "Datasource prometheus ds deleted."
        assert len(api.sent("DELETE", DS_PATH)) == 1

    def test_delete_missing(self, api):
        api.route("GET", DS_PATH, status=404)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, state="absent"))

        assert result["changed"] is False
        assert result["msg"] == "Datasource prometheus ds does not exist."

    def test_basic_auth_header(self, api):
        api.route("GET", DS_PATH, current_datasource())

        run_module(grafana_datasource.main, DS_ARGS)

        assert all(r.headers["Authorization"] == auth_header() for r in api.requests)

    def test_api_key_skips_organization_switch(self, mocker):
        api = FakeGrafana().route("GET", DS_PATH, current_datasource())
        mocker.patch.object(grafana_datasource, "fetch_url", side_effect=api)
        module_args = {
            "url": GRAFANA_URL,
            "grafana_api_key": "secret-key",
            "name": DS_NAME,
            "ds_type": "prometheus",
            "ds_url": "https://prometheus.example.com",
        }

        result = run_module(grafana_datasource.main, module_args)

        assert result["changed"] is False
        assert api.calls() == [("GET", DS_PATH)]
        assert api.requests[0].headers["Authorization"] == "Bearer secret-key"

    def test_org_name_is_resolved(self, mocker):
        api = FakeGrafana()
        api.route("GET", "/api/user/orgs", [{"orgId": 4, "name": "Ops"}])
        api.route("POST", "/api/user/using/4")
        api.route("GET", DS_PATH, current_datasource(orgId=4))
        mocker.patch.object(grafana_datasource, "fetch_url", side_effect=api)

        result = run_module(grafana_datasource.main, dict(DS_ARGS, org_name="Ops"))

        assert result["changed"] is False
        assert ("POST", "/api/user/using/4") in api.calls()

    @pytest.mark.parametrize(
        "status, message",
        [
            pytest.param(401, "Unauthorized to perform action 'GET'", id="401"),
            pytest.param(403, "Permission Denied", id="403"),
            pytest.param(500, "Grafana API answered with HTTP 500", id="500"),
        ],
    )
    def test_http_errors(self, api, status, message):
        api.route("GET", DS_PATH, {"message": "error"}, status=status)

        result = run_module(grafana_datasource.main, DS_ARGS, expect_success=False)

        assert result["msg"].startswith(message)

    def test_present_requires_type_and_url(self):
        result = run_module(
            grafana_datasource.main, grafana_args(name=DS_NAME), expect_success=False
        )
        assert "ds_type" in result["msg"]
        assert "ds_url" in result["msg"]


class TestCompareDatasources:
    def test_ignores_server_managed_fields(self):
        new = {"name": "a", "uid": "x"}
        current = {
            "name": "a",
            "uid": "x",
            "id": 1,
            "version": 2,
            "readOnly": False,
            "typeLogoUrl": "logo",
            "apiVersion": "",
            "password": "",
            "basicAuthPassword": "",
        }
        diff = grafana_datasource.compare_datasources(new, current)
        assert diff["before"] == diff["after"]

    def test_uid_ignored_when_not_requested(self):
        diff = grafana_datasource.compare_datasources(
            {"name": "a", "uid": None}, {"name": "a", "uid": "generated"}
        )
        assert diff["before"] == diff["after"] == {"name": "a"}

    def test_basic_auth_user_ignored_when_basic_auth_disabled(self):
        diff = grafana_datasource.compare_datasources(
            {"uid": "x", "basicAuth": False},
            {"uid": "x", "basicAuth": False, "basicAuthUser": "old"},
        )
        assert diff["before"] == diff["after"]

    def test_postgres_type_alias(self):
        diff = grafana_datasource.compare_datasources(
            {"uid": "x", "type": "postgres"},
            {"uid": "x", "type": "grafana-postgresql-datasource"},
        )
        assert diff["before"] == diff["after"]

    def test_secure_data_ignored(self):
        diff = grafana_datasource.compare_datasources(
            {"uid": "x", "secureJsonData": {"password": "new"}},
            {"uid": "x", "secureJsonFields": {"password": True}},
            compareSecureData=False,
        )
        assert diff["before"] == diff["after"] == {"uid": "x"}

    def test_secure_data_compared(self):
        diff = grafana_datasource.compare_datasources(
            {"uid": "x", "secureJsonData": {"password": "new"}},
            {"uid": "x", "secureJsonFields": {"password": True}},
        )
        assert diff["before"] == {"uid": "x", "secureJsonData": {"password": True}}
        assert diff["after"] == {"uid": "x", "secureJsonData": {"password": "new"}}

    def test_empty_secure_data_is_not_compared(self):
        diff = grafana_datasource.compare_datasources(
            {"uid": "x", "secureJsonData": {}},
            {"uid": "x", "secureJsonFields": {"password": True}},
        )
        assert diff["before"] == diff["after"] == {"uid": "x"}


class TestDatasourceTypePayloads(ModuleTestCase):
    """Check the type-specific parts of the datasource payload."""

    def payload(self, **params):
        return build_payload(
            grafana_args(name="ds", ds_url="https://ds.example.com", **params)
        )

    def test_password(self):
        payload = self.payload(ds_type="mysql", database="db", password="pw")
        assert payload["secureJsonData"]["password"] == "pw"

    def test_tls_client_auth(self):
        payload = self.payload(
            ds_type="prometheus",
            tls_client_cert="CERT",
            tls_client_key="KEY",
            tls_ca_cert="CA",
            tls_servername="prom.internal",
        )
        assert payload["jsonData"]["tlsAuth"] is True
        assert payload["jsonData"]["tlsAuthWithCACert"] is True
        assert payload["jsonData"]["serverName"] == "prom.internal"
        assert payload["secureJsonData"] == {
            "tlsCACert": "CA",
            "tlsClientCert": "CERT",
            "tlsClientKey": "KEY",
        }

    def test_tls_client_auth_without_ca(self):
        payload = self.payload(
            ds_type="prometheus", tls_client_cert="CERT", tls_client_key="KEY"
        )
        assert payload["jsonData"]["tlsAuth"] is True
        assert "tlsAuthWithCACert" not in payload["jsonData"]

    def test_alertmanager(self):
        payload = self.payload(
            ds_type="alertmanager",
            alertmanager_implementation="mimir",
            alertmanager_handle_grafana_alerts=True,
        )
        assert payload["jsonData"]["implementation"] == "mimir"
        assert payload["jsonData"]["handleGrafanaManagedAlerts"] is True

    @pytest.mark.parametrize(
        "es_version, expected, has_shard_requests",
        [
            pytest.param("5", 5, False, id="old_integer"),
            pytest.param("70", 70, True, id="integer"),
            pytest.param("8.0+", "8.0.0", True, id="semver"),
        ],
    )
    def test_elasticsearch_version(self, es_version, expected, has_shard_requests):
        payload = self.payload(
            ds_type="elasticsearch", database="logs", es_version=es_version
        )
        assert payload["jsonData"]["esVersion"] == expected
        assert (
            "maxConcurrentShardRequests" in payload["jsonData"]
        ) is has_shard_requests

    @pytest.mark.parametrize(
        "resolution, expected", [("second", 1), ("millisecond", 2)]
    )
    def test_opentsdb(self, resolution, expected):
        payload = self.payload(
            ds_type="opentsdb", tsdb_version=3, tsdb_resolution=resolution
        )
        assert payload["jsonData"]["tsdbVersion"] == 3
        assert payload["jsonData"]["tsdbResolution"] == expected

    def test_postgres(self):
        payload = self.payload(ds_type="postgres", database="db", sslmode="require")
        assert payload["jsonData"]["sslmode"] == "require"

    def test_zabbix(self):
        payload = self.payload(
            ds_type="alexanderzobnin-zabbix-datasource",
            trends=True,
            zabbix_user="zbx",
            zabbix_password="zbxpw",
        )
        assert payload["jsonData"]["trends"] is True
        assert payload["jsonData"]["username"] == "zbx"
        assert payload["jsonData"]["password"] == "zbxpw"

    def test_azure_monitor(self):
        payload = self.payload(
            ds_type="grafana-azure-monitor-datasource",
            azure_tenant="tenant",
            azure_client="client",
            azure_secret="secret",
        )
        assert payload["jsonData"]["tenantId"] == "tenant"
        assert payload["jsonData"]["clientId"] == "client"
        assert payload["jsonData"]["cloudName"] == "azuremonitor"
        assert payload["secureJsonData"]["clientSecret"] == "secret"

    def test_cloudwatch(self):
        payload = self.payload(
            ds_type="cloudwatch",
            aws_auth_type="arn",
            aws_default_region="eu-west-1",
            aws_credentials_profile="prod",
            aws_custom_metrics_namespaces="App/Metrics",
            aws_assume_role_arn="arn:aws:iam::123:role/grafana",
            aws_access_key="AK",
            aws_secret_key="SK",
        )
        assert payload["database"] == "prod"
        assert payload["jsonData"]["authType"] == "arn"
        assert payload["jsonData"]["defaultRegion"] == "eu-west-1"
        assert payload["jsonData"]["customMetricsNamespaces"] == "App/Metrics"
        assert payload["jsonData"]["assumeRoleArn"] == "arn:aws:iam::123:role/grafana"
        assert payload["secureJsonData"] == {"accessKey": "AK", "secretKey": "SK"}


class TestGrafanaDatasourcePayload(ModuleTestCase):
    def test_payload_prometheus(self):
        expected_payload = {
            "access": "proxy",
            "basicAuth": False,
            "database": "",
            "isDefault": False,
            "jsonData": {
                "tlsAuth": False,
                "tlsAuthWithCACert": False,
                "tlsSkipVerify": True,
            },
            "name": "openshift_prometheus",
            "uid": "xyz123",
            "orgId": 1,
            "secureJsonData": {},
            "type": "prometheus",
            "url": "https://openshift-monitoring.company.com",
            "user": "",
            "withCredentials": False,
        }
        payload = build_payload(
            grafana_args(
                name="openshift_prometheus",
                uid="xyz123",
                ds_type="prometheus",
                ds_url="https://openshift-monitoring.company.com",
                access="proxy",
                tls_skip_verify="true",
            )
        )
        assert payload == expected_payload

    def test_payload_prometheus_with_basic_auth(self):
        expected_payload = {
            "access": "proxy",
            "basicAuth": True,
            "basicAuthUser": "admin",
            "database": "",
            "isDefault": False,
            "jsonData": {
                "tlsAuth": False,
                "tlsAuthWithCACert": False,
                "tlsSkipVerify": True,
            },
            "name": "openshift_prometheus",
            "uid": "xyz123",
            "orgId": 1,
            "secureJsonData": {"basicAuthPassword": "admin"},
            "type": "prometheus",
            "url": "https://openshift-monitoring.company.com",
            "user": "",
            "withCredentials": False,
        }
        payload = build_payload(
            grafana_args(
                name="openshift_prometheus",
                uid="xyz123",
                ds_type="prometheus",
                ds_url="https://openshift-monitoring.company.com",
                access="proxy",
                basic_auth_user="admin",
                basic_auth_password="admin",
                tls_skip_verify="true",
            )
        )
        assert payload == expected_payload

    def test_payload_influxdb(self):
        expected_payload = {
            "access": "proxy",
            "basicAuth": False,
            "database": "telegraf",
            "isDefault": False,
            "jsonData": {
                "timeInterval": ">10s",
                "tlsAuth": False,
                "tlsAuthWithCACert": True,
            },
            "name": "datasource-influxdb",
            "uid": "xyz123",
            "orgId": 1,
            "secureJsonData": {"tlsCACert": "/etc/ssl/certs/ca.pem"},
            "type": "influxdb",
            "url": "https://influx.company.com:8086",
            "user": "",
            "withCredentials": False,
        }
        payload = build_payload(
            grafana_args(
                name="datasource-influxdb",
                uid="xyz123",
                ds_type="influxdb",
                ds_url="https://influx.company.com:8086",
                database="telegraf",
                time_interval=">10s",
                tls_ca_cert="/etc/ssl/certs/ca.pem",
            )
        )
        assert payload == expected_payload

    def test_payload_elastic(self):
        expected_payload = {
            "access": "proxy",
            "basicAuth": True,
            "basicAuthUser": "grafana",
            "database": "[logstash_]YYYY.MM.DD",
            "isDefault": False,
            "jsonData": {
                "esVersion": 56,
                "interval": "Daily",
                "maxConcurrentShardRequests": 42,
                "timeField": "@timestamp",
                "timeInterval": "1m",
                "tlsAuth": False,
                "tlsAuthWithCACert": True,
            },
            "name": "datasource-elastic",
            "uid": "xyz123",
            "orgId": 1,
            "secureJsonData": {
                "basicAuthPassword": "grafana",
                "tlsCACert": "/etc/ssl/certs/ca.pem",
            },
            "type": "elasticsearch",
            "url": "https://elastic.company.com:9200",
            "user": "",
            "withCredentials": False,
        }
        payload = build_payload(
            grafana_args(
                name="datasource-elastic",
                uid="xyz123",
                ds_type="elasticsearch",
                ds_url="https://elastic.company.com:9200",
                database="[logstash_]YYYY.MM.DD",
                basic_auth_user="grafana",
                basic_auth_password="grafana",
                time_field="@timestamp",
                time_interval="1m",
                interval="Daily",
                es_version=56,
                max_concurrent_shard_requests=42,
                tls_ca_cert="/etc/ssl/certs/ca.pem",
            )
        )
        assert payload == expected_payload
