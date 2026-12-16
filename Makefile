# Run the tests against a single ansible-core version.
#
#   make lint                               # black and ansible-lint, as in CI
#
#   make units                              # defaults from noxfile.py
#   make units ANSIBLE=2.20                 # another ansible-core version
#   make units ANSIBLE=devel PYTHON=3.14    # another Python version too
#
#   make sanity                             # newest ansible-core (max_version)
#   make sanity ANSIBLE=milestone           # another ansible-core version
#
#   make integration                        # all targets, newest ansible-core
#   make integration TARGETS=grafana_team   # some targets
#   make integration TARGETS="-vv grafana_team"   # more verbose playbooks
#   make integration ANSIBLE=devel GRAFANA_VERSION=10.4.19
#   make integration CHANGED=true           # only targets affected vs. main
#
#   make molecule                           # needs Grafana on localhost:3000
#
# ANSIBLE and PYTHON are optional; when unset, the coverage session in
# noxfile.py falls back to max_version in antsibull-nox.toml and Python 3.13.
# Sanity tests choose their own Python version. Integration accepts the
# ansible-core versions in .github/versions/ansible-nox.json.
#
# Requires the tools in requirements-dev.txt, and docker or podman.
# Coverage XML is written to coverage-reports/.
# Integration tests start a fresh Grafana container each run and leave it
# running afterwards. To run Grafana by hand, see docs/local-development.md.

NOX ?= nox

# Newest ansible-core the nox sessions cover, from antsibull-nox.toml.
MAX_ANSIBLE := $(shell sed -n 's/^max_version = "\(.*\)"/\1/p' antsibull-nox.toml | head -n 1)

.PHONY: lint
lint:
	$(NOX) -e lint ansible-lint

.PHONY: units
units:
	rm -rf coverage-reports
	UNITS_COVERAGE_ANSIBLE=$(ANSIBLE) UNITS_COVERAGE_PYTHON=$(PYTHON) $(NOX) -e ansible-test-units-coverage

.PHONY: sanity
sanity:
	$(NOX) -e ansible-test-sanity-$(or $(ANSIBLE),$(MAX_ANSIBLE))

.PHONY: integration
integration:
	GRAFANA_VERSION=$(GRAFANA_VERSION) ANTSIBULL_CHANGE_DETECTION=$(CHANGED) \
		$(NOX) -e ansible-test-integration-$(or $(ANSIBLE),$(MAX_ANSIBLE)) \
		$(if $(TARGETS),-- $(TARGETS))

.PHONY: molecule
molecule:
	$(NOX) -e molecule
