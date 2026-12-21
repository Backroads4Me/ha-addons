"""Protocol and lifecycle tests for the Hughes Power Watchdog handler."""

import asyncio
import json
import struct
from datetime import datetime

import conftest  # registers Home Assistant and bleak fakes

from librecoach_ble.bridge import BleBridgeManager
from librecoach_ble.devices.hughes import (
    HughesHandler,
    MAX_V2_PAYLOAD,
    V2_CHAR_UUID,
    V2_ERROR_DELETE,
    V2_ERROR_REPORT,
    V2_END,
    V2_HEADER,
    V2_SET_BACKLIGHT,
    V2_SET_TIME,
)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def scaled(value, factor=10000):
    return struct.pack(">I", round(value * factor))


def v1_frame(
    line,
    voltage=121.4,
    current=14.3,
    power=1735.0,
    energy=142.3,
    frequency=60.0,
    markers=None,
    error=0,
):
    frame = bytearray(40)
    frame[:3] = b"\x01\x03\x20"
    frame[3:7] = struct.pack(">i", round(voltage * 10000))
    frame[7:11] = struct.pack(">i", round(current * 10000))
    frame[11:15] = struct.pack(">i", round(power * 10000))
    frame[15:19] = struct.pack(">i", round(energy * 10000))
    frame[19] = error
    frame[31:35] = struct.pack(">i", round(frequency * 100))
    if markers is None:
        markers = b"\x00\x00\x00" if line == 1 else b"\x01\x01\x01"
    frame[37:40] = markers
    return bytes(frame)


def v2_block(
    voltage,
    current,
    power,
    energy,
    frequency=60.0,
    relay=0,
    neutral=0,
    error=0,
    backlight=3,
):
    block = bytearray(34)
    block[0:4] = scaled(voltage)
    block[4:8] = scaled(current)
    block[8:12] = scaled(power)
    block[12:16] = scaled(energy)
    block[24] = backlight
    block[25] = neutral
    block[26] = 0
    block[27] = 42
    block[28:32] = scaled(frequency, 100)
    block[32] = error
    block[33] = relay
    return block


def v2_frame(*blocks):
    payload = b"".join(blocks)
    return V2_HEADER + bytes([1, 1, 1]) + struct.pack(">H", len(payload)) + payload + V2_END


def v2_packet(message_type, payload=b""):
    return (
        V2_HEADER
        + bytes([1, 1, message_type])
        + struct.pack(">H", len(payload))
        + payload
        + V2_END
    )


def test_watchdog_reconnects_as_soon_as_it_advertises():
    assert HughesHandler.reconnect_on_advertisement is True


def test_name_matching_covers_v1_v2_and_boosters():
    assert HughesHandler.match_name("PMD123")
    assert HughesHandler.match_name("WD_V5_123")
    assert HughesHandler.match_name("WD_E9_123")
    assert not HughesHandler.match_name("EasyTouch-123")


def test_v1_two_line_frames_build_combined_state():
    handler = HughesHandler("AA:BB", {"_device_name": "PMD123"})
    first = handler.parse_status(v1_frame(1, energy=100.0))
    second = handler.parse_status(v1_frame(2, voltage=120.1, current=5.0, power=600.5, energy=50.0))

    assert first["protocol"] == "V1"
    assert first["is_50a"] is False
    assert second["is_50a"] is True
    assert second["voltage_l2"] == 120.1
    assert second["energy_kwh"] == 150.0
    assert second["supports_control"] is False


def test_v1_unrecognised_markers_are_treated_as_line_one():
    handler = HughesHandler("AA:BB", {"_device_name": "PMS123456789ABCE3XX"})
    state = handler.parse_status(v1_frame(1, markers=b"\x02\x07\x00", voltage=118.9))

    assert state["voltage_l1"] == 118.9
    assert state["is_50a"] is False


