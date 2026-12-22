# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Datasources, as Grafana returns them and as a user wants them to be.

This file has no dependency on AnsibleModule and sends no requests.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from .._sanitize import sanitize_datasource

# Fields of a datasource that Grafana lets you write. Anything else returned by
# the API (id, orgId, readOnly, typeLogoUrl, secureJsonFields, ...) is read only.
WRITABLE_FIELDS = (
    "name",
    "type",
    "access",
    "url",
    "user",
    "database",
    "basicAuth",
    "basicAuthUser",
    "withCredentials",
    "isDefault",
    "jsonData",
    "apiVersion",
)

# Datasource types that Grafana renamed. The key is the old name a user may
# still pass, the value is the name Grafana now reports.
RENAMED_TYPES = {
    "postgres": "grafana-postgresql-datasource",
}


class Datasource:
    """
    A datasource in the shape Grafana returns it.

    One that has not been saved yet can also have secureJsonData, the secrets to
    send. Grafana never returns those, only the names of the secrets that are
    set, in secureJsonFields.
    """

    def __init__(self, response: dict):
        """
        Wrap a datasource from Grafana.

        Args:
            response: The datasource, from a lookup or from the list.
        """
        self.response = response

    @property
    def uid(self):
        """
        The uid of the datasource, or None if it has none yet.
        """
        return self.response.get("uid")

    @property
    def name(self):
        """
        The name of the datasource.
        """
        return self.response.get("name")

    @property
    def type(self):
        """
        The plugin ID of the datasource type.
        """
        return self.response.get("type")

    @property
    def is_default(self):
        """
        Whether this is the default datasource of the organization.
        """
        return bool(self.response.get("isDefault"))

    @property
    def json_data(self):
        """
        The settings of the datasource, which can be empty.
        """
        return self.response.get("jsonData") or {}

    @property
    def secure_json_data(self):
        """
        The secrets to send to Grafana, which can be empty.
        """
        return self.response.get("secureJsonData") or {}

    @property
    def secret_names(self):
        """
        The names of the secrets that are set in Grafana.
        """
        fields = self.response.get("secureJsonFields") or {}
        return {name for name, is_set in fields.items() if is_set}

    def matches(self, other: "Datasource"):
        """
        Check whether saving one datasource over the other would change nothing.

        Args:
            other: The datasource to compare with, usually the existing one.

        Returns:
            True if the fields that can be written are the same, and neither has
            secrets to send. Secrets cannot be compared, so sending one always
            counts as a change.
        """
        if self.secure_json_data or other.secure_json_data:
            return False
        return self._comparable() == other._comparable()

    def _comparable(self):
        """
        Get what matches compares.

        Returns:
            A dict of the uid and the fields that can be written, with their
            real values.
        """
        return dict(self._writable(), uid=self.uid, jsonData=self.json_data)

    def _writable(self):
        """
        Get the fields that can be written.

        Returns:
            A new dict of the WRITABLE_FIELDS that the datasource has.
        """
        return {k: self.response[k] for k in WRITABLE_FIELDS if k in self.response}

    def to_payload(self):
        """
        Format the datasource as the body of a create or update request.

        Returns:
            A dict of the fields that can be written, and the uid, version and
            secureJsonData if the datasource has them. The version turns on
            Grafana's check that nobody else changed the datasource since it was
            read. The secrets are not redacted.
        """
        payload = self._writable()
        for key in ("uid", "version", "secureJsonData"):
            if key in self.response:
                payload[key] = self.response[key]
        return payload

    def to_diff(self):
        """
        Format the datasource for one side of a diff.

        Returns:
            A dict of the uid and the fields that can be written, with secret
            looking values redacted. secureJsonFields is a sorted list of the
            names of the secrets that are set or would be sent. A change to a
            redacted value is not visible in the diff.
        """
        view = self._writable()
        if "uid" in self.response:
            view["uid"] = self.uid
        view["secureJsonFields"] = sorted(
            self.secret_names | set(self.secure_json_data)
        )
        return sanitize_datasource(view)

    def to_dict(self):
        """
        Get the datasource this object wraps.

        Returns:
            The datasource, as given to the constructor. The secrets are not
            redacted.
        """
        return self.response

    def to_output(self):
        """
        Format the datasource the way the modules return it.

        Returns:
            A copy of the datasource, with its secrets redacted.
        """
        return sanitize_datasource(self.response)


class DesiredDatasource(Datasource):
    """
    The datasource the user wants. It only has the fields that the user set, so
    that the others keep their current value on update.
    """

    def update(self, existing: Datasource, enforce_secure_data: bool = False):
        """
        Apply this datasource on top of the existing one.

        Grafana's update replaces the whole datasource, so the result has every
        field of existing, with the fields of this one on top. jsonData is
        merged key by key, so keys the user did not set are kept. The uid cannot
        change on update, so it comes from existing, and so does the version.

        Args:
            existing: The datasource as it is now.
            enforce_secure_data: Send every secret. If False, only the secrets
                that are not set in Grafana yet are sent, which cannot overwrite
                anything.

        Returns:
            A Datasource to save over existing. It has secureJsonData only if
            there are secrets to send.
        """
        desired = dict(self.response)
        for key in ("uid", "jsonData", "secureJsonData"):
            desired.pop(key, None)

        updated = dict(existing.to_dict(), **desired)
        # Keep the existing type if the user gave an older name for it.
        if RENAMED_TYPES.get(self.type) == existing.type:
            updated["type"] = existing.type
        updated["jsonData"] = dict(existing.json_data, **self.json_data)

        updated.pop("secureJsonData", None)
        secrets = {
            name: value
            for name, value in self.secure_json_data.items()
            if enforce_secure_data or name not in existing.secret_names
        }
        if secrets:
            updated["secureJsonData"] = secrets
        return Datasource(updated)
