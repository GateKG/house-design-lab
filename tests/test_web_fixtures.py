"""The website's fixtures follow the data: its climate file covers exactly the regions with weather."""

import json

from hdl import config, weather


def test_the_website_climate_file_covers_exactly_the_regions_with_weather():
    web = json.loads((config.ROOT / "web" / "src" / "data" / "climate.json").read_text(encoding="utf-8"))
    assert sorted(web) == sorted(z for z in weather.locations() if weather.available(z))