def test_v1_legacy_hardware_inverts_line_markers_and_drops_error_byte():
    handler = HughesHandler("AA:BB", {"_device_name": "PMD123456789ABCE2XX"})
    first = handler.parse_status(
        v1_frame(2, markers=b"\x00\x00\x00", voltage=119.5, error=3)
    )
    second = handler.parse_status(v1_frame(1, markers=b"\x01\x01\x01", voltage=121.0))

    assert first["voltage_l2"] == 119.5
    assert first["error_code"] is None
    assert first["error_code_l2"] is None
    assert second["voltage_l1"] == 121.0
    assert second["is_50a"] is True


def test_v1_legacy_single_line_keeps_zero_markers_on_line_one():
    handler = HughesHandler("AA:BB", {"_device_name": "PMS123456789ABCE2XX"})
    state = handler.parse_status(v1_frame(1, markers=b"\x00\x00\x00", voltage=120.4))

    assert state["voltage_l1"] == 120.4
    assert state["is_50a"] is False


def test_v1_current_hardware_reports_error_byte():
    handler = HughesHandler("AA:BB", {"_device_name": "PMS123456789ABCE3XX"})
    state = handler.parse_status(v1_frame(1, error=13))

    assert state["error_code"] == 13
    assert state["error_description"] == "Over temperature - internal temperature exceeded 74C"


def test_v2_30a_frame_and_state_message():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    state = handler.parse_status(v2_frame(v2_block(121.4, 14.3, 1735.0, 142.3)))

    assert state["protocol"] == "V2"
    assert state["is_50a"] is False
    assert state["voltage_l1"] == 121.4
    assert state["energy_l1"] == 142.3
    assert state["error_code_l1"] == 0
    assert state["relay_status"] is True
    assert state["neutral_monitoring"] is True
    assert state["neutral_problem"] is False
    assert state["output_voltage"] is None
    assert state["supports_control"] is True
    message = handler.state_messages(state)[0]
    assert message.topic == "librecoach/ble/hughes/aa:bb/state"
    assert json.loads(message.payload)["power_l1"] == 1735.0


def test_v2_30a_frame_reports_relay_open():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V7_123"})
    for relay in (1, 2):
        state = handler.parse_status(
            v2_frame(v2_block(121.4, 0.0, 0.0, 142.3, relay=relay))
        )
        assert state["relay_status"] is False


def test_v2_50a_frame_reports_relay_from_open_bit():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E6_123"})
    closed = handler.parse_status(v2_frame(
        v2_block(121.4, 14.3, 1735.0, 100.0, relay=0x00),
        v2_block(120.2, 8.1, 973.6, 42.3, relay=0x01),
    ))
    opened = handler.parse_status(v2_frame(
        v2_block(121.4, 0.0, 0.0, 100.0, relay=0x10),
        v2_block(120.2, 0.0, 0.0, 42.3, relay=0x11),
    ))

    assert closed["relay_status"] is True
    assert opened["relay_status"] is False


def test_v2_50a_trip_reports_relay_open_without_the_open_bit():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    for l1_error, l2_error in ((8, 0), (3, 0), (0, 4)):
        state = handler.parse_status(v2_frame(
            v2_block(121.4, 0.0, 0.0, 100.0, relay=0x00, error=l1_error),
            v2_block(120.2, 0.0, 0.0, 42.3, relay=0x01, error=l2_error),
        ))
        assert state["relay_status"] is False, (l1_error, l2_error)


def test_v2_50a_non_trip_error_leaves_relay_closed():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.4, 14.3, 1735.0, 100.0, relay=0x00, error=1),
        v2_block(120.2, 8.1, 973.6, 42.3, relay=0x01),
    ))
    assert state["error_code"] == 1
    assert state["relay_status"] is True


def test_v2_50a_rejected_l2_block_error_does_not_count_as_trip():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0, relay=0x00),
        v2_block(30.0, 0.5, 15.0, 800.0, relay=0x01, error=8),
    ))
    assert state["error_code_l2"] is None
    assert state["relay_status"] is True


def test_v2_30a_trip_keeps_reading_relay_from_byte_42():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.4, 14.3, 1735.0, 100.0, relay=0x00, error=3),
    ))
    assert state["relay_status"] is True


