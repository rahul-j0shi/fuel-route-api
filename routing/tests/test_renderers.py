import json

from rest_framework.renderers import JSONRenderer

from routing.renderers import OrjsonRenderer


def test_orjson_renderer_gives_the_same_json_as_the_standard_renderer() -> None:
    data = {
        "geometry": {"type": "LineString", "coordinates": ((-74.006, 40.7128), (-73.9, 40.8))},
        "cost_usd": 709.28,
        "note": None,
        "name": "Café · Exit 283",
        "stops": [{"sequence": 1, "cached": False}],
    }

    assert json.loads(OrjsonRenderer().render(data)) == json.loads(JSONRenderer().render(data))


def test_orjson_renderer_returns_an_empty_body_for_no_data() -> None:
    assert OrjsonRenderer().render(None) == b""
