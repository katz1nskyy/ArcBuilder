import copy

import httpx
import pytest
from fastapi.testclient import TestClient

from forge import geocoding
from forge.app import app


CITY_HALL = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-79.3839, 43.6534]},
             "properties": {"name": "Toronto City Hall", "housenumber": "100", "street": "Queen Street West",
                            "city": "Toronto", "state": "Ontario", "country": "Canada"}}


@pytest.fixture(autouse=True)
def reset_search(monkeypatch):
    monkeypatch.setattr(geocoding, "_cache", geocoding.OrderedDict())
    monkeypatch.setattr(geocoding, "_last_request", 0.0)
    monkeypatch.setenv("REALITYFORGE_GEOCODER_URL", "https://geocoder.example/api/")


def mock_response(monkeypatch, features):
    calls = []
    def get(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json={"features": features}, request=httpx.Request("GET", url))
    monkeypatch.setattr(geocoding.httpx, "get", get)
    return calls


def test_address_search_returns_coordinates_label_and_caches_repeated_queries(monkeypatch):
    calls = mock_response(monkeypatch, [CITY_HALL, CITY_HALL])
    client = TestClient(app)
    response = client.post("/api/location/search", json={"query": "  100 Queen St W, Toronto  "})
    assert response.status_code == 200
    result = response.json()["results"]
    assert result == [{"lat": 43.6534, "lon": -79.3839,
                       "label": "Toronto City Hall, 100 Queen Street West, Toronto, Ontario, Canada"}]
    assert client.post("/api/location/search", json={"query": "100 queen st w, toronto"}).json()["results"] == result
    assert len(calls) == 1
    assert calls[0][0] == "https://geocoder.example/api/"
    assert calls[0][1]["params"] == {"q": "100 Queen St W, Toronto", "limit": 5, "lang": "en"}


def test_invalid_geojson_positions_are_not_selectable(monkeypatch):
    features = [None, {"geometry": None}, {"geometry": {}, "properties": []}]
    for coords in ([0, 86], [181, 0], ["invalid", 4], [None, 0], ["NaN", 0], []):
        feature = copy.deepcopy(CITY_HALL)
        feature["geometry"]["coordinates"] = coords
        features.append(feature)
    calls = mock_response(monkeypatch, features + [CITY_HALL])
    assert geocoding.search_addresses("City Hall")[0]["lat"] == 43.6534
    assert len(geocoding.search_addresses("City Hall")) == 1
    assert len(calls) == 1


def test_no_address_matches_is_successful(monkeypatch):
    mock_response(monkeypatch, [])
    response = TestClient(app).post("/api/location/search", json={"query": "missing address"})
    assert response.status_code == 200
    assert response.json() == {"results": []}


@pytest.mark.parametrize("query", ["", "ab", "   ", "x" * 251])
def test_invalid_search_never_calls_provider(monkeypatch, query):
    calls = mock_response(monkeypatch, [])
    assert TestClient(app).post("/api/location/search", json={"query": query}).status_code == 422
    assert not calls


def test_upstream_timeout_has_helpful_error_and_is_not_cached(monkeypatch):
    def timeout(*args, **kwargs):
        raise httpx.ConnectTimeout("private upstream diagnostics")
    monkeypatch.setattr(geocoding.httpx, "get", timeout)
    response = TestClient(app).post("/api/location/search", json={"query": "Toronto City Hall"})
    assert response.status_code == 503
    assert "coordinates or a Google Maps link" in response.json()["detail"]
    assert "private upstream" not in response.text
    assert not geocoding._cache


def test_coordinate_link_parser_still_works():
    response = TestClient(app).post("/api/location", json={"value": "43.6534,-79.3839"})
    assert response.status_code == 200
    assert response.json() == {"lat": 43.6534, "lon": -79.3839}