# Frames captured from a WD_E7 on 50A shore power, before and after the relay
# was opened with command 0x0B payload 0x02.
E7_RELAY_CLOSED = bytes.fromhex(
    "2479774001130100440012db79000015c100053ad7003c8a0c000001f2002f85f7"
    "020000000000177200000013"
    "11a0000004b60000d89e007d50780000016f0020d5f302000000000017720001"
    "7121"
)
E7_RELAY_OPEN = bytes.fromhex(
    "2479774001190100440012dcd5000000c1000000e9003c8a0c00000009002f85f7"
    "02000000000017720010001"
    "30f710000007400000000007d5078000000000020d5f302000000000017720011"
    "7121"
)


def test_e7_frames_decode_relay_state():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E7_123"})

    closed = handler.parse_status(E7_RELAY_CLOSED)
    opened = handler.parse_status(E7_RELAY_OPEN)

    assert closed["is_50a"] is True
    assert closed["relay_status"] is True
    assert opened["relay_status"] is False
    assert opened["current_l1"] < 0.1
    assert opened["neutral_monitoring"] is True


def test_v2_50a_frame_decodes_line_two():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E6_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.4, 14.3, 1735.0, 100.0),
        v2_block(
            120.2, 8.1, 973.6, 42.3, frequency=59.9, error=8, neutral=1
        ),
    ))

    assert state["is_50a"] is True
    assert state["voltage_l2"] == 120.2
    assert state["frequency_l2"] == 59.9
    assert state["energy_l1"] == 100.0
    assert state["energy_l2"] == 42.3
    assert state["energy_kwh"] == 142.3
    assert state["combined_power"] == 2708.6
    assert state["error_code_l1"] == 0
    assert state["error_code_l2"] == 8
    assert state["error_code"] == 8
    assert state["error_description_l2"] == "No neutral circuit detected"
    # A lost neutral is the error code, whatever the monitoring setting says.
    assert state["neutral_problem"] is True
    # Monitoring counts as enabled only when every line reports it enabled.
    assert state["neutral_monitoring"] is False


# Frames captured from a WD_E5 on 50A shore power by the alpha probe.
E5_MONITORING_ON = bytes.fromhex(
    "2479774001190100440012cb3900002a56000ea31d017ebb4c000002ce00264ce2"
    "050000000000177100000012d3fd00004e4d0005d76301206f100000009a001dd004"
    "050000000000177100017121"
)
E5_MONITORING_BYPASSED = bytes.fromhex(
    "2479774001910100440012c59f0000488800204494017ebcdc0000039d00264e1c"
    "050100000000177000000012d78100004e3c0005d1ed01206f740000009a001dd052"
    "050100000000177000017121"
)


def test_captured_e5_frame_decodes_power_factor_and_neutral_monitoring():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_9e9e6e2e0ea9"})
    state = handler.parse_status(E5_MONITORING_ON)

    assert state["is_50a"] is True
    assert state["voltage_l1"] == 123.1673
    assert state["frequency_l1"] == 60.01
    assert state["backlight"] == 5
    assert state["power_factor_l1"] == 0.718
    assert state["power_factor_l2"] == 0.154
    assert abs(
        state["power_factor_l1"]
        - state["power_l1"] / (state["voltage_l1"] * state["current_l1"])
    ) < 0.001
    assert state["neutral_monitoring"] is True
    assert state["neutral_problem"] is False
    assert state["relay_status"] is True


def test_line_sums_carry_no_float_tail():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(122.7739, 1.8202, 207.2069, 2508.4),
        v2_block(123.5501, 1.9887, 49.9319, 1894.21),
    ))

    assert state["energy_kwh"] == 4402.61
    assert json.dumps(state["energy_kwh"]) == "4402.61"
    assert state["combined_power"] == 257.1388


def test_out_of_range_l2_block_is_treated_as_missing_data():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(120.5, 5.0, 600.0, 800.0),
    ))

    sag = handler.parse_status(v2_frame(
        v2_block(120.8, 10.1, 1212.0, 1000.1),
        v2_block(30.0, 0.5, 15.0, 800.0),
    ))

    assert sag["is_50a"] is True
    assert sag["voltage_l2"] is None
    assert sag["energy_l2"] is None
    assert sag["power_factor_l2"] is None
    assert sag["error_code_l2"] is None
    # An L1-only sum would under-report; the combined total is withheld.
    assert sag["combined_power"] is None
    # The total keeps the last accepted L2 energy rather than collapsing to
    # L1 alone, which Home Assistant would record as a meter reset.
    assert sag["energy_kwh"] == 1800.1


