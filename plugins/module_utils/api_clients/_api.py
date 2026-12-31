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

from typing import Optional, Union
from urllib.parse import quote, urlencode

from ansible.module_utils.api import retry_with_delays_and_condition

from ._client import GrafanaAPIError, GrafanaClient, GrafanaNotFoundError


def _temporary_error(error):
    """Return True for connection failures and temporary HTTP errors."""
    return isinstance(error, GrafanaAPIError) and error.status in (
        None,
        429,
        500,
        502,
        503,
        504,
    )


class GrafanaApi:
    """
    API calls for one kind of Grafana object, such as dashboards or
    datasources, in the client's active organization.

    Subclasses set the paths below for the endpoints their object has.
    Callers can override a path for one request.
    """

    # The path an object's uid is appended to, to get, update or delete it.
    GET_BY_UID_PATH = None
    # The path an object's name is appended to, to get it by name.
    GET_BY_NAME_PATH = None
    # The path to list objects, and to create one.
    LIST_PATH = None
    UPDATE_OPERATION = "PUT"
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

    def _request(self, method: str, path: str, data: Optional[dict] = None):
        """Send a request with the retry policy of this resource.

        Every operation but POST is retried after a temporary failure.
        POST is not retried because repeating it could create a second
        object.

        Args:
            method: The HTTP method of the request.
            path: The API path to request.
            data: The payload to send.

        Returns:
            The decoded response.

        Raises:
            GrafanaAPIError: A permanent error occurred or all attempts failed.
        """
        if method == "POST":
            return self.client.request(method, path, data=data)
        return self._retry(self.client.request, method, path, data)

    @staticmethod
    @retry_with_delays_and_condition((1, 2), should_retry_error=_temporary_error)
    def _retry(operation, *args):
        """Retry a request after a temporary failure.

        Args:
            operation: The API method to call.
            args: Arguments for the method.

        Returns:
            The decoded response.

        Raises:
            GrafanaAPIError: A permanent error occurred or all attempts failed.
        """
        return operation(*args)

    def _format_path(
        self,
        attr: str,
        key: Optional[Union[str, int]] = None,
        *,
        path: Optional[str] = None,
    ):
        """
        Build the path for an endpoint from one of the path class attributes.

        Args:
            attr: The name of the class attribute that holds the path, such as
                GET_BY_UID_PATH.
            path: Optional endpoint prefix for this request.
            key: A uid, numeric ID or name to append to the path. It is URL quoted, so it
                can contain slashes and spaces.

        Returns:
            The path, with key appended if it is given.

        Raises:
            NotImplementedError: The class does not set attr.
        """
        if path is None:
            path = getattr(self, attr)
        if path is None:
            raise NotImplementedError(f"{type(self).__name__} does not set {attr}")
        if key is None:
            return path
        return f"{path.rstrip('/')}/{quote(str(key), safe='')}"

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
            return self._request("GET", path)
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
            items = self._request("GET", f"{path}?{query}") or []
            yield from items
            if len(items) < self.PAGE_SIZE:
                return
            page += 1

    def get_by_uid(self, uid: Union[str, int], *, path: Optional[str] = None):
        """
        Get an object by its uid.

        Args:
            uid: The uid of the object.
            path: Override the endpoint prefix for this request.

        Returns:
            The object, or None if it does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: No UID path is available.
        """
        return self._get_or_none(self._format_path("GET_BY_UID_PATH", uid, path=path))

    def get_by_name(self, name: str, *, path: Optional[str] = None):
        """
        Get an object by its exact name.

        Args:
            name: The name of the object.
            path: Override the endpoint prefix for this request.

        Returns:
            The object, or None if it does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: No name path is available.
        """
        return self._get_or_none(self._format_path("GET_BY_NAME_PATH", name, path=path))

    def list(self, *, path: Optional[str] = None):
        """
        List every object the caller can read.

        Args:
            path: Override the endpoint for this request.

        Returns:
            The objects, or an empty list if there are none.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
            NotImplementedError: No collection path is available.
        """
        return self._request("GET", self._format_path("LIST_PATH", path=path)) or []

    def create(self, payload: dict, *, path: Optional[str] = None):
        """
        Create an object.

        Args:
            payload: The object to create, as the endpoint expects it.
            path: Override the endpoint for this request.

        Returns:
            Grafana's response.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
            NotImplementedError: No collection path is available.
        """
        return self._request(
            "POST", self._format_path("LIST_PATH", path=path), data=payload
        )

    def update(
        self,
        uid: Union[str, int],
        payload: dict,
        *,
        path: Optional[str] = None,
        operation: Optional[str] = None,
    ):
        """
        Replace an object or update selected fields.

        Args:
            uid: The identifier of the object to update.
            payload: The complete object or the fields to change.
            path: Override the endpoint prefix for this request.
            operation: PUT or PATCH. Defaults to the resource update method.

        Returns:
            Grafana's response.

        Raises:
            ValueError: The operation is not PUT or PATCH.
            GrafanaAPIError: Grafana answered with an error, including HTTP 404
                if the object does not exist.
            NotImplementedError: No UID path is available.
        """
        if operation is None:
            operation = self.UPDATE_OPERATION
        if operation not in ("PUT", "PATCH"):
            raise ValueError("The update operation must be PUT or PATCH.")
        return self._request(
            operation,
            self._format_path("GET_BY_UID_PATH", uid, path=path),
            data=payload,
        )

    def delete(self, uid: Union[str, int], *, path: Optional[str] = None):
        """
        Delete an object.

        Args:
            uid: The uid of the object to delete.
            path: Override the endpoint prefix for this request.

        Returns:
            Grafana's response, or None if the object does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error other than HTTP 404.
            NotImplementedError: No UID path is available.
        """
        try:
            return self._request(
                "DELETE", self._format_path("GET_BY_UID_PATH", uid, path=path)
            )
        except GrafanaNotFoundError:
            return None
