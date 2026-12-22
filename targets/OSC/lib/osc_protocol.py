# Copyright 2026 OpenC3, Inc.
# SPDX-License-Identifier: MIT (see LICENSE.md)

import json
import math
import struct
from typing import Any

from openc3.config.config_parser import ConfigParser
from openc3.interfaces.interface import WriteRejectError
from openc3.interfaces.protocols.protocol import Protocol
from openc3.packets.packet import Packet
from openc3.system.system import System
from openc3.utilities.logger import Logger


FIXED = {"i": ">i", "h": ">q", "f": ">f", "d": ">d", "t": ">Q", "c": ">i", "r": ">I", "m": ">I"}
CONSTANTS = {"T": True, "F": False, "N": None, "I": math.inf}
BUNDLE = b"#bundle\x00"
MAX_BUNDLE_DEPTH = 16


def encode_string(value: str) -> bytes:
    data = value.encode() + b"\x00"
    return data + b"\x00" * (-len(data) % 4)


def encode_message(address: str, args: list[tuple[str, Any]]) -> bytes:
    tags = ","
    data = b""
    for tag, value in args:
        tags += tag
        if tag in FIXED:
            data += struct.pack(FIXED[tag], value)
        elif tag == "s":
            data += encode_string(value)
        elif tag == "b":
            data += struct.pack(">i", len(value)) + value + b"\x00" * (-len(value) % 4)
        elif tag not in CONSTANTS:
            raise ValueError(f"Unsupported OSC type tag '{tag}'")
    return encode_string(address) + encode_string(tags) + data


def decode_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.index(b"\x00", offset)
    return data[offset:end].decode(), (end + 4) & ~3


def decode_message(data: bytes) -> tuple[str, list[Any]]:
    address, offset = decode_string(data, 0)
    if offset >= len(data):
        return address, []
    tags, offset = decode_string(data, offset)
    args = []
    for tag in tags[1:]:
        if tag in FIXED:
            args.append(struct.unpack_from(FIXED[tag], data, offset)[0])
            offset += struct.calcsize(FIXED[tag])
        elif tag in "sS":
            value, offset = decode_string(data, offset)
            args.append(value)
        elif tag == "b":
            size = struct.unpack_from(">i", data, offset)[0]
            args.append(data[offset + 4 : offset + 4 + size])
            offset += 4 + size + (-size % 4)
        elif tag in CONSTANTS:
            args.append(CONSTANTS[tag])
        elif tag not in "[]":
            raise ValueError(f"Unsupported OSC type tag '{tag}'")
    return address, args


def split_bundle(data: bytes, depth: int = 0) -> list[bytes]:
    if not data.startswith(BUNDLE):
        return [data]
    if depth >= MAX_BUNDLE_DEPTH:
        raise ValueError("bundles nested too deep")
    messages = []
    offset = 16  # after the time tag
    while offset < len(data):
        size = struct.unpack_from(">i", data, offset)[0]
        if not 0 <= size <= len(data) - offset - 4:
            raise ValueError(f"invalid element size {size}")
        messages.extend(split_bundle(data[offset + 4 : offset + 4 + size], depth + 1))
        offset += 4 + size
    return messages


def item_tag(item) -> str:
    match item.data_type:
        case "INT":
            return "i" if item.bit_size <= 32 else "h"
        case "UINT":
            return "i" if item.bit_size < 32 else "h"
        case "FLOAT":
            return "f" if item.bit_size == 32 else "d"
        case "STRING":
            return "s"
        case _:
            return "b"