def test_l2_block_over_voltage_current_or_power_bounds_is_rejected():
    # The energy upper bound is unreachable in the /10000 unsigned encoding
    # (field caps near 429,496.7 kWh), so only the live bounds are exercised.
    for bad in (
        v2_block(150.0, 5.0, 750.0, 300.0),      # voltage above 145 V
        v2_block(121.0, 85.0, 1000.0, 300.0),    # current above 80 A
        v2_block(121.0, 5.0, 25000.0, 300.0),    # power above 20 kW
    ):
        handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
        handler.parse_status(v2_frame(
            v2_block(121.0, 10.0, 1200.0, 1000.0),
            v2_block(120.5, 5.0, 600.0, 800.0),
        ))
        state = handler.parse_status(v2_frame(
            v2_block(120.8, 10.1, 1212.0, 1000.1), bad,
        ))

        assert state["is_50a"] is True
        assert state["voltage_l2"] is None
        assert state["energy_kwh"] == 1800.1


def test_l2_block_rejection_does_not_unlatch_a_real_dual_line_unit():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(0.0, 0.0, 0.0, 0.0),
    ))

    # A 68-byte payload proves the second line even when the L2 breaker is
    # off and the whole block reads zero; the total stays withheld until an
    # L2 counter is accepted.
    assert state["is_50a"] is True
    assert state["voltage_l2"] is None
    assert state["energy_kwh"] is None
    assert state["combined_power"] is None


def test_l2_block_at_the_inclusive_bounds_is_accepted():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    state = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(90.0, 80.0, 20000.0, 500.0),
    ))

    assert state["voltage_l2"] == 90.0
    assert state["current_l2"] == 80.0
    assert state["power_l2"] == 20000.0
    assert state["energy_kwh"] == 1500.0

    state = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(145.0, 5.0, 600.0, 800.0),
    ))
    assert state["voltage_l2"] == 145.0
    assert state["energy_kwh"] == 1800.0


def test_l2_rejection_leaves_line_one_block_fields_intact():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    l1 = lambda **kw: v2_block(121.0, 10.0, 1200.0, 1000.0, **kw)
    accepted = handler.parse_status(v2_frame(
        l1(relay=0x00, backlight=4),
        v2_block(120.5, 5.0, 600.0, 800.0, relay=0x01),
    ))
    rejected = handler.parse_status(v2_frame(
        l1(relay=0x00, backlight=4),
        v2_block(30.0, 0.5, 15.0, 800.0, relay=0x11),
    ))

    # Relay, backlight and booster fields all live in the L1 block and must
    # survive rejection of the L2 block unchanged.
    assert accepted["relay_status"] is True
    assert rejected["relay_status"] == accepted["relay_status"]
    assert rejected["backlight"] == accepted["backlight"] == 4
    assert rejected["voltage_l1"] == accepted["voltage_l1"]


def test_publish_gate_carries_the_episode_and_its_recovery():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    good = v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(120.5, 5.0, 600.0, 800.0),
    )
    assert len(handler.state_messages(handler.parse_status(good))) == 1

    sag = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(30.0, 0.5, 15.0, 800.0),
    ))
    # Entering the episode publishes (L2 fields and combined go unknown)...
    assert len(handler.state_messages(sag)) == 1
    # ...repeating the episode state publishes nothing new...
    assert handler.state_messages(dict(sag)) == []
    # ...and the recovery publishes the restored numbers.
    msgs = handler.state_messages(handler.parse_status(good))
    assert len(msgs) == 1
    assert json.loads(msgs[0].payload)["energy_kwh"] == 1800.0


