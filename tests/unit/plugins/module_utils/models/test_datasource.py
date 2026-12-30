from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    SENSITIVE_VALUE,
)
from ansible_collections.community.grafana.plugins.module_utils.models._datasource import (
    Datasource,
    DesiredDatasource,
)


def existing_datasource(**overrides):
    """A datasource as Grafana returns it."""
    ds = {
        "id": 7,
        "uid": "abc",
        "name": "prom",
        "type": "prometheus",
        "url": "https://prometheus.example.com",
        "isDefault": False,
        "jsonData": {"httpMethod": "GET"},
        "secureJsonFields": {"pw": True, "unset": False},
        "version": 3,
        "readOnly": False,
    }
    ds.update(overrides)
    return Datasource(ds)


class TestProperties:
    def test_values(self):
        ds = existing_datasource(isDefault=True, secureJsonData={"pw": "x"})

        assert ds.uid == "abc"
        assert ds.name == "prom"
        assert ds.type == "prometheus"
        assert ds.is_default is True
        assert ds.json_data == {"httpMethod": "GET"}
        assert ds.secure_json_data == {"pw": "x"}
        assert ds.secret_names == {"pw"}

    def test_missing_fields(self):
        ds = Datasource({})

        assert ds.uid is None
        assert ds.name is None
        assert ds.type is None
        assert ds.is_default is False
        assert ds.json_data == {}
        assert ds.secure_json_data == {}
        assert ds.secret_names == set()


class TestMatches:
    def test_read_only_fields_are_ignored(self):
        other = existing_datasource(id=8, version=9, readOnly=True)

        assert existing_datasource().matches(other)

    @pytest.mark.parametrize(
        "change",
        [
            {"url": "https://other.example.com"},
            {"uid": "other"},
            {"jsonData": {"httpMethod": "POST"}},
            {"secureJsonData": {"pw": "x"}},
        ],
    )
    def test_changes(self, change):
        existing = existing_datasource()

        assert not existing_datasource(**change).matches(existing)
        assert not existing.matches(existing_datasource(**change))

    def test_change_to_a_redacted_value(self):
        # Compared with the real values, although the diff hides them.
        before = existing_datasource(jsonData={"apiToken": "a"})
        after = existing_datasource(jsonData={"apiToken": "b"})

        assert not after.matches(before)
        assert after._to_diff() == before._to_diff()

    def test_missing_and_empty_json_data_are_the_same(self):
        assert existing_datasource(jsonData=None).matches(
            existing_datasource(jsonData={})
        )


class TestFormats:
    def test_diff(self):
        diff = existing_datasource(password="plain")._to_diff()

        assert diff == {
            "uid": "abc",
            "name": "prom",
            "type": "prometheus",
            "url": "https://prometheus.example.com",
            "isDefault": False,
            "jsonData": {"httpMethod": "GET"},
            "secureJsonFields": ["pw"],
        }

    def test_diff_has_only_names_of_secrets_to_send(self):
        diff = Datasource({"name": "x", "secureJsonData": {"pw": "hunter2"}})._to_diff()

        assert diff == {"name": "x", "secureJsonFields": ["pw"]}

    def test_payload_has_no_read_only_fields(self):
        payload = existing_datasource(secureJsonData={"pw": "x"}).to_payload()

        assert payload == {
            "uid": "abc",
            "name": "prom",
            "type": "prometheus",
            "url": "https://prometheus.example.com",
            "isDefault": False,
            "jsonData": {"httpMethod": "GET"},
            "secureJsonData": {"pw": "x"},
            "version": 3,
        }

    def test_output_is_redacted(self):
        ds = existing_datasource(secureJsonData={"pw": "x"}, password="plain")

        output = ds.to_output()

        assert output["id"] == 7
        assert output["secureJsonData"] == {"pw": SENSITIVE_VALUE}
        assert output["password"] == SENSITIVE_VALUE
        # The datasource itself keeps the real values.
        assert ds.to_dict()["password"] == "plain"


class TestDiffModel:
    def test_update(self):
        before = existing_datasource()
        after = existing_datasource(
            url="https://new.example.com", secureJsonData={"new": "x"}
        )

        diff = Datasource.diff_model(before, after)

        assert diff["before"]["url"] == "https://prometheus.example.com"
        assert diff["before"]["secureJsonFields"] == ["pw"]
        assert diff["after"]["url"] == "https://new.example.com"
        assert diff["after"]["secureJsonFields"] == ["new", "pw"]
        assert "id" not in diff["before"]
        assert "id" not in diff["after"]

    def test_create(self):
        created = Datasource(
            {
                "name": "prom",
                "type": "prometheus",
                "secureJsonData": {"basicAuthPassword": "x", "httpHeaderValue1": "y"},
            }
        )

        diff = Datasource.diff_model(None, created)

        assert diff["before"] is None
        # The secrets to send are named, not shown.
        assert diff["after"] == {
            "name": "prom",
            "type": "prometheus",
            "secureJsonFields": ["basicAuthPassword", "httpHeaderValue1"],
        }

    def test_delete(self):
        existing = existing_datasource()

        diff = Datasource.diff_model(existing, None)

        assert diff["before"]["uid"] == "abc"
        assert "id" not in diff["before"]
        assert diff["after"] is None

    def test_no_secret_values_in_the_diff(self):
        ds = existing_datasource(
            url="https://user:hunter2@example.com",
            jsonData={"httpMethod": "GET", "apiToken": "s3cr3t"},
            secureJsonData={"pw": "hunter2"},
        )

        diff = Datasource.diff_model(ds, ds)

        assert "hunter2" not in str(diff)
        assert "s3cr3t" not in str(diff)
        assert diff["before"]["jsonData"]["apiToken"] == SENSITIVE_VALUE
        assert diff["after"]["url"].endswith("@example.com")


class TestDesiredUpdate:
    def test_merges_on_top_of_existing(self):
        existing = existing_datasource()
        desired = DesiredDatasource(
            {"uid": "ignored", "name": "new", "jsonData": {"timeInterval": "30s"}}
        )

        updated = desired.update(existing).to_dict()

        assert updated["name"] == "new"
        assert updated["uid"] == "abc"
        assert updated["version"] == 3
        assert updated["url"] == "https://prometheus.example.com"
        assert updated["jsonData"] == {"httpMethod": "GET", "timeInterval": "30s"}
        assert "secureJsonData" not in updated
        # The existing datasource is not changed.
        assert existing.to_dict() == existing_datasource().to_dict()

    @pytest.mark.parametrize(
        "enforce, sent",
        [
            (False, {"unset": "b", "new": "c"}),
            (True, {"pw": "a", "unset": "b", "new": "c"}),
        ],
    )
    def test_secrets_to_send(self, enforce, sent):
        desired = DesiredDatasource(
            {"secureJsonData": {"pw": "a", "unset": "b", "new": "c"}}
        )

        updated = desired.update(existing_datasource(), enforce)

        assert updated.secure_json_data == sent

    @pytest.mark.parametrize(
        "existing_type, expected",
        [
            ("grafana-postgresql-datasource", "grafana-postgresql-datasource"),
            ("prometheus", "postgres"),
        ],
    )
    def test_renamed_type(self, existing_type, expected):
        desired = DesiredDatasource({"type": "postgres"})

        assert desired.update(existing_datasource(type=existing_type)).type == expected

    def test_without_version(self):
        existing = existing_datasource()
        del existing.to_dict()["version"]

        updated = DesiredDatasource({"name": "x"}).update(existing)

        assert "version" not in updated.to_payload()
