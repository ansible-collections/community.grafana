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

from typing import Optional
from urllib.parse import quote, urlencode

from ._client import GrafanaClient, GrafanaNotFoundError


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
    # How many items to ask for in each page of a paged list endpoint.
    PAGE_SIZE = 1000

    def __init__(self, client: GrafanaClient):
        """
        Initialize the API with the client that sends its requests.

        Args:
            client: The client for the Grafana instance, already switched to
                the organization to work in.
        """
        self.client = client

    def _format_path(self, attr: str, key: Optional[str] = None):
        """
        Build the path for an endpoint from one of the path class attributes.

        Args:
            attr: The name of the class attribute that holds the path, such as
                GET_BY_UID_PATH.
            key: A uid or name to append to the path. It is URL quoted, so it
                can contain slashes and spaces.

        Returns:
            The path, with key appended if it is given.

        Raises:
            NotImplementedError: The class does not set attr.
        """
        path = getattr(self, attr)
        if path is None:
            raise NotImplementedError(f"{type(self).__name__} does not set {attr}")
        if key is None:
            return path
        return f"{path}{quote(key, safe='')}"

    def _get_or_none(self, path: str):
        """
        Send a GET request, and treat a 404 as a missing object.

        Args:
            path: The API path to get.

        Returns:
            The decoded response, or None if Grafana answered with HTTP 404.

        Raises:
            GrafanaAPIError: Grafana answered with any other error.
        """
        try:
            return self.client.request("GET", path)
        except GrafanaNotFoundError:
            return None

    def _get_paged(self, path: str, params: dict):
        """
        Get every page of a paged list endpoint.

        Pages are requested until one has fewer than PAGE_SIZE items.

        Args:
            path: The API path of the list endpoint.
            params: The query parameters. limit and page are added to them.
                A list value is sent as the parameter repeated.

        Yields:
            Each item of each page.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        page = 1
        while True:
            query = urlencode(dict(params, limit=self.PAGE_SIZE, page=page), doseq=True)
            items = self.client.request("GET", f"{path}?{query}") or []
            yield from items
            if len(items) < self.PAGE_SIZE:
                return
            page += 1

    def get_by_uid(self, uid: str):
        """
        Get an object by its uid.

        Args:
            uid: The uid of the object.

        Returns:
            The object, or None if it does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: The class does not set GET_BY_UID_PATH.
        """
        return self._get_or_none(self._format_path("GET_BY_UID_PATH", uid))

    def get_by_name(self, name: str):
        """
        Get an object by its exact name.

        Args:
            name: The name of the object.

        Returns:
            The object, or None if it does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: The class does not set GET_BY_NAME_PATH.
        """
        return self._get_or_none(self._format_path("GET_BY_NAME_PATH", name))

    def list(self):
        """
        List every object the caller can read.

        Returns:
            The objects, or an empty list if there are none.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
            NotImplementedError: The class does not set LIST_PATH.
        """
        return self.client.request("GET", self._format_path("LIST_PATH")) or []

    def create(self, payload: dict):
        """
        Create an object.

        Args:
            payload: The object to create, as the endpoint expects it.

        Returns:
            Grafana's response.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
            NotImplementedError: The class does not set LIST_PATH.
        """
        return self.client.request("POST", self._format_path("LIST_PATH"), data=payload)

    def update(self, uid: str, payload: dict):
        """
        Replace an object.

        Args:
            uid: The uid of the object to replace.
            payload: The new object, as the endpoint expects it.

        Returns:
            Grafana's response.

        Raises:
            GrafanaAPIError: Grafana answered with an error, including HTTP 404
                if the object does not exist.
            NotImplementedError: The class does not set GET_BY_UID_PATH.
        """
        return self.client.request(
            "PUT", self._format_path("GET_BY_UID_PATH", uid), data=payload
        )

    def delete(self, uid: str):
        """
        Delete an object.

        Args:
            uid: The uid of the object to delete.

        Returns:
            Grafana's response, or None if the object does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: The class does not set GET_BY_UID_PATH.
        """
        try:
            return self.client.request(
                "DELETE", self._format_path("GET_BY_UID_PATH", uid)
            )
        except GrafanaNotFoundError:
            return None
