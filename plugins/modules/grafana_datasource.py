#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Ansible Community
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_datasource
author:
    - Thierry Sallé (@seuf)
    - Martin Wang (@martinwangjian)
    - Rémi REY (@rrey)
    - Mike Morency (@mikemorency)

short_description: Manage Grafana datasources
description:
    - Create, update, or delete Grafana datasources through the Grafana HTTP API.
    - The datasource is found by O(uid) when it is set, otherwise by O(name).
    - When a datasource is updated, every field set by an option is written. Options
      with a default, such as O(access), O(user), O(database), O(with_credentials),
      and O(is_default), are always set, so a value changed outside of Ansible is
      reset to the default when the option is not given.
    - Options without a default, such as O(ds_url), O(basic_auth), and O(basic_auth_user),
      keep the current value of the datasource when they are not given.
    - O(json_data) is merged key by key into the existing C(jsonData). Keys that
      are not set keep their current value, so a key cannot be removed by leaving
      it out.

options:
    state:
        description:
            - Whether the datasource should exist or not.
        choices:
            - absent
            - present
        default: present
        type: str
    name:
        description:
            - The name of the datasource to manage.
            - The name is required when creating a new datasource.
            - Used to find the datasource when O(uid) is not set.
        type: str
    uid:
        description:
            - The uid of the datasource.
            - When set, the datasource is found by its uid first. If the datasource
              cannot be found, and O(name) is supplied, the O(name) will be used.
            - If both O(uid) and O(name) are provided and no datasource is found,
              a new one is created with the specified name and uid.
            - If both O(uid) and O(name) are provided and a datasource is found,
              the datasource will be renamed if necessary.
            - When creating a datasource without a uid, Grafana generates one.
            - The uid of an existing datasource cannot be changed. If a datasource
              is found by O(name) and has another uid, the module fails. To change
              the uid, delete the datasource and create it again.
        type: str
    ds_type:
        description:
            - The type of the datasource, for example V(prometheus), V(loki), or the
              plugin ID of any installed datasource plugin.
            - Any value is accepted, but the datasource plugin must be installed in
              your Grafana instance.
            - Grafana renamed some types. V(postgres) is accepted for an existing
              datasource of type V(grafana-postgresql-datasource) and does not cause
              a change.
            - Required when O(state=present).
        type: str
    ds_url:
        description:
            - The URL of the datasource.
            - Most datasource types need this, but some, like CloudWatch, do not.
            - If not set, the current URL of an existing datasource is kept.
        type: str
    access:
        description:
            - The access mode for this datasource.
            - V(direct), also called browser access, is deprecated by Grafana and most
              datasource types do not support it.
        choices:
            - direct
            - proxy
        default: proxy
        type: str
    database:
        description:
            - Name of the database for the datasource, if the datasource type uses one.
            - Newer versions of some datasource plugins read this from O(json_data)
              key C(database), or C(index) for Elasticsearch, instead. Check the plugin
              documentation.
        type: str
        default: ''
    user:
        description:
            - The user the datasource uses to log in, if the datasource type uses one.
            - Set the matching password in O(secure_json_data) key C(password).
        type: str
        default: ''
    basic_auth:
        description:
            - Whether to use basic auth when Grafana connects to the datasource.
            - Set the user in O(basic_auth_user) and the password in O(secure_json_data)
              key C(basicAuthPassword).
            - If not set, the current setting of an existing datasource is kept. A new
              datasource is created without basic auth, unless the deprecated
              O(basic_auth_password) is set together with O(basic_auth_user).
        type: bool
        version_added: 3.1.0
    basic_auth_user:
        description:
            - The user for basic auth when Grafana connects to the datasource.
            - Only used when basic auth is enabled, see O(basic_auth).
        type: str
    with_credentials:
        description:
            - Whether credentials such as cookies or auth headers should be sent with
              cross-site requests.
        type: bool
        default: false
    is_default:
        description:
            - Make this datasource the default one of the organization.
            - Grafana makes the first datasource of an organization its default. The
              module sets this option again after creating such a datasource.
        type: bool
        default: false
    json_data:
        description:
            - Settings for the datasource, sent to Grafana as C(jsonData).
            - The keys depend on the datasource type. Use the same names Grafana uses
              in its API, provisioning files, and plugin documentation, for example
              C(timeInterval) or C(tlsSkipVerify). Keys are not converted or checked.
            - Keys are merged into the existing C(jsonData) of the datasource. Keys left
              out keep their current value. To change a value, set its key again.
            - Keys set here take precedence over values built from deprecated options,
              including their defaults. See the notes.
            - Do not put secrets here. Use O(secure_json_data) instead.
            - The alias O(additional_json_data) is deprecated and will be removed in
              community.grafana 4.0.0.
        type: dict
        default: {}
        aliases:
            - additional_json_data
        version_added: 3.1.0
    secure_json_data:
        description:
            - Secret settings for the datasource, sent to Grafana as C(secureJsonData).
            - The keys depend on the datasource type, for example C(password),
              C(basicAuthPassword), C(httpHeaderValue1), or C(tlsClientKey).
            - Grafana encrypts these values and never returns them, so they cannot be
              compared on later runs. Only keys that are not yet set in Grafana are
              sent, unless O(enforce_secure_data=true). See the notes.
            - Secrets cannot be removed through the Grafana API. A key left out of
              this option keeps its current value, so an empty dict changes nothing.
              To clear one secret, set its key to an empty string and enable
              O(enforce_secure_data).
            - Keys set here take precedence over values built from deprecated options.
            - The alias O(additional_secure_json_data) is deprecated and will be removed
              in community.grafana 4.0.0.
        type: dict
        default: {}
        aliases:
            - additional_secure_json_data
        version_added: 3.1.0
    enforce_secure_data:
        description:
            - Whether to send every key of O(secure_json_data) to Grafana, including
              secrets that are already set.
            - If V(false), only secrets that are not set in Grafana yet are sent, so an
              existing secret is never changed.
            - If V(true), the task always reports C(changed=true) when any secret is
              given, since secrets cannot be compared.
        type: bool
        default: false

    # Deprecated options. These still work, but each one only sets a key that can
    # be set directly in json_data or secure_json_data.
    password:
        description:
            - The datasource password.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(password) instead.
        type: str
    basic_auth_password:
        description:
            - The datasource basic auth password.
            - If O(basic_auth) is not set, setting this option together with
              O(basic_auth_user) enables basic auth.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(basic_auth) and O(secure_json_data) key C(basicAuthPassword) instead.
        type: str
    tls_servername:
        description:
            - The server name used to verify the hostname on the returned certificate.
            - Only used when O(tls_client_cert) and O(tls_client_key) are set.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(serverName) instead.
        type: str
    tls_client_cert:
        description:
            - The client TLS certificate, as PEM text, not a path to a file.
            - Setting O(tls_client_cert) and O(tls_client_key) enables TLS client
              authentication. They must be set together.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(tlsClientCert) and O(json_data) key
              C(tlsAuth) instead.
        type: str
    tls_client_key:
        description:
            - The client TLS private key, as PEM text, not a path to a file.
            - Must be set together with O(tls_client_cert).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(tlsClientKey) instead.
        type: str
    tls_ca_cert:
        description:
            - The TLS CA certificate for self signed certificates, as PEM text, not a
              path to a file.
            - Mutually exclusive with O(tls_skip_verify).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(tlsCACert) and O(json_data) key
              C(tlsAuthWithCACert) instead.
        type: str
    tls_skip_verify:
        description:
            - Skip the TLS datasource certificate verification.
            - Mutually exclusive with O(tls_ca_cert).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(tlsSkipVerify) instead.
        type: bool
    time_interval:
        description:
            - Minimum group by interval for C(influxdb), C(elasticsearch) or C(prometheus) datasources,
              for example C(>10s).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(timeInterval) instead.
        type: str
    es_version:
        description:
            - Elasticsearch version, for O(ds_type=elasticsearch) only, for example V(7.10+) or V(56).
            - V(7.7+), V(7.10+) and V(8.0+) are sent as V(7.7.0), V(7.10.0) and V(8.0.0).
              Integer versions, used before Grafana 8, are sent as integers.
            - If not set, V(7.10+) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(esVersion) instead.
        type: str
    max_concurrent_shard_requests:
        description:
            - The max concurrent shard requests, for Elasticsearch 5.6 and later.
            - Not sent when O(es_version) is an integer below V(56).
            - If not set, V(256) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(maxConcurrentShardRequests) instead.
        type: int
    time_field:
        description:
            - Name of the time field in an Elasticsearch datasource, for example C(@timestamp).
            - If not set, V(@timestamp) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(timeField) instead.
        type: str
    interval:
        description:
            - For Elasticsearch datasources, the index pattern interval, for example V(Daily).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(interval) instead.
        type: str
    tsdb_version:
        description:
            - The OpenTSDB version.
            - Use V(1) for <=2.1, V(2) for ==2.2, V(3) for ==2.3.
            - If not set, V(1) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(tsdbVersion) instead.
        type: int
    tsdb_resolution:
        description:
            - The OpenTSDB time resolution, V(second) or V(millisecond).
            - If not set, V(second) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(tsdbResolution) instead, with V(1) for seconds
              or V(2) for milliseconds.
        type: str
    sslmode:
        description:
            - SSL mode for the C(postgres) datasource type.
            - If not set, V(disable) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(sslmode) instead.
        type: str
    trends:
        description:
            - Whether to use trends for the Zabbix datasource type.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(trends) instead.
        type: bool
    zabbix_user:
        description:
            - User for the Zabbix API.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(username) instead.
        type: str
    zabbix_password:
        description:
            - Password for the Zabbix API.
            - This option stores the password in plain text in C(jsonData), where any
              user who can read the datasource can see it.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(password) instead.
        type: str
    alertmanager_implementation:
        description:
            - The implementation to set for the alertmanager datasource type, for
              example V(prometheus), V(mimir) or V(cortex).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(implementation) instead.
        type: str
    alertmanager_handle_grafana_alerts:
        description:
            - Whether Grafana should send alerts to this alertmanager.
            - If not set, V(false) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(handleGrafanaManagedAlerts) instead.
        type: bool
    aws_auth_type:
        description:
            - Type of AWS authentication for the CloudWatch datasource type, for
              example V(keys), V(credentials), V(arn) or V(default).
            - If not set, V(keys) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(authType) instead.
        type: str
    aws_default_region:
        description:
            - AWS default region for the CloudWatch datasource type.
            - If not set, V(us-east-1) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(defaultRegion) instead.
        type: str
    aws_credentials_profile:
        description:
            - Profile for AWS credentials for the CloudWatch datasource type when
              O(aws_auth_type=credentials).
            - Sent as the datasource's C(database) field, and only when O(database)
              is not set.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(profile) instead.
        type: str
    aws_access_key:
        description:
            - AWS access key for the CloudWatch datasource type when O(aws_auth_type=keys).
            - Only used when O(aws_secret_key) is also set.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(accessKey) instead.
        type: str
    aws_secret_key:
        description:
            - AWS secret key for the CloudWatch datasource type when O(aws_auth_type=keys).
            - Only used when O(aws_access_key) is also set.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(secretKey) instead.
        type: str
    aws_assume_role_arn:
        description:
            - AWS IAM role ARN to assume for the CloudWatch datasource type when
              O(aws_auth_type=arn).
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(assumeRoleArn) instead.
        type: str
    aws_custom_metrics_namespaces:
        description:
            - Namespaces of custom metrics for the CloudWatch datasource type, as a
              comma separated string.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(customMetricsNamespaces) instead.
        type: str
    azure_cloud:
        description:
            - The national cloud for your Azure account, for example V(azuremonitor),
              V(chinaazuremonitor) or V(govazuremonitor).
            - If not set, V(azuremonitor) is used when the datasource is created
              or when any deprecated option is set. See the notes.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(cloudName) instead.
        type: str
    azure_tenant:
        description:
            - The directory or tenant ID for the Azure AD app registration to use for authentication.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(tenantId) instead.
        type: str
    azure_client:
        description:
            - The application or client ID for the Azure AD app registration to use for authentication.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(json_data) key C(clientId) instead.
        type: str
    azure_secret:
        description:
            - The application client secret for the Azure AD app registration to use for authentication.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
              Use O(secure_json_data) key C(clientSecret) instead.
        type: str

