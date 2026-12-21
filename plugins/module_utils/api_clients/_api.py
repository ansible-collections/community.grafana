# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Base class for the endpoints of one kind of Grafana object.

This file has no dependency on AnsibleModule. Errors are raised as
GrafanaAPIError; callers decide how to report them.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from urllib.parse import quote, urlencode

from ._client import GrafanaNotFoundError


class GrafanaApi:
    """
    API calls for one kind of Grafana object, such as dashboards or
    datasources, in the client's active organization.

    Subclasses set the paths below for the endpoints their object has.
    Calling a method whose path is not set raises NotImplementedError.
    """

    # The path an object's uid is appended to, to get, update or delete it.
    GET_BY_UID_PATH = None
    # The path an object's name is appended to, to get it by name.
    GET_BY_NAME_PATH = None
    # The path to list objects, and to create one.
    LIST_PATH = None
    # The uid Grafana's search accepts for the root ("General") folder.
    ROOT_FOLDER_UID = "general"
    # How many items to ask for in each page of a paged list endpoint.
    PAGE_SIZE = 1000

    def __init__(self, client):
        self.client = client

    def _format_path(self, attr, key=None):
        """
        Return the path in the class attribute attr, with key quoted and
        appended to it if key is given.
        """
        path = getattr(self, attr)
        if path is None:
            raise NotImplementedError(f"{type(self).__name__} does not set {attr}")
        if key is None:
            return path
        return f"{path}{quote(key, safe='')}"

    def _get_or_none(self, path):
        try:
            return self.client.request("GET", path)
        except GrafanaNotFoundError:
            return None

    def _get_paged(self, path, params):
        """Yield every item of a paged list endpoint."""
        page = 1
        while True:
            query = urlencode(dict(params, limit=self.PAGE_SIZE, page=page), doseq=True)
            items = self.client.request("GET", f"{path}?{query}") or []
            yield from items
            if len(items) < self.PAGE_SIZE:
                return
            page += 1

    def get_by_uid(self, uid):
        """Return the object with this uid, or None if it does not exist."""
        return self._get_or_none(self._format_path("GET_BY_UID_PATH", uid))

    def get_by_name(self, name):
        """Return the object with this exact name, or None if it does not exist."""
        return self._get_or_none(self._format_path("GET_BY_NAME_PATH", name))

    def list(self):
        """Return every object the caller can read."""
        return self.client.request("GET", self._format_path("LIST_PATH")) or []

    def create(self, payload):
        """Create an object and return Grafana's response."""
        return self.client.request("POST", self._format_path("LIST_PATH"), data=payload)

    def update(self, uid, payload):
        """Replace the object with this uid and return Grafana's response."""
        return self.client.request(
            "PUT", self._format_path("GET_BY_UID_PATH", uid), data=payload
        )

    def delete(self, uid):
        """
        Delete the object with this uid and return Grafana's response, or None
        if it does not exist.
        """
        try:
            return self.client.request(
                "DELETE", self._format_path("GET_BY_UID_PATH", uid)
            )
        except GrafanaNotFoundError:
            return None
