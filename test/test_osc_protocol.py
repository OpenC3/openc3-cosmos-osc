import json
import os
import struct
import sys
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


TARGET = Path(__file__).resolve().parents[1] / "targets" / "OSC"
sys.path.insert(0, str(TARGET / "lib"))
os.environ["OPENC3_NO_STORE"] = "true"
os.environ.pop("OPENC3_API_PASSWORD", None)

from osc_protocol import OscProtocol, decode_message, encode_message, split_bundle  # noqa: E402

from openc3.interfaces.interface import WriteRejectError  # noqa: E402
from openc3.packets.packet import Packet  # noqa: E402
from openc3.packets.packet_config import PacketConfig  # noqa: E402


TEST_PACKETS = """
TELEMETRY OSC BEAT BIG_ENDIAN
  META OSC_ADDRESS /cosmos/beat
  APPEND_ITEM COUNT 32 UINT
  APPEND_ITEM BPM 32 FLOAT
  APPEND_ITEM ALERT 32 INT
    STATE GREEN 0
    STATE RED 2
"""


@pytest.fixture(scope="module")
def config(tmp_path_factory):
    test_file = tmp_path_factory.mktemp("osc") / "test.txt"
    test_file.write_text(TEST_PACKETS)
    pc = PacketConfig()
    for path in (TARGET / "cmd_tlm" / "cmd.txt", TARGET / "cmd_tlm" / "tlm.txt", test_file):
        pc.process_file(str(path), "OSC")
    return pc


@pytest.fixture
def protocol(config):
    protocol = OscProtocol()
    protocol.interface = MagicMock(name="OSC_INT", tlm_target_names=["OSC"])
    with patch("osc_protocol.System") as system:
        system.telemetry.packets.return_value = config.telemetry["OSC"]
        yield protocol


def command(config, name, **values):
    packet = config.commands["OSC"][name].clone()
    packet.restore_defaults()
    for item, value in values.items():
        packet.write(item, value)
    return packet


def read(protocol, data):
    data, extra = protocol.read_data(data)
    if data == "STOP":
        return data
    return protocol.read_packet(Packet(None, None, "BIG_ENDIAN", None, data))


def test_spec_examples():
    assert encode_message("/oscillator/4/frequency", [("f", 440.0)]) == (
        b"/oscillator/4/frequency\x00,f\x00\x00\x43\xdc\x00\x00"
    )
    foo = (
        b"/foo\x00\x00\x00\x00,iisff\x00\x00\x00\x00\x03\xe8\xff\xff\xff\xffhello\x00\x00\x00"
        b"\x3f\x9d\xf3\xb6\x40\xb5\xb2\x2d"
    )
    args = [("i", 1000), ("i", -1), ("s", "hello"), ("f", 1.234), ("f", 5.678)]
    assert encode_message("/foo", args) == foo
    address, values = decode_message(foo)
    assert address == "/foo"
    assert values[:3] == [1000, -1, "hello"]
    assert values[3:] == pytest.approx([1.234, 5.678])


def test_round_trip_all_types():
    args = [("h", 2**40), ("d", 0.1), ("b", b"\x01\x02\x03"), ("s", "abcd"), ("T", True), ("F", False), ("N", None)]
    assert decode_message(encode_message("/x", args)) == ("/x", [value for _, value in args])


def test_split_bundle():
    one = encode_message("/one", [("i", 1)])
    two = encode_message("/two", [])
    inner = b"#bundle\x00" + bytes(8) + struct.pack(">i", len(two)) + two
    bundle = b"#bundle\x00" + bytes(8) + struct.pack(">i", len(one)) + one + struct.pack(">i", len(inner)) + inner
    assert split_bundle(bundle) == [one, two]


def test_command_args_follow_parameters(config, protocol):
    data = protocol.write_packet(command(config, "PLAY", NOTE=64.5, SYNTH="piano")).buffer
    assert decode_message(data) == ("/cosmos/play", [64.5, 1.0, 1.0, "piano"])
    data = protocol.write_packet(command(config, "ALERT", LEVEL="RED")).buffer
    assert data == encode_message("/cosmos/alert", [("i", 2)])


