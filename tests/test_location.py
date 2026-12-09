import pytest

from hubble_gateway.location import (
    FixedLocationProvider,
    GPSKalmanFilter,
    SerialGPSLocationProvider,
    UBXLocationProvider,
)


def test_kalman_longitude_across_antimeridian():
    k = GPSKalmanFilter()
    for _ in range(30):
        k.update(-17.0, 179.9999)
    lat, lon = k.update(-17.0, -179.9999)
    assert lat == pytest.approx(-17.0)
    assert abs(lon) > 179.999  # stays at the antimeridian, not halfway to 0
    assert -180.0 <= lon < 180.0


def test_kalman_longitude_unchanged_away_from_antimeridian():
    k = GPSKalmanFilter()
    for lon in (24.0, 24.0001, 23.9999, 24.0):
        _, out = k.update(60.0, lon)
    assert out == pytest.approx(24.0, abs=1e-4)


async def test_fixed_location_at_zero_is_a_location():
    loc = await FixedLocationProvider(0.0, 32.5).get_location()
    assert loc.source == "fixed"
    loc = await FixedLocationProvider(51.5, 0.0).get_location()
    assert loc.source == "fixed"


async def test_fixed_location_unset_is_unknown():
    loc = await FixedLocationProvider(None, None).get_location()
    assert loc.source == "unknown"


@pytest.mark.parametrize("provider_cls", [SerialGPSLocationProvider, UBXLocationProvider])
async def test_fallback_at_zero_latitude_is_used(provider_cls):
    provider = provider_cls(port="/dev/null", fallback_lat=0.0, fallback_lon=32.5)
    loc = await provider.get_location()
    assert loc.source == "gps-fallback"
    assert (loc.latitude, loc.longitude) == (0.0, 32.5)