extends_documentation_fragment:
- community.grafana.basic_auth
- community.grafana.api_key
- community.grafana.org_resource

notes:
- Grafana encrypts secure data, so it cannot be compared on later runs. Because of
  this, a secret that is already set in Grafana is not updated unless
  O(enforce_secure_data=true). Secrets that are not set yet are always sent.
- With O(enforce_secure_data=true) the task always reports C(changed=true). You can
  manage the datasource in one task without O(enforce_secure_data), and update its
  secrets in a separate task or playbook that is only run when they change.
- Some deprecated options have a default, given in their description. It is
  only used when the datasource is created, or when any deprecated option is
  set, as the module did before these options were deprecated. A datasource
  managed with O(json_data) and O(secure_json_data) alone keeps its current
  values for these keys when it is updated. Keys set in O(json_data) always
  take precedence over values from deprecated options and their defaults.
- When authenticating with a user and password, the module switches the user's active
  organization in Grafana to O(org_id) or O(org_name). This change stays after the
  task ends and also affects the user's browser sessions.
"""

EXAMPLES = """
---
# Type-specific settings go in json_data, and secrets go in secure_json_data.
# Keys use the names from Grafana's API and the datasource plugin's documentation.
- name: Create elasticsearch datasource
  community.grafana.grafana_datasource:
    name: "datasource-elastic"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_id: 1
    ds_type: "elasticsearch"
    ds_url: "https://elastic.company.com:9200"
    database: "[logstash_]YYYY.MM.DD"
    basic_auth: true
    basic_auth_user: "grafana"
    json_data:
      esVersion: "8.0.0"
      timeField: "@timestamp"
      timeInterval: "1m"
      interval: "Daily"
      maxConcurrentShardRequests: 42
      tlsAuthWithCACert: true
    secure_json_data:
      basicAuthPassword: "{{ vault_elastic_password }}"
      tlsCACert: "{{ lookup('ansible.builtin.file', '/etc/ssl/certs/ca.pem') }}"

