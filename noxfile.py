# The following metadata allows Python runners and nox to install the required
# dependencies for running this Python script:
#
# /// script
# dependencies = ["nox>=2025.02.09", "antsibull-nox"]
# ///

import os
import shutil
import subprocess
import sys
import tomllib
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


# antsibull-nox runs ansible-test in a temporary copy of the collection that is
# deleted when nox exits, so copy the coverage XML reports back into the
# repository before that happens. The callback runs inside the temporary copy.
REPO_ROOT = Path(__file__).parent.resolve()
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
# Unset or empty values fall back to the newest ansible-core the unit test
# sessions cover (max_version in antsibull-nox.toml) and Python 3.13.
with open(REPO_ROOT / "antsibull-nox.toml", "rb") as f:
    _UNITS_MAX_VERSION = tomllib.load(f)["sessions"]["ansible_test_units"][
        "max_version"
    ]

COVERAGE_ANSIBLE_CORE_VERSION = (
    os.environ.get("UNITS_COVERAGE_ANSIBLE") or _UNITS_MAX_VERSION
)
COVERAGE_PYTHON_VERSION = os.environ.get("UNITS_COVERAGE_PYTHON") or "3.13"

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


# Allow to run the noxfile with `python noxfile.py`, `pipx run noxfile.py`, or similar.
# Requires nox >= 2025.02.09
if __name__ == "__main__":
    nox.main()
