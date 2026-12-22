# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#


class RestApiClient:
    """
    Connection options for modules built on the REST API client.

    Documented by the community.grafana.rest_api_client doc fragment; keep the
    two in step.
    """

    @staticmethod
    def argument_spec():
        """
        Get the argument spec of the connection options.

        Returns:
            A new dict, which the caller can update with its own options.
        """
        return dict(
            url=dict(aliases=["grafana_url"], type="str", required=True),
            url_username=dict(aliases=["grafana_user"], type="str", default="admin"),
            url_password=dict(
                aliases=["grafana_password"], type="str", default="admin", no_log=True
            ),
            grafana_api_key=dict(type="str", no_log=True),
            use_proxy=dict(type="bool", default=True),
            validate_certs=dict(type="bool", default=True),
            client_cert=dict(type="path"),
            client_key=dict(type="path"),
            timeout=dict(type="int", default=10),
        )

    @staticmethod
    def required_together():
        return [["url_username", "url_password"]]

    @staticmethod
    def mutually_exclusive():
        return [["url_username", "grafana_api_key"]]


class OrgResource:
    """
    Options for resources that belong to a Grafana organization.

    Documented by the community.grafana.org_resource doc fragment.
    """

    @staticmethod
    def argument_spec():
        return dict(
            org_id=dict(default=1, type="int"),
            org_name=dict(type="str"),
        )

    @staticmethod
    def mutually_exclusive():
        return [["org_id", "org_name"]]


class FolderResource:
    """
    Options for resources that belong in a Grafana folder.

    Documented by the community.grafana.folder_resource doc fragment.
    """

    @staticmethod
    def argument_spec():
        """
        Get the argument spec of the folder options.

        Returns:
            A new dict, which the caller can update with its own options.
        """
        return dict(
            folder=dict(type="str"),
            parent_folder=dict(type="str"),
        )

    @staticmethod
    def required_by():
        return {"parent_folder": "folder"}
