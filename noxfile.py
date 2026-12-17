# The following metadata allows Python runners and nox to install the required
# dependencies for running this Python script:
#
# /// script
# dependencies = ["nox>=2025.02.09", "antsibull-nox"]
# ///

import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

import nox

# We try to import antsibull-nox, and if that doesn't work, provide a more useful
# error message to the user.
try:
    import antsibull_nox
except ImportError:
    print("You need to install antsibull-nox in the same Python environment as nox.")
    sys.exit(1)


antsibull_nox.load_antsibull_nox_toml()

REPO_ROOT = Path(__file__).parent.resolve()


# Default versions for the custom sessions below. Each session can override
# them with environment variables (see the comment above each session).
# The default ansible-core is the newest one the unit test sessions cover
# (max_version in antsibull-nox.toml).
with open(REPO_ROOT / "antsibull-nox.toml", "rb") as f:
    DEFAULT_ANSIBLE_CORE_VERSION = tomllib.load(f)["sessions"]["ansible_test_units"][
        "max_version"
    ]
DEFAULT_PYTHON_VERSION = "3.13"
DEFAULT_GRAFANA_VERSION = "12.0.2"


# antsibull-nox runs ansible-test in a temporary copy of the collection that is
# deleted when nox exits, so copy the coverage XML reports back into the
# repository before that happens. The callback runs inside the temporary copy.
COVERAGE_REPORTS_DIR = REPO_ROOT / "coverage-reports"
COVERAGE_SESSION = "ansible-test-units-coverage"


def _report_and_copy_coverage() -> None:
    # Print a coverage summary to the terminal. The callback gets no nox session,
    # so call the ansible-test installed in the session's virtualenv directly.
    ansible_test = REPO_ROOT / ".nox" / COVERAGE_SESSION / "bin" / "ansible-test"
    if ansible_test.exists():
        subprocess.run(
            [
                str(ansible_test),
                "coverage",
                "report",
                "--requirements",
                "--omit",
                "tests/*",
                "--show-missing",
            ],
            check=True,
        )
    else:
        print(f"Cannot find {ansible_test}; skipping the coverage summary.")

    COVERAGE_REPORTS_DIR.mkdir(exist_ok=True)
    for report in Path("tests/output/reports").glob("coverage*.xml"):
        shutil.copy2(report, COVERAGE_REPORTS_DIR / report.name)


# The ansible-core and Python versions for the coverage session can be overridden
# with the UNITS_COVERAGE_ANSIBLE and UNITS_COVERAGE_PYTHON environment variables.
# Unset or empty values fall back to DEFAULT_ANSIBLE_CORE_VERSION and
# DEFAULT_PYTHON_VERSION.
COVERAGE_ANSIBLE_CORE_VERSION = (
    os.environ.get("UNITS_COVERAGE_ANSIBLE") or DEFAULT_ANSIBLE_CORE_VERSION
)
COVERAGE_PYTHON_VERSION = (
    os.environ.get("UNITS_COVERAGE_PYTHON") or DEFAULT_PYTHON_VERSION
)

antsibull_nox.add_ansible_test_session(
    name=COVERAGE_SESSION,
    description="Run unit tests with coverage, print a summary and write XML reports to coverage-reports/",
    ansible_test_params=[
        "units",
        "--color",
        "-v",
        "--docker",
        "--python",
        COVERAGE_PYTHON_VERSION,
        "--coverage",
    ],
    default=False,
    ansible_core_version=COVERAGE_ANSIBLE_CORE_VERSION,
    handle_coverage="always",
    callback_after=_report_and_copy_coverage,
)


# Integration tests need a running Grafana, reachable as http://grafana:3000/ on
# the container network GRAFANA_NETWORK. Before each run the session removes any
# existing Grafana container and starts a new one, so every run begins with an
# empty Grafana. The container is left running afterwards for inspection.
# GRAFANA_VERSION picks the Grafana image tag (default DEFAULT_GRAFANA_VERSION).
# CI runs these sessions too (see .github/workflows/ansible-test.yml).
#
# There is one session per ansible-core version in .github/versions/ansible-nox.json,
# named ansible-test-integration-<version>. Tests run on DEFAULT_PYTHON_VERSION.
# Arguments after `--` are passed to ansible-test, for example target names.
#
# With ANTSIBULL_CHANGE_DETECTION=true, ansible-test only runs the targets
# affected by changes compared to the base branch (ANTSIBULL_BASE_BRANCH, or
# development_branch in antsibull-nox.toml).
#
# CI does not use that on pull requests. It writes the changed files to a file
# instead, leaving out paths that ansible-test would otherwise map to every
# target (such as meta/runtime.yml), and names the file in
# ANSIBLE_TEST_CHANGED_FROM. ansible-test then runs only the targets affected by
# the listed files, and none when the list is empty.
ANSIBLE_TEST_CHANGED_FROM = os.environ.get("ANSIBLE_TEST_CHANGED_FROM")
GRAFANA_VERSION = os.environ.get("GRAFANA_VERSION") or DEFAULT_GRAFANA_VERSION
GRAFANA_CONTAINER = os.environ.get("GRAFANA_CONTAINER") or "community-grafana-test"
GRAFANA_NETWORK = os.environ.get("GRAFANA_NETWORK") or "community-grafana-test"
with open(REPO_ROOT / ".github" / "versions" / "ansible-nox.json", "rb") as f:
    INTEGRATION_ANSIBLE_CORE_VERSIONS = json.load(f)


def _start_fresh_grafana() -> None:
    engine = shutil.which("docker") or shutil.which("podman")
    if engine is None:
        raise RuntimeError("Neither docker nor podman was found.")

    def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            [engine, *args],
            check=check,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    image = f"docker.io/grafana/grafana:{GRAFANA_VERSION}"
    print(f"Starting a fresh {image} as {GRAFANA_CONTAINER}")
    run("rm", "-f", GRAFANA_CONTAINER, check=False)
    if run("network", "inspect", GRAFANA_NETWORK, check=False).returncode != 0:
        run("network", "create", GRAFANA_NETWORK)
    # Pull with output shown, so a slow first download is visible.
    subprocess.run([engine, "pull", image], check=True)
    run(
        "run",
        "-d",
        "--name",
        GRAFANA_CONTAINER,
        "--network",
        GRAFANA_NETWORK,
        "--network-alias",
        "grafana",
        "-p",
        "3000:3000",
        image,
    )

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(
                "http://localhost:3000/api/health", timeout=2
            ) as response:
                if response.status == 200:
                    print("Grafana is up.")
                    return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Grafana did not answer within 60 seconds.")


for _version in INTEGRATION_ANSIBLE_CORE_VERSIONS:
    antsibull_nox.add_ansible_test_session(
        name=f"ansible-test-integration-{_version}",
        description=f"Run integration tests with ansible-core {_version} against a fresh Grafana container",
        ansible_test_params=[
            "integration",
            "--color",
            "-v",
            "--docker",
            "default",
            "--docker-network",
            GRAFANA_NETWORK,
            "--python",
            DEFAULT_PYTHON_VERSION,
            *(
                ["--changed-from", ANSIBLE_TEST_CHANGED_FROM]
                if ANSIBLE_TEST_CHANGED_FROM
                else []
            ),
        ],
        default=False,
        ansible_core_version=_version,
        handle_coverage="never",
        callback_before=_start_fresh_grafana,
        support_cd=True,
    )


# Allow to run the noxfile with `python noxfile.py`, `pipx run noxfile.py`, or similar.
# Requires nox >= 2025.02.09
if __name__ == "__main__":
    nox.main()