- name: Create influxdb datasource
  community.grafana.grafana_datasource:
    name: "datasource-influxdb"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_id: 1
    ds_type: "influxdb"
    ds_url: "https://influx.company.com:8086"
    database: "telegraf"
    json_data:
      timeInterval: ">10s"
      tlsAuthWithCACert: true
    secure_json_data:
      tlsCACert: "{{ lookup('ansible.builtin.file', '/etc/ssl/certs/ca.pem') }}"

- name: Create influxdbv2 datasource using flux
  community.grafana.grafana_datasource:
    name: "datasource-influxdb-flux"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_id: 1
    ds_type: "influxdb"
    ds_url: "https://influx.company.com:8086"
    json_data:
      version: "Flux"
      organization: "organization"
      defaultBucket: "bucket"
      tlsSkipVerify: false
    secure_json_data:
      token: "{{ vault_influx_token }}"

- name: Create postgres datasource
  community.grafana.grafana_datasource:
    name: "datasource-postgres"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_name: "Engineering"
    ds_type: "grafana-postgresql-datasource"
    ds_url: "postgres.company.com:5432"
    user: "postgres"
    json_data:
      database: "db"
      sslmode: "verify-full"
      postgresVersion: 1200
      timescaledb: false
    secure_json_data:
      password: "{{ vault_postgres_password }}"

# CloudWatch does not use a datasource URL.
- name: Create cloudwatch datasource
  community.grafana.grafana_datasource:
    name: "datasource-cloudwatch"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_id: 1
    ds_type: "cloudwatch"
    json_data:
      authType: "keys"
      defaultRegion: "us-west-1"
      customMetricsNamespaces: "n1,n2"
    secure_json_data:
      accessKey: "{{ vault_aws_access_key }}"
      secretKey: "{{ vault_aws_secret_key }}"

