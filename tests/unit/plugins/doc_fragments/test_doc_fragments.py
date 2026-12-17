from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
import yaml

from ansible_collections.community.grafana.plugins.doc_fragments import (
    api_key,
    basic_auth,
    org_resource,
    rest_api_client,
)


@pytest.mark.parametrize(
    "fragment, options",
    [
        pytest.param(api_key, ["grafana_api_key"], id="api_key"),
        pytest.param(basic_auth, ["url_username", "url_password"], id="basic_auth"),
        pytest.param(org_resource, ["org_id", "org_name"], id="org_resource"),
        pytest.param(
            rest_api_client,
            [
                "url",
                "url_username",
                "url_password",
                "grafana_api_key",
                "use_proxy",
                "validate_certs",
                "client_cert",
                "client_key",
            ],
            id="rest_api_client",
        ),
    ],
)
def test_doc_fragment(fragment, options):
    doc = yaml.safe_load(fragment.ModuleDocFragment.DOCUMENTATION)

    for option in options:
        assert option in doc["options"]
        assert doc["options"][option]["description"]