def test_single_block_packet_between_dual_blocks_keeps_the_total():
    # 34-byte payloads on a dual-line unit are possible per the protocol but
    # not yet captured from a device; the holdback covers the path either way.
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E6_123"})
    handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(120.5, 5.0, 600.0, 800.0),
    ))

    single = handler.parse_status(v2_frame(v2_block(120.9, 10.0, 1200.0, 1000.2)))

    assert single["is_50a"] is True
    assert single["voltage_l2"] is None
    assert single["energy_kwh"] == 1800.2
    assert single["combined_power"] is None


def test_single_line_unit_is_unaffected_by_the_dual_line_gates():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    state = handler.parse_status(v2_frame(v2_block(121.4, 14.3, 1735.0, 142.3)))

    assert state["is_50a"] is False
    assert state["energy_kwh"] == 142.3
    assert state["combined_power"] == 1735.0


def test_v1_line_two_frame_supplies_the_held_line_two_energy():
    handler = HughesHandler("AA:BB", {"_device_name": "PMD123"})
    handler.parse_status(v1_frame(1, energy=100.0))
    handler.parse_status(v1_frame(2, energy=50.0))

    state = handler.parse_status(v1_frame(1, energy=105.0))

    assert state["is_50a"] is True
    assert state["energy_kwh"] == 155.0


def test_v1_name_proves_the_second_line_before_the_first_line_two_frame():
    handler = HughesHandler("AA:BB", {"_device_name": "PMD123"})
    first = handler.parse_status(v1_frame(1, energy=105.0))

    # After a restart the L1-only frame arrives first; the total stays
    # withheld because the Home Assistant entity previously held L1 + L2
    # and a lower number would be recorded as a meter reset, recounting
    # Line 2's lifetime energy.
    assert first["is_50a"] is False
    assert first["energy_kwh"] is None

    second = handler.parse_status(v1_frame(2, energy=50.0))
    assert second["is_50a"] is True
    assert second["energy_kwh"] == 155.0


def test_captured_e5_frame_reports_neutral_monitoring_bypassed():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_9e9e6e2e0ea9"})
    state = handler.parse_status(E5_MONITORING_BYPASSED)

    assert state["neutral_monitoring"] is False
    # Bypassing monitoring is not a neutral fault.
    assert state["neutral_problem"] is False
    assert state["error_code"] == 0


def test_booster_fields_are_gated_by_device_model():
    block = v2_block(121.0, 10.0, 1210.0, 20.0)
    block[20:24] = scaled(118.5)
    block[26] = 1
    block[27] = 55

    booster = HughesHandler("AA:BB", {"_device_name": "WD_V8_123"})
    normal = HughesHandler("AA:CC", {"_device_name": "WD_V5_123"})
    booster_state = booster.parse_status(v2_frame(block))
    normal_state = normal.parse_status(v2_frame(block))

    assert booster_state["has_booster"] is True
    assert booster_state["output_voltage"] == 118.5
    assert booster_state["boost_mode"] == 1
    assert booster_state["temperature"] == 55
    assert normal_state["output_voltage"] is None


def test_v2_command_packet_and_ack():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})

    class Client:
        async def write_gatt_char(self, characteristic, packet, response=False):
            assert characteristic == V2_CHAR_UUID
            command = packet[6]
            ack = V2_HEADER + bytes([1, packet[5], command, 0, 1, 1]) + V2_END
            handler._on_v2_notification(None, ack)

    assert run(handler.handle_command(Client(), {"command": "relay", "value": True})) is True


def test_v2_backlight_and_error_history_commands_update_cached_state():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    handler._cache_state(handler.parse_status(v2_frame(
        v2_block(121.4, 14.3, 1735.0, 142.3, backlight=2)
    )))
    commands = []

    class Client:
        async def write_gatt_char(self, characteristic, packet, response=False):
            commands.append((packet[6], packet[9:-2]))
            handler._on_v2_notification(
                None, v2_packet(packet[6], b"\x01")
            )

    updated = run(handler.handle_command(Client(), {"command": "backlight", "value": 5}))
    assert commands[-1] == (V2_SET_BACKLIGHT, b"\x05")
    assert updated["backlight"] == 5

    handler._error_history = [{"record_id": 7}]
    handler._update_cached_state(
        error_history=list(handler._error_history), error_history_count=1
    )
    updated = run(handler.handle_command(Client(), {"command": "clear_error_history"}))
    assert commands[-1] == (V2_ERROR_DELETE, b"\xff")
    assert updated["error_history"] == []
    assert updated["error_history_count"] == 0