# Any installed datasource plugin can be used, by its plugin ID.
- name: Create thruk datasource
  community.grafana.grafana_datasource:
    name: "datasource-thruk"
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_id: 1
    ds_type: "sni-thruk-datasource"
    ds_url: "https://thruk.company.com/sitename/thruk"
    basic_auth: true
    basic_auth_user: "thruk-user"
    secure_json_data:
      basicAuthPassword: "{{ vault_thruk_password }}"

- name: Create loki datasource with a fixed uid
  community.grafana.grafana_datasource:
    name: "datasource-loki"
    uid: "loki-main"
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    ds_type: "loki"
    ds_url: "http://loki.company.com:3100"
    json_data:
      maxLines: 1000
  register: loki

- name: Show the datasource as Grafana reports it
  ansible.builtin.debug:
    msg: "{{ loki.datasource.name }} has uid {{ loki.datasource.uid }}"

# The datasource is found by its uid, so it is renamed.
- name: Rename the loki datasource
  community.grafana.grafana_datasource:
    name: "loki"
    uid: "loki-main"
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    ds_type: "loki"

# jsonData keys that are not set keep their current value, so maxLines is kept.
- name: Change one setting of the loki datasource
  community.grafana.grafana_datasource:
    name: "loki"
    uid: "loki-main"
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    ds_type: "loki"
    json_data:
      timeout: 60

- name: Delete a datasource
  community.grafana.grafana_datasource:
    name: "loki"
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    state: absent

# Handling secure data, workflow example.
# This creates the datasource with its secrets. On later runs, it updates
# everything but the secrets that are already set, so the task reports
# changed=false when nothing else changed.
- name: Create prometheus datasource
  community.grafana.grafana_datasource:
    name: openshift_prometheus
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    ds_type: prometheus
    ds_url: https://openshift-monitoring.company.com
    access: proxy
    json_data:
      tlsSkipVerify: true
      httpHeaderName1: "Authorization"
    secure_json_data:
      httpHeaderValue1: "Bearer {{ vault_prometheus_token }}"

# In a separate task, or even a separate play, you can then force the secure
# data to be updated, for example when the token is rotated. This task always
# reports changed=true.
- name: Update prometheus datasource secure data
  community.grafana.grafana_datasource:
    name: openshift_prometheus
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ vault_grafana_api_key }}"
    ds_type: prometheus
    ds_url: https://openshift-monitoring.company.com
    access: proxy
    json_data:
      tlsSkipVerify: true
      httpHeaderName1: "Authorization"
    secure_json_data:
      httpHeaderValue1: "Bearer {{ vault_prometheus_token }}"
    enforce_secure_data: true
"""

RETURN = """
---
datasource:
  description:
    - The datasource as Grafana reports it after the task, from
      C(GET /api/datasources/uid/<uid>).
    - The fields depend on the Grafana version and the datasource type.
    - Secret values are never returned by Grafana. C(secureJsonFields) only lists
      which secrets are set.
    - Values that may be secrets are replaced by V(SENSITIVE). This covers the old
      C(password) and C(basicAuthPassword) fields, and C(jsonData) keys whose
      names suggest a secret, such as C(password), C(secret), C(token) or C(apiKey).
      A username and password in C(url) are each replaced by C(****).
    - In check mode, the datasource as it would be after the task. Fields that
      only Grafana sets, such as C(id) and C(version), are missing when the
      datasource would be created.
    - V(null) when O(state=absent).
  returned: always
  type: dict
  sample:
    access: proxy
    apiVersion: ""
    basicAuth: true
    basicAuthUser: grafana
    database: "[logstash_]YYYY.MM.DD"
    id: 12
    isDefault: false
    jsonData:
      esVersion: "8.0.0"
      interval: Daily
      maxConcurrentShardRequests: 42
      timeField: "@timestamp"
      timeInterval: 1m
      tlsAuthWithCACert: true
    name: datasource-elastic
    orgId: 1
    readOnly: false
    secureJsonFields:
      basicAuthPassword: true
      tlsCACert: true
    type: elasticsearch
    typeLogoUrl: public/app/plugins/datasource/elasticsearch/img/elasticsearch.svg
    uid: d9e2b3c4-5f6a-4b7c-8d9e-0f1a2b3c4d5e
    url: https://elastic.company.com:9200
    user: ""
    version: 3
    withCredentials: false
  contains:
    id:
      description: The numeric ID of the datasource. Prefer RV(datasource.uid) to refer to it.
      type: int
      sample: 12
    uid:
      description: The unique identifier of the datasource.
      type: str
      sample: d9e2b3c4-5f6a-4b7c-8d9e-0f1a2b3c4d5e
    orgId:
      description: The ID of the organization the datasource belongs to.
      type: int
      sample: 1
    name:
      description: The name of the datasource.
      type: str
      sample: datasource-elastic
    type:
      description: The plugin ID of the datasource type.
      type: str
      sample: elasticsearch
    access:
      description: The access mode, V(proxy) or V(direct).
      type: str
      sample: proxy
    url:
      description: The URL of the datasource.
      type: str
      sample: https://elastic.company.com:9200
    user:
      description: The user the datasource logs in with.
      type: str
      sample: ""
    database:
      description: The database of the datasource.
      type: str
      sample: "[logstash_]YYYY.MM.DD"
    basicAuth:
      description: Whether basic auth is used to connect to the datasource.
      type: bool
      sample: true
    basicAuthUser:
      description: The basic auth user.
      type: str
      sample: grafana
    withCredentials:
      description: Whether credentials are sent with cross-site requests.
      type: bool
      sample: false
    isDefault:
      description: Whether this is the default datasource of the organization.
      type: bool
      sample: false
    jsonData:
      description: The settings of the datasource. The keys depend on its type.
      type: dict
      sample:
        timeField: "@timestamp"
        tlsAuthWithCACert: true
    secureJsonFields:
      description:
        - The names of the secrets that are set, each with the value V(true).
        - Secret values are never returned.
      type: dict
      sample:
        basicAuthPassword: true
    version:
      description: Incremented by Grafana each time the datasource is updated.
      type: int
      sample: 3
    readOnly:
      description: Whether the datasource is provisioned from a file and cannot be changed through the API.
      type: bool
      sample: false
