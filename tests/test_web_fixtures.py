"""The website's fixtures follow the data and the code: its climate file covers exactly the regions with weather, and
`hdl web-fixtures` run again (into a temporary folder) gives the committed fixtures."""

import json

import pytest

from hdl import cli, config, weather

WEB_DATA = config.ROOT / "web" / "src" / "data"


def test_the_website_climate_file_covers_exactly_the_regions_with_weather():
    web = json.loads((WEB_DATA / "climate.json").read_text(encoding="utf-8"))
    assert sorted(web) == sorted(z for z in weather.locations() if weather.available(z))


def _differences(new, old, where: str = "$") -> list[str]:
    """Where `new` differs from `old`: decimals by more than 1e-9 relative; anything else (strings, counts, keys,
    list lengths) at all."""
    if isinstance(old, dict):
        if not isinstance(new, dict) or set(new) != set(old):
            return [f"{where}: other keys"]
        return [d for k in old for d in _differences(new[k], old[k], f"{where}.{k}")]
    if isinstance(old, list):
        if not isinstance(new, list) or len(new) != len(old):
            return [f"{where}: another length"]
        return [d for i, (n, o) in enumerate(zip(new, old, strict=True)) for d in _differences(n, o, f"{where}[{i}]")]
    if isinstance(old, float) and isinstance(new, int | float) and not isinstance(new, bool):
        return [] if new == pytest.approx(old, rel=1e-9) else [f"{where}: {new!r} != {old!r}"]
    return [] if type(new) is type(old) and new == old else [f"{where}: {new!r} != {old!r}"]


@pytest.fixture(scope="module")
def written_again(tmp_path_factory):
    out = tmp_path_factory.mktemp("web_data")
    cli.main(["web-fixtures", "--out", str(out)])
    return out


@pytest.mark.parametrize("name", ["climate.json", "golden.json", "rank_golden.json"])
def test_writing_the_website_fixtures_again_gives_the_committed_ones(written_again, name):
    if not (written_again / name).exists():
        pytest.skip(f"{name} is written only when the UAE model is present")
    new = json.loads((written_again / name).read_text(encoding="utf-8"))
    old = json.loads((WEB_DATA / name).read_text(encoding="utf-8"))
    assert _differences(new, old) == []
