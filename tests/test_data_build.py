"""Integration tests: the SQL data build is repeatable and its output passes the data checks."""

import pandas as pd
import pytest

from hdl.data import build, checks
from hdl.data.manifest import sha256

pytestmark = pytest.mark.skipif(
    not (build.SOURCE / "resstock_component_loads_hot.parquet").exists(), reason="source data not present"
)


@pytest.fixture(scope="module")
def two_builds(tmp_path_factory):
    first = build.build(out=tmp_path_factory.mktemp("first"))
    second = build.build(out=tmp_path_factory.mktemp("second"))
    return first, second


def test_running_the_build_twice_gives_identical_files(two_builds):
    first, second = two_builds
    for name in first:
        assert sha256(first[name]) == sha256(second[name]), name


def test_built_tables_pass_every_data_check(two_builds):
    first, _ = two_builds
    results = checks.check_us_homes(pd.read_parquet(first["us_homes"]))
    results += checks.check_az_upgrades(pd.read_parquet(first["az_upgrades"]), ac_median_change=0.0)
    failed = [r for r in results if not r["passed"]]
    assert not failed, failed


def test_checks_catch_a_broken_table(two_builds):
    first, _ = two_builds
    df = pd.read_parquet(first["us_homes"])
    broken = pd.concat([df, df.head(3)])  # duplicate homes
    broken.loc[broken.index[:5], "wwr"] = 1.7  # impossible window share
    failed = {r["check"] for r in checks.check_us_homes(broken) if not r["passed"]}
    assert "duplicates: one row per home" in failed
    assert "ranges: values inside physical limits" in failed