msg:
  description:
    - What the module did.
    - One of C(Datasource <name> created), C(Datasource <name> updated),
      C(Datasource <name> unchanged), C(Datasource <name> deleted.) or
      C(Datasource <name> does not exist.).
  returned: always
  type: str
  sample: Datasource datasource-elastic updated
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils.api_clients._datasource import (
    DatasourceAPI,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    OrgResource,
    RestApiClient,
)
from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    sanitize_datasource,
)
from ansible_collections.community.grafana.plugins.module_utils import base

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


class DeprecatedOptionsMixin:
    """
    Turns the options deprecated in community.grafana 3.1.0 into payload values.

    Every method here can be removed in 4.0.0, together with this class's place
    in DatasourceModule's bases, the call in DatasourceModule.get_desired_state,
    and the deprecated options in setup_module_object.

    Each helper returns a tuple of three dicts: top level fields, jsonData keys,
    and secureJsonData keys. Keys whose value is None are dropped.

    The deprecated options have no default in the argument spec, so that a
    datasource managed with json_data and secure_json_data does not get their
    defaults written over its own values. Their old defaults, in DEFAULTS, are
    used only when the datasource is created or when any deprecated option is
    set, which is when the old module would have sent them.
    """

    # Defaults that change the payload. Options whose old default was an empty
    # string or false, and that only add a key when truthy, are not listed.
    DEFAULTS = {
        "es_version": "7.10+",
        "max_concurrent_shard_requests": 256,
        "time_field": "@timestamp",
        "tsdb_version": 1,
        "tsdb_resolution": "second",
        "sslmode": "disable",
        "alertmanager_handle_grafana_alerts": False,
        "aws_auth_type": "keys",
        "aws_default_region": "us-east-1",
        "azure_cloud": "azuremonitor",
    }

    # Every deprecated option, for the argument spec and to tell whether the
    # user set any of them.
    DEPRECATED_OPTIONS = dict(
        password=dict(type="str", no_log=True),
        basic_auth_password=dict(type="str", no_log=True),
        tls_servername=dict(type="str"),
        tls_client_cert=dict(type="str", no_log=True),
        tls_client_key=dict(type="str", no_log=True),
        tls_ca_cert=dict(type="str", no_log=True),
        tls_skip_verify=dict(type="bool"),
        time_interval=dict(type="str"),
        es_version=dict(type="str"),
        max_concurrent_shard_requests=dict(type="int"),
        time_field=dict(type="str"),
        interval=dict(type="str"),
        tsdb_version=dict(type="int"),
        tsdb_resolution=dict(type="str"),
        sslmode=dict(type="str"),
        trends=dict(type="bool"),
        zabbix_user=dict(type="str"),
        zabbix_password=dict(type="str", no_log=True),
        alertmanager_implementation=dict(type="str"),
        alertmanager_handle_grafana_alerts=dict(type="bool"),
        aws_auth_type=dict(type="str"),
        aws_default_region=dict(type="str"),
        aws_credentials_profile=dict(type="str"),
        aws_access_key=dict(type="str", no_log=True),
        aws_secret_key=dict(type="str", no_log=True),
        aws_assume_role_arn=dict(type="str"),
        aws_custom_metrics_namespaces=dict(type="str"),
        azure_cloud=dict(type="str"),
        azure_tenant=dict(type="str"),
        azure_client=dict(type="str"),
        azure_secret=dict(type="str", no_log=True),
    )

    ES_VERSION_MAPPING = {
        "7.7+": "7.7.0",
        "7.10+": "7.10.0",
        "8.0+": "8.0.0",
    }

    def get_deprecated_payload(self):
        self._use_deprecated_defaults = self.datasource is None or any(
            self.params.get(option) is not None for option in self.DEPRECATED_OPTIONS
        )
        self._deprecated_params = dict(self.params)
        if self._use_deprecated_defaults:
            for option, default in self.DEFAULTS.items():
                if self._deprecated_params.get(option) is None:
                    self._deprecated_params[option] = default

        top_level, json_data, secure_json_data = {}, {}, {}
        for helper in (
            self._deprecated_auth_options,
            self._deprecated_tls_options,
            self._deprecated_type_options,
        ):
            top, json, secure = helper()
            top_level.update(top)
            json_data.update(json)
            secure_json_data.update(secure)

        return (
            self._drop_none(top_level),
            self._drop_none(json_data),
            self._drop_none(secure_json_data),
        )

    @staticmethod
    def _drop_none(data):
        return {k: v for k, v in data.items() if v is not None}

    def _deprecated_auth_options(self):
        top, secure = {}, {}
        if self._deprecated_params.get("password"):
            secure["password"] = self._deprecated_params["password"]

        if self._deprecated_params.get("basic_auth_password"):
            secure["basicAuthPassword"] = self._deprecated_params["basic_auth_password"]
            # Before basic_auth existed, setting both options turned basic auth on.
            if (
                self._deprecated_params.get("basic_auth_user")
                and self._deprecated_params.get("basic_auth") is None
            ):
                top["basicAuth"] = True

        return top, {}, secure

    def _deprecated_tls_options(self):
        json, secure = {}, {}
        p = self._deprecated_params

        # The deprecated TLS options describe the whole TLS state, as they did
        # before they were deprecated: an option that is left out turns its
        # setting off. jsonData is merged on update, so the flags are written
        # as false, not left out, or a setting removed from the task would stay
        # on in Grafana.
        if self._use_deprecated_defaults:
            json["tlsAuth"] = False
            json["tlsAuthWithCACert"] = False
            json["tlsSkipVerify"] = False

        if p.get("tls_client_cert") and p.get("tls_client_key"):
            json["tlsAuth"] = True
            json["serverName"] = p.get("tls_servername")
            secure["tlsClientCert"] = p["tls_client_cert"]
            secure["tlsClientKey"] = p["tls_client_key"]

        if p.get("tls_ca_cert"):
            json["tlsAuthWithCACert"] = True
            secure["tlsCACert"] = p["tls_ca_cert"]

        if p.get("tls_skip_verify"):
            json["tlsSkipVerify"] = True

        return {}, json, secure

    def _deprecated_type_options(self):
        ds_type = self._deprecated_params.get("ds_type")
        top, json, secure = {}, {}, {}

        if ds_type in ("elasticsearch", "influxdb", "prometheus"):
            json["timeInterval"] = self._deprecated_params.get("time_interval")

        type_helpers = {
            "elasticsearch": self._deprecated_elasticsearch_options,
            "opentsdb": self._deprecated_opentsdb_options,
            "postgres": self._deprecated_postgres_options,
            "alexanderzobnin-zabbix-datasource": self._deprecated_zabbix_options,
            "alertmanager": self._deprecated_alertmanager_options,
            "cloudwatch": self._deprecated_cloudwatch_options,
            "grafana-azure-monitor-datasource": self._deprecated_azure_options,
        }
        if ds_type in type_helpers:
            t, j, s = type_helpers[ds_type]()
            top.update(t)
            json.update(j)
            secure.update(s)

        return top, json, secure

    def _deprecated_elasticsearch_options(self):
        p = self._deprecated_params
        json = {
            "timeField": p.get("time_field"),
            "maxConcurrentShardRequests": p.get("max_concurrent_shard_requests"),
            "interval": p.get("interval") or None,
        }

        es_version = p.get("es_version")
        if es_version is not None:
            # Grafana < 8 used integers like 56, later versions use semver.
            try:
                es_version = int(es_version)
                if es_version < 56:
                    json.pop("maxConcurrentShardRequests")
            except ValueError:
                es_version = self.ES_VERSION_MAPPING.get(es_version, es_version)
        json["esVersion"] = es_version

        return {}, json, {}

    def _deprecated_opentsdb_options(self):
        resolution = self._deprecated_params.get("tsdb_resolution")
        if resolution is not None:
            resolution = 2 if resolution == "millisecond" else 1
        json = {
            "tsdbVersion": self._deprecated_params.get("tsdb_version"),
            "tsdbResolution": resolution,
        }
        return {}, json, {}

    def _deprecated_postgres_options(self):
        return {}, {"sslmode": self._deprecated_params.get("sslmode")}, {}

    def _deprecated_zabbix_options(self):
        p = self._deprecated_params
        json = {
            "trends": True if p.get("trends") else None,
            "username": p.get("zabbix_user"),
            # The old behavior sent the password in plain jsonData.
            "password": p.get("zabbix_password"),
        }
        return {}, json, {}

    def _deprecated_alertmanager_options(self):
        p = self._deprecated_params
        json = {
            "implementation": p.get("alertmanager_implementation"),
            "handleGrafanaManagedAlerts": p.get("alertmanager_handle_grafana_alerts"),
        }
        return {}, json, {}

    def _deprecated_cloudwatch_options(self):
        p = self._deprecated_params
        top = {"database": p.get("aws_credentials_profile") or None}
        json = {
            "authType": p.get("aws_auth_type"),
            "defaultRegion": p.get("aws_default_region"),
            "customMetricsNamespaces": p.get("aws_custom_metrics_namespaces") or None,
            "assumeRoleArn": p.get("aws_assume_role_arn") or None,
        }
        secure = {}
        if p.get("aws_access_key") and p.get("aws_secret_key"):
            secure["accessKey"] = p["aws_access_key"]
            secure["secretKey"] = p["aws_secret_key"]
        return top, json, secure

    def _deprecated_azure_options(self):
        p = self._deprecated_params
        json = {
            "tenantId": p.get("azure_tenant"),
            "clientId": p.get("azure_client"),
            "cloudName": p.get("azure_cloud"),
            # The old module always sent this placeholder.
            "clientsecret": "clientsecret" if self._use_deprecated_defaults else None,
        }
        secure = {"clientSecret": p.get("azure_secret") or None}
        return {}, json, secure