def value_tag(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return {True: "T", False: "F", None: "N"}[value]
    if isinstance(value, int):
        return "i" if -(2**31) <= value < 2**31 else "h"
    if isinstance(value, float):
        return "f"
    if isinstance(value, str):
        return "s"
    raise ValueError(f"Can't send {value!r} as an OSC argument")


class OscProtocol(Protocol):
    """OSC 1.0 messages to and from packets, addressed by META OSC_ADDRESS.

    Unmatched telemetry goes to unknown_packet (ADDRESS, ARGS), or is dropped if None.
    """

    def __init__(self, unknown_packet="MESSAGE", allow_empty_data=None):
        super().__init__(allow_empty_data)
        self.unknown_packet = ConfigParser.handle_none(unknown_packet)
        self.tlm_packets = None

    def reset(self):
        super().reset()
        self.messages = []

    def read_data(self, data, extra=None):
        if len(data) > 0:
            try:
                self.messages.extend(split_bundle(data))
            except (ValueError, struct.error) as error:
                self._log_error(f"Bad OSC bundle: {error}")
        # Skip unusable messages here: a STOP from read_packet would leave the rest
        # of the bundle waiting for the next datagram
        while self.messages:
            message = self.messages.pop(0)
            if self._to_packet(message) is not None:
                return (message, extra)
        return ("STOP", extra)

    def read_packet(self, packet):
        return self._to_packet(packet.buffer) or "STOP"

    def _to_packet(self, data: bytes) -> Packet | None:
        try:
            address, args = decode_message(data)
        except (ValueError, struct.error, UnicodeDecodeError) as error:
            self._log_error(f"Bad OSC message: {error}")
            return None

        known = self._tlm_packets()
        try:
            if address in known:
                result = known[address].clone()
                items = [item for item in result.sorted_items if item.data_type != "DERIVED"]
                for index, (item, value) in enumerate(zip(items, args, strict=False)):
                    if item.array_size is not None:
                        self._write(result, item, args[index:])
                        break
                    if value is not None:
                        self._write(result, item, value)
            elif self.unknown_packet in known:
                result = known[self.unknown_packet].clone()
                result.write("ADDRESS", address)
                result.write("ARGS", json.dumps(args, default=lambda blob: blob.hex()))
            else:
                return None
        except (ValueError, TypeError, OverflowError) as error:
            self._log_error(f"Can't read {address}: {error}")
            return None
        result.received_time = None
        return result

    def write_packet(self, packet):
        if "OSC_ADDRESS" in packet.meta:
            address = packet.meta["OSC_ADDRESS"][0]
        elif "ADDRESS" in packet.items:
            address = packet.read("ADDRESS")
        else:
            raise WriteRejectError(f"{packet.packet_name} needs META OSC_ADDRESS or an ADDRESS parameter")

        if "ARGS" in packet.items:
            text = packet.read("ARGS").strip() or "[]"
            if not text.startswith("["):
                text = f"[{text}]"
            try:
                args = [(value_tag(value), value) for value in json.loads(text)]
            except ValueError as error:
                raise WriteRejectError(f"ARGS must be a JSON list: {error}") from error
        else:
            args = []
            for item in packet.sorted_items:
                if item.data_type == "DERIVED" or item.name == "ADDRESS":
                    continue
                value = packet.read_item(item, "RAW")
                values = value if isinstance(value, list) else [value]
                args.extend((item_tag(item), value) for value in values)

        try:
            data = encode_message(address, args)
        except (ValueError, struct.error) as error:
            raise WriteRejectError(f"Can't encode {packet.packet_name} as OSC: {error}") from error
        raw_packet = Packet(None, None)
        raw_packet.buffer = data
        return raw_packet

    def _tlm_packets(self) -> dict[str, Packet]:
        if self.tlm_packets is None:
            self.tlm_packets = {}
            for target_name in self.interface.tlm_target_names if self.interface else []:
                for packet in System.telemetry.packets(target_name).values():
                    if "OSC_ADDRESS" in packet.meta:
                        self.tlm_packets[packet.meta["OSC_ADDRESS"][0]] = packet
                    elif packet.packet_name == self.unknown_packet:
                        self.tlm_packets[packet.packet_name] = packet
        return self.tlm_packets

    def _log_error(self, message: str):
        Logger.error(f"{self.interface.name if self.interface else 'OSC'}: {message}")

    @staticmethod
    def _write(packet, item, value):
        match item.data_type:
            case "INT" | "UINT":
                value = [int(v) for v in value] if isinstance(value, list) else int(value)
            case "FLOAT":
                value = [float(v) for v in value] if isinstance(value, list) else float(value)
            case "STRING":
                value = str(value)
            case _:
                value = value if isinstance(value, bytes) else str(value).encode()
        packet.write_item(item, value, "RAW")