def test_send_json_args(config, protocol):
    packet = command(config, "SEND", ADDRESS="/trigger/prophet", ARGS='[60, 0.5, "x", true]')
    data = protocol.write_packet(packet).buffer
    assert data == encode_message("/trigger/prophet", [("i", 60), ("f", 0.5), ("s", "x"), ("T", True)])
    packet = command(config, "SEND", ARGS="70, 1")
    assert decode_message(protocol.write_packet(packet).buffer) == ("/cosmos/cue", [70, 1])
    with pytest.raises(WriteRejectError):
        protocol.write_packet(command(config, "SEND", ARGS="[nope"))


def test_telemetry_by_address(protocol):
    packet = read(protocol, encode_message("/cosmos/beat", [("i", 7), ("f", 90.0), ("i", 2)]))
    assert packet.packet_name == "BEAT"
    assert packet.read("COUNT") == 7
    assert packet.read("BPM") == 90.0
    assert packet.read("ALERT") == "RED"


def test_telemetry_ints_and_floats_coerced(protocol):
    packet = read(protocol, encode_message("/cosmos/beat", [("f", 3.0), ("i", 120)]))
    assert packet.read("COUNT") == 3
    assert packet.read("BPM") == 120.0


def test_unknown_address_is_message(protocol):
    packet = read(protocol, encode_message("/other", [("i", 1), ("s", "a"), ("b", b"\xff")]))
    assert packet.packet_name == "MESSAGE"
    assert packet.read("ADDRESS") == "/other"
    assert json.loads(packet.read("ARGS")) == [1, "a", "ff"]


def test_bad_telemetry_dropped(protocol):
    assert read(protocol, encode_message("/cosmos/beat", [("s", "nope")])) == "STOP"
    assert read(protocol, b"/bad") == "STOP"
    assert read(protocol, encode_message("/" + "x" * 200, [])) == "STOP"


def test_bundle_messages_read_in_turn(protocol):
    one = encode_message("/cosmos/beat", [("i", 1)])
    two = encode_message("/cosmos/beat", [("i", 2)])
    bundle = b"#bundle\x00" + bytes(8) + struct.pack(">i", len(one)) + one + struct.pack(">i", len(two)) + two
    assert read(protocol, bundle).read("COUNT") == 1
    assert read(protocol, b"").read("COUNT") == 2
    assert protocol.read_data(b"") == ("STOP", None)


def make_bundle(*messages):
    return b"#bundle\x00" + bytes(8) + b"".join(struct.pack(">i", len(m)) + m for m in messages)


@pytest.mark.parametrize("size", [-4, -1, 100])
def test_bad_bundle_size_dropped(protocol, size):
    assert read(protocol, make_bundle() + struct.pack(">i", size)) == "STOP"


def test_deeply_nested_bundle_dropped(protocol):
    data = encode_message("/cosmos/beat", [("i", 1)])
    for _ in range(1500):
        data = make_bundle(data)
    assert read(protocol, data) == "STOP"


def test_bad_message_does_not_hold_up_bundle(protocol):
    good = encode_message("/cosmos/beat", [("i", 5)])
    assert read(protocol, make_bundle(b"/bad", good)).read("COUNT") == 5


def test_ignored_message_does_not_hold_up_bundle(protocol):
    protocol.unknown_packet = None
    good = encode_message("/cosmos/beat", [("i", 5)])
    assert read(protocol, make_bundle(encode_message("/other", []), good)).read("COUNT") == 5


def test_sample_command(config, protocol):
    data = protocol.write_packet(command(config, "SAMPLE", RATE=2, NAME="bd_boom")).buffer
    assert decode_message(data) == ("/cosmos/sample", [1.0, 2.0, "bd_boom"])


def test_listener_same_in_readme_and_demo():
    readme = (TARGET.parents[1] / "README.md").read_text()
    listener = readme.split("```ruby\n")[1].split("```")[0]
    demo = (TARGET / "procedures" / "sonic_pi_demo.py").read_text()
    assert textwrap.indent(listener, "    ") in demo