class DatasourceModule(DeprecatedOptionsMixin, GrafanaRestModule):
    def __init__(self, module):
        super().__init__(module)
        self.api = DatasourceAPI(self.client)
        self.datasource = self.get_datasource()

    def get_datasource(self):
        """
        Return the existing datasource, or None if it does not exist.

        When O(uid) is set it is the first thing used to find the datasource, so a
        datasource with the same name but another uid is not matched.
        """
        uid = self.params.get("uid")
        name = self.params.get("name")
        state = self.params.get("state")
        if uid:
            datasource = self.api.get_by_uid(uid)
            if datasource:
                return datasource

            # With state=absent, a datasource found by name that has another uid
            # is not the one the user asked to delete.
            if state == "absent":
                return None

            if not name and state == "present":
                self.module.fail_json(
                    msg=(
                        f"Could not find a datasource with the UID {uid}, so the name "
                        "option must be provided to create a new datasource."
                    )
                )

        return self.api.get_by_name(name) if name else None

    def create_datasource(self):
        """Create the datasource and return it as Grafana now reports it."""
        payload = self.get_desired_state()
        response = self.api.create(payload)
        self.datasource = self.api.get_by_uid(response["datasource"]["uid"])

        # Grafana makes the first datasource of an organization the default one,
        # whatever isDefault says, so set it again if needed.
        if self.datasource.get("isDefault") != payload.get("isDefault", False):
            self.update_datasource()
        return self.datasource

    def update_datasource(self, payload=None):
        """Update the datasource and return it as Grafana now reports it."""
        if payload is None:
            payload = self.get_update_payload()
        uid = self.datasource["uid"]
        self.api.update(uid, payload)
        self.datasource = self.api.get_by_uid(uid)
        return self.datasource

    def delete_datasource(self):
        self.api.delete(self.datasource["uid"])

    # Payloads

    def get_desired_state(self):
        """
        The datasource fields the user asked for, built from the module params.

        Fields the user did not set are left out, so that on update they keep
        their current value in Grafana. Keys in json_data and secure_json_data
        take precedence over values built from deprecated options.
        """
        p = self.params
        desired = {
            "name": p.get("name"),
            "uid": p.get("uid"),
            "type": p.get("ds_type"),
            "access": p.get("access"),
            "url": p.get("ds_url"),
            "database": p.get("database"),
            "user": p.get("user"),
            "basicAuth": p.get("basic_auth"),
            "basicAuthUser": p.get("basic_auth_user"),
            "withCredentials": p.get("with_credentials"),
            "isDefault": p.get("is_default"),
        }
        desired = {k: v for k, v in desired.items() if v is not None}

        deprecated_top, deprecated_json, deprecated_secure = (
            self.get_deprecated_payload()
        )
        for key, value in deprecated_top.items():
            if desired.get(key) in (None, ""):
                desired[key] = value

        desired["jsonData"] = dict(deprecated_json, **(p.get("json_data") or {}))
        desired["secureJsonData"] = dict(
            deprecated_secure, **(p.get("secure_json_data") or {})
        )
        return desired

    def get_update_payload(self, existing=None):
        """
        Body for PUT /api/datasources/uid/<uid>.

        existing defaults to the datasource found when the module started.

        Grafana's update replaces the whole datasource, so the payload starts from
        the existing datasource and applies the desired state on top. jsonData is
        merged key by key, so keys the user did not set are kept.
        """
        if existing is None:
            existing = self.datasource
        desired = self.get_desired_state()

        payload = {k: existing[k] for k in WRITABLE_FIELDS if k in existing}
        for key, value in desired.items():
            if key not in ("uid", "jsonData", "secureJsonData"):
                payload[key] = value

        payload["type"] = self._match_existing_type(
            payload.get("type"), existing.get("type")
        )
        payload["jsonData"] = dict(
            existing.get("jsonData") or {}, **desired["jsonData"]
        )

        # The uid cannot change on update. version turns on Grafana's check that
        # nobody else changed the datasource since it was read.
        payload["uid"] = existing["uid"]
        if "version" in existing:
            payload["version"] = existing["version"]

        secure_json_data = self._secure_json_data_to_send(
            desired["secureJsonData"], existing
        )
        if secure_json_data:
            payload["secureJsonData"] = secure_json_data
        return payload

    @staticmethod
    def _match_existing_type(desired_type, existing_type):
        """Keep the existing type if the user gave an older name for it."""
        if RENAMED_TYPES.get(desired_type) == existing_type:
            return existing_type
        return desired_type

    def _secure_json_data_to_send(self, desired_secure, existing):
        """
        Grafana never returns secret values, so they cannot be compared.

        With enforce_secure_data, every secret is sent. Otherwise only secrets that
        are not set in Grafana yet are sent, which cannot overwrite anything.
        """
        if self.params.get("enforce_secure_data"):
            return dict(desired_secure)
        already_set = existing.get("secureJsonFields") or {}
        return {k: v for k, v in desired_secure.items() if not already_set.get(k)}

    # Comparison and diffs. Secret values never appear in a diff, only key names.

    @staticmethod
    def _diff_view(datasource):
        view = {k: datasource.get(k) for k in WRITABLE_FIELDS if k in datasource}
        if "uid" in datasource:
            view["uid"] = datasource["uid"]
        secret_keys = set(datasource.get("secureJsonData") or {})
        secret_keys.update(
            k for k, v in (datasource.get("secureJsonFields") or {}).items() if v
        )
        view["secureJsonFields"] = sorted(secret_keys)
        return view

    def get_update_diff(self, updated):
        """
        Compare the existing datasource with what an update would write.

        Returns (changed, diff). changed is True when any field would change, or
        when secrets would be sent, since those cannot be compared.

        The comparison uses the real values. The diff has secret looking values
        replaced, so a change to one of them shows as changed with no visible
        difference.
        """
        if not self.datasource:
            return True, self.get_diff(None, updated)

        before = self._diff_view(self.datasource)
        after = self._diff_view(
            dict(updated, secureJsonFields=self.datasource.get("secureJsonFields"))
        )
        for view in (before, after):
            view["jsonData"] = view.get("jsonData") or {}

        changed = before != after or bool(updated.get("secureJsonData"))
        diff = {
            "before": sanitize_datasource(before),
            "after": sanitize_datasource(after),
        }
        return changed, diff

    @classmethod
    def get_diff(cls, before, after):
        """
        A diff between two datasources, or None for one that does not exist.

        Either side can be a datasource from Grafana or a payload.
        """
        return {
            "before": sanitize_datasource(cls._diff_view(before)) if before else None,
            "after": sanitize_datasource(cls._diff_view(after)) if after else None,
        }