def test_energy_reset_withholds_the_total_until_the_device_recounts():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    handler._cache_state(handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 1000.0),
        v2_block(120.5, 5.0, 600.0, 800.0),
    )))

    class Client:
        async def write_gatt_char(self, characteristic, packet, response=False):
            handler._on_v2_notification(None, v2_packet(packet[6], b"\x01"))

    updated = run(handler.handle_command(Client(), {"command": "reset"}))
    assert updated["energy_kwh"] is None

    # Post-reset counters must produce the new total, not a sum carrying the
    # pre-reset held L2 energy.
    recounted = handler.parse_status(v2_frame(
        v2_block(121.0, 10.0, 1200.0, 0.1),
        v2_block(120.5, 5.0, 600.0, 0.2),
    ))
    assert recounted["energy_kwh"] == 0.3


def test_v2_rejects_invalid_backlight_values_without_writing():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})

    class Client:
        async def write_gatt_char(self, characteristic, packet, response=False):
            raise AssertionError("invalid control must not be written")

    assert run(handler.handle_command(Client(), {"command": "backlight", "value": 6})) is False
    assert run(handler.handle_command(Client(), {"command": "backlight", "value": 2.5})) is False


def test_v2_error_report_populates_history_with_ongoing_record():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    handler._on_v2_notification(
        None, v2_frame(v2_block(121.4, 14.3, 1735.0, 142.3))
    )
    record = bytearray(16)
    record[2] = 7
    record[4:9] = bytes([26, 8, 19, 14, 5])
    record[9] = 0x55
    record[15] = 8

    handler._on_v2_notification(None, v2_packet(V2_ERROR_REPORT, record))

    history = handler._latest_state["error_history"]
    assert handler._latest_state["error_history_count"] == 1
    assert history == [{
        "record_id": 7,
        "error_code": 8,
        "description": "No neutral circuit detected",
        "start_time": "2026-08-19 14:05",
        "end_time": "Ongoing",
    }]


def test_v2_oversized_length_resynchronizes_to_following_valid_frame():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    bogus = V2_HEADER + bytes([1, 1, 1]) + struct.pack(">H", MAX_V2_PAYLOAD + 1)
    valid = v2_frame(v2_block(119.8, 4.2, 503.2, 8.1))

    handler._on_v2_notification(None, bogus + valid)

    assert handler._latest_state["voltage_l1"] == 119.8
    assert handler._buffer == b""


def test_v2_clock_payload_uses_calendar_month_and_authentication_syncs_it():
    assert HughesHandler.clock_payload(datetime(2026, 8, 19, 14, 5, 6)) == bytes([
        26, 8, 19, 14, 5, 6,
    ])
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    commands = []

    class Client:
        async def start_notify(self, characteristic, callback):
            self.callback = callback

        async def write_gatt_char(self, characteristic, packet, response=False):
            if packet == b"!%!%,protocol,open,":
                self.callback(
                    None, v2_frame(v2_block(121.4, 14.3, 1735.0, 142.3))
                )
                return
            commands.append(packet[6])
            self.callback(None, v2_packet(packet[6], b"\x01"))

    assert run(handler.authenticate(Client())) is True
    assert commands == [V2_SET_TIME]


def test_authentication_discards_frames_left_by_the_dropped_session():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_E5_123"})
    # Half a frame, left in the buffer when the device dropped the link.
    handler._buffer.extend(v2_frame(v2_block(50.0, 70.0, 70000.0, 10.0))[:20])
    fresh = v2_frame(v2_block(121.4, 14.3, 1735.0, 142.3))

    class Client:
        async def start_notify(self, characteristic, callback):
            self.callback = callback

        async def write_gatt_char(self, characteristic, packet, response=False):
            if packet == b"!%!%,protocol,open,":
                self.callback(None, fresh)
                return
            self.callback(None, v2_packet(packet[6], b"\x01"))

    # Without the buffer reset the stale header consumes the fresh frame's
    # head bytes and no initial telemetry ever arrives.
    assert run(handler.authenticate(Client())) is True
    assert handler._latest_state["voltage_l1"] == 121.4
    assert handler._buffer == b""


