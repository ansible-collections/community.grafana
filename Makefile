# Run the unit tests with coverage against a single ansible-core version.
#
#   make units                              # defaults from noxfile.py
#   make units ANSIBLE=2.20                 # another ansible-core version
#   make units ANSIBLE=devel PYTHON=3.14    # another Python version too
#
# ANSIBLE and PYTHON are optional; when unset, the coverage session in
# noxfile.py falls back to max_version in antsibull-nox.toml and Python 3.13.
#
# Requires the tools in requirements-dev.txt, and docker or podman.
# Coverage XML is written to coverage-reports/.

NOX ?= nox

.PHONY: units
units:
	rm -rf coverage-reports
	UNITS_COVERAGE_ANSIBLE=$(ANSIBLE) UNITS_COVERAGE_PYTHON=$(PYTHON) $(NOX) -e ansible-test-units-coverage