def setup_module_object():
    argument_spec = base.grafana_argument_spec()

    argument_spec.update(RestApiClient.argument_spec())
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(
        name=dict(type="str"),
        uid=dict(type="str"),
        ds_type=dict(type="str"),
        ds_url=dict(type="str"),
        access=dict(default="proxy", choices=["proxy", "direct"]),
        database=dict(type="str", default=""),
        user=dict(default="", type="str"),
        basic_auth=dict(type="bool"),
        basic_auth_user=dict(type="str"),
        with_credentials=dict(default=False, type="bool"),
        is_default=dict(default=False, type="bool"),
        json_data=dict(
            type="dict",
            default={},
            aliases=["additional_json_data"],
            deprecated_aliases=[
                dict(
                    name="additional_json_data",
                    version="4.0.0",
                    collection_name="community.grafana",
                )
            ],
        ),
        secure_json_data=dict(
            type="dict",
            default={},
            no_log=True,
            aliases=["additional_secure_json_data"],
            deprecated_aliases=[
                dict(
                    name="additional_secure_json_data",
                    version="4.0.0",
                    collection_name="community.grafana",
                )
            ],
        ),
        enforce_secure_data=dict(type="bool", default=False),
    )

    # Deprecated options, removed in 4.0.0. Their values are turned into payload
    # keys by DeprecatedOptionsMixin.
    for option, spec in DeprecatedOptionsMixin.DEPRECATED_OPTIONS.items():
        argument_spec[option] = dict(
            spec,
            removed_in_version="4.0.0",
            removed_from_collection="community.grafana",
        )

    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_together=RestApiClient.required_together()
        + [
            # deprecated options
            ["tls_client_cert", "tls_client_key"],
        ],
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive()
        + [
            # deprecated options
            ["tls_ca_cert", "tls_skip_verify"],
        ],
        required_one_of=[["name", "uid"]],
        required_if=[
            ["state", "present", ["ds_type"]],
        ],
    )
    return module


