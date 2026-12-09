import pytest

from hubble_gateway.location import (
    FixedLocationProvider,
    GPSKalmanFilter,
    SerialGPSLocationProvider,
    UBXLocationProvider,
)

M_PER_DEG_LAT = 111_320


def _rmc(lat: float, lon: float, knots: float) -> str:
    lat_min = (lat - int(lat)) * 60
    lon_min = (lon - int(lon)) * 60
    return (
        f"$GPRMC,120000.00,A,{int(lat):02d}{lat_min:08.5f},N,"
        f"{int(lon):03d}{lon_min:08.5f},E,{knots:.1f},0.0,091226,,,A*00"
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


def test_nmea_moving_receiver_reports_raw_fix():
    provider = SerialGPSLocationProvider(port="/dev/null")
    speed_ms = 25.0
    for second in range(60):
        lat = 60.0 + second * speed_ms / M_PER_DEG_LAT
        provider._parse_rmc(_rmc(lat, 24.0, knots=speed_ms / 0.514444))
    lag_m = (lat - provider._location.latitude) * M_PER_DEG_LAT
    assert abs(lag_m) < 1.0


def test_nmea_stationary_receiver_is_still_filtered():
    provider = SerialGPSLocationProvider(port="/dev/null")
    for second in range(30):
        jitter = 0.0001 if second % 2 else -0.0001  # about 11 m either way
        provider._parse_rmc(_rmc(60.0 + jitter, 24.0, knots=0.2))
    assert provider._location.latitude == pytest.approx(60.0, abs=0.00003)
