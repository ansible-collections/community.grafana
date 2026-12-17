# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

"""
Remove secret values from data before it is returned to the user.

This file has no dependency on AnsibleModule so it can be shared by modules,
lookup plugins, and callback plugins.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from urllib.parse import urlsplit, urlunsplit


def _mask_url(url):
    """
    Mask the userinfo part of a URL, like ansible-core's mask_url.

    Used on ansible-core versions before 2.19, which do not have mask_url.
    Raises ValueError if the URL cannot be parsed.
    """
    parts = urlsplit(url)
    if parts.username is None and parts.password is None:
        return url
    host = parts.netloc.rpartition("@")[2]
    userinfo = "****:****" if parts.password is not None else "****"
    return urlunsplit(parts._replace(netloc=f"{userinfo}@{host}"))


try:
    from ansible.module_utils.urls import mask_url
except ImportError:
    # TODO: remove this fallback when requires_ansible is raised to 2.19 or later.
    mask_url = _mask_url

SENSITIVE_VALUE = "SENSITIVE"

# Top level datasource fields that Grafana returned in plain text before
# version 9.
SENSITIVE_DATASOURCE_FIELDS = ("password", "basicAuthPassword")

# A key is treated as a secret when its name, lower cased and without "_" or
# "-", contains one of these. This errs on the side of hiding too much.
SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "apikey",
    "privatekey",
    "accesskey",
    "clientkey",
)


def is_sensitive_key(key):
    normalized = str(key).lower().replace("_", "").replace("-", "")
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def redact_sensitive_keys(value):
    """
    Return a copy of value with the values of secret looking keys replaced,
    at any depth.

    Booleans and None are kept, since flags like "usePassword" hold no secret.
    """
    if isinstance(value, dict):
        redacted = {}
        for k, v in value.items():
            if is_sensitive_key(k) and v is not None and not isinstance(v, bool):
                redacted[k] = SENSITIVE_VALUE
            else:
                redacted[k] = redact_sensitive_keys(v)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_keys(v) for v in value]
    return value


def redact_url(url):
    """
    Mask the userinfo part of a URL with ansible-core's mask_url.

    A URL that cannot be parsed but may hold userinfo is replaced whole, since
    there is no telling which part of it is the secret.
    """
    if not isinstance(url, str) or "@" not in url:
        return url
    try:
        return mask_url(url)
    except ValueError:
        return SENSITIVE_VALUE


def sanitize_datasource(datasource):
    """
    Return a copy of a datasource with every secret value replaced.

    Returns None unchanged, so the result of a lookup can be passed as is.
    """
    if datasource is None:
        return None
    ds = dict(datasource)
    for field in SENSITIVE_DATASOURCE_FIELDS:
        if ds.get(field):
            ds[field] = SENSITIVE_VALUE
    if isinstance(ds.get("secureJsonData"), dict):
        ds["secureJsonData"] = {k: SENSITIVE_VALUE for k in ds["secureJsonData"]}
    if "jsonData" in ds:
        ds["jsonData"] = redact_sensitive_keys(ds["jsonData"])
    if "url" in ds:
        ds["url"] = redact_url(ds["url"])
    return ds