def do_present_state(dm, result, module):
    if not dm.datasource:
        desired = dm.get_desired_state()
        result["changed"] = True
        result["msg"] = f"Datasource {desired.get('name')} created"
        if module.check_mode:
            datasource = desired
        else:
            datasource = dm.create_datasource()
        result["diff"] = dm.get_diff(None, datasource)

    else:
        # Grafana 13 cannot change the uid of a datasource, and earlier versions
        # do not agree on how to do it, so a different uid is an error instead of
        # being ignored.
        uid = module.params.get("uid")
        if uid and uid != dm.datasource.get("uid"):
            module.fail_json(
                msg=(
                    f"Datasource {dm.datasource.get('name')} has the uid "
                    f"{dm.datasource.get('uid')}, not {uid}. The uid of an existing "
                    "datasource cannot be changed. Delete the datasource and create "
                    "it again to use another uid."
                ),
                datasource=sanitize_datasource(dm.datasource),
            )

        updated = dm.get_update_payload()
        change_required, diff = dm.get_update_diff(updated)
        datasource = dm.datasource
        if change_required:
            result["changed"] = True
            result["msg"] = f"Datasource {dm.datasource.get('name')} updated"
            result["diff"] = diff
            if module.check_mode:
                datasource = dict(dm.datasource, **updated)
            else:
                datasource = dm.update_datasource(updated)
        else:
            result["msg"] = f"Datasource {dm.datasource.get('name')} unchanged"

    result["datasource"] = sanitize_datasource(datasource)


def do_absent_state(dm, result, module):
    result["datasource"] = None
    if not dm.datasource:
        uid = module.params.get("uid")
        if uid:
            result["msg"] = f"Datasource with uid {uid} does not exist."
        else:
            result["msg"] = f"Datasource {module.params['name']} does not exist."
        return

    result["changed"] = True
    result["msg"] = f"Datasource {dm.datasource.get('name')} deleted."
    result["diff"] = dm.get_diff(dm.datasource, None)
    if not module.check_mode:
        dm.delete_datasource()


def main():
    module = setup_module_object()
    result = {"changed": False}

    state = module.params["state"]
    with handle_api_errors(module):
        dm = DatasourceModule(module)
        if state == "present":
            do_present_state(dm, result, module)
        else:
            do_absent_state(dm, result, module)

    module.exit_json(**result)


if __name__ == "__main__":
    main()