def test_v2_header_split_across_notifications_still_decodes():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    frame = v2_frame(v2_block(119.8, 4.2, 503.2, 8.1))

    for cut in range(1, len(V2_HEADER)):
        handler._latest_state = None
        handler._on_v2_notification(None, b"\x00\x11" + frame[:cut])
        assert handler._latest_state is None
        handler._on_v2_notification(None, frame[cut:])
        assert handler._latest_state["voltage_l1"] == 119.8
        assert handler._buffer == b""


def test_v2_headerless_noise_keeps_only_a_possible_header_prefix():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})

    handler._on_v2_notification(None, b"\x00" * 40)

    assert len(handler._buffer) == len(V2_HEADER) - 1


def test_v1_reconnect_does_not_republish_line_two_from_the_dropped_session():
    handler = HughesHandler("AA:BB", {"_device_name": "PMD123"})
    handler._on_v1_notification(None, v1_frame(1, energy=100.0))
    handler._on_v1_notification(None, v1_frame(2, voltage=118.0, energy=50.0))
    assert handler._latest_state["voltage_l2"] == 118.0

    class Client:
        async def start_notify(self, characteristic, callback):
            # The first frame after reconnecting carries Line 1 only.
            callback(None, v1_frame(1, voltage=122.0, energy=100.5))

    assert run(handler.authenticate(Client())) is True
    state = handler._latest_state
    assert state["voltage_l1"] == 122.0
    assert state["voltage_l2"] is None
    assert state["combined_power"] is None
    # The dual-line latch and held L2 energy keep the total from dipping.
    assert state["is_50a"] is True
    assert state["energy_kwh"] == 150.5

    handler._on_v1_notification(None, v1_frame(2, voltage=119.0, energy=50.2))
    assert handler._latest_state["voltage_l2"] == 119.0
    assert handler._latest_state["energy_kwh"] == 150.7


def test_hughes_change_aware_publishing_uses_deadbands_and_heartbeat():
    handler = HughesHandler("AA:BB", {"_device_name": "WD_V5_123"})
    state = handler.parse_status(v2_frame(v2_block(120.0, 10.0, 1200.0, 10.0)))

    assert len(handler.state_messages(state)) == 1
    assert handler.state_messages(dict(state)) == []
    assert handler.state_messages({**state, "voltage_l1": 120.1}) == []
    assert len(handler.state_messages({**state, "error_code_l1": 8})) == 1

    handler._last_publish_time -= 31
    assert len(handler.state_messages({**state, "error_code_l1": 8})) == 1
    assert handler.poll_interval == 1


def test_disabling_hughes_only_tears_down_hughes_devices():
    conftest.reset_recorders()

    class Hass:
        pass

    class Handler:
        def __init__(self, device_type):
            self._device_type = device_type

        def device_type(self):
            return self._device_type

    manager = BleBridgeManager(Hass(), {}, {"microair", "hughes"})
    manager._active_devices = {
        "aa": {"handler": Handler("hughes"), "task": None, "client": None},
        "bb": {"handler": Handler("microair"), "task": None, "client": None},
    }

    run(manager.disable_device_type("hughes"))

    assert "aa" not in manager._active_devices
    assert "bb" in manager._active_devices
    assert manager._enabled_types == {"microair"}
    assert any(
        item["topic"] == "librecoach/ble/hughes/aa/available"
        and item["payload"] == "offline"
        for item in conftest.PUBLISHED
    )


def test_command_topic_must_match_handler_type():
    class Hass:
        pass

    class Handler:
        def device_type(self):
            return "microair"

        async def handle_command(self, client, command):
            raise AssertionError("mismatched command must not be dispatched")

    class Message:
        topic = "librecoach/ble/hughes/aa/set"
        payload = "{}"

    manager = BleBridgeManager(Hass(), {}, {"microair", "hughes"})
    manager._active_devices["aa"] = {"handler": Handler()}
    run(manager._on_mqtt_command(Message()))
