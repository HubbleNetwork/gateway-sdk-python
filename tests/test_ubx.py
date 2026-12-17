import asyncio
import struct

from hubble_gateway import ubx
from hubble_gateway.location import UBXLocationProvider


def _pvt_payload(itow_ms: int, pdop: float = 1.5) -> bytes:
    p = bytearray(ubx.NAV_PVT_PAYLOAD_LEN)
    struct.pack_into("<I", p, 0, itow_ms)
    p[20] = 3  # 3D fix
    p[21] = 0x01  # gnssFixOK
    p[23] = 12
    struct.pack_into("<ii", p, 24, 245_000_000, 601_700_000)
    struct.pack_into("<H", p, 76, round(pdop * 100))
    return bytes(p)


def _pvt_frame(itow_ms: int) -> bytes:
    return ubx._ubx_frame(ubx.NAV_CLASS, ubx.NAV_PVT_ID, _pvt_payload(itow_ms))


class FakeWriter:
    def __init__(self) -> None:
        self.written = bytearray()

    def write(self, data: bytes) -> None:
        self.written.extend(data)

    async def drain(self) -> None:
        pass


def _reader() -> ubx.UBXReader:
    r = ubx.UBXReader("/dev/null")
    r._reader = asyncio.StreamReader()
    r._writer = FakeWriter()
    return r


# --- UBXReader -----------------------------------------------------------------


async def test_configure_uart_enables_uart2_output_not_input():
    r = _reader()
    await r._configure_uart()
    frame = bytes(r._writer.written)
    assert frame[2:4] == b"\x06\x8a"  # CFG-VALSET
    kv = frame[6 + 4 : -2]
    keys = [struct.unpack_from("<I", kv, i)[0] for i in range(0, len(kv), 5)]
    assert keys == [0x10760001, 0x20910008]  # UART2OUTPROT-UBX, MSGOUT NAV_PVT_UART2


async def test_read_pvt_returns_newest_queued_fix():
    r = _reader()
    for second in range(1, 6):
        r._reader.feed_data(_pvt_frame(second * 1000))
    pvt = await r.read_pvt()
    assert pvt.itow_ms == 5000
    assert len(r._buf) == 0


async def test_read_pvt_does_not_fall_behind_with_periodic_output():
    # 1 Hz periodic NAV-PVT plus the reply to each poll: two frames per call.
    r = _reader()
    for second in range(1, 11):
        r._reader.feed_data(_pvt_frame(second * 1000))
        r._reader.feed_data(_pvt_frame(second * 1000 + 500))
        pvt = await r.read_pvt()
        assert pvt.itow_ms == second * 1000 + 500


async def test_read_pvt_keeps_partial_frame_for_next_call():
    r = _reader()
    second = _pvt_frame(2000)
    r._reader.feed_data(_pvt_frame(1000) + second[:10])
    assert (await r.read_pvt()).itow_ms == 1000
    r._reader.feed_data(second[10:])
    assert (await r.read_pvt()).itow_ms == 2000


# --- UBXLocationProvider ---------------------------------------------------------


class FakeUBXReader:
    def __init__(self, provider: UBXLocationProvider, pvt: ubx.UBXNavPVT) -> None:
        self._provider = provider
        self._pvt = pvt

    async def read_pvt(self) -> ubx.UBXNavPVT:
        self._provider._running = False
        return self._pvt


async def test_ubx_provider_reports_pdop_as_pdop():
    provider = UBXLocationProvider("/dev/null", poll_interval_s=0)
    pvt = ubx._parse_nav_pvt_payload(_pvt_payload(1000, pdop=2.5))
    provider._reader = FakeUBXReader(provider, pvt)
    provider._running = True
    await provider._read_loop()
    loc = await provider.get_location()
    assert loc.gps_state == "fix"
    assert loc.pdop == 2.5
    assert loc.hdop is None  # NAV-PVT has no HDOP
