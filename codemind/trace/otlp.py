"""Read an OTLP trace export (binary protobuf) without a protobuf library.

The OpenTelemetry Java agent sends ``ExportTraceServiceRequest`` messages over HTTP. Only the
fields the page shows are read; every other field is skipped by its wire type, so a newer
agent that adds fields still decodes. Field numbers are from opentelemetry-proto
(``trace/v1/trace.proto``, ``common/v1/common.proto``, ``resource/v1/resource.proto``).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator

SPAN_KINDS = {0: "unspecified", 1: "internal", 2: "server", 3: "client", 4: "producer", 5: "consumer"}
STATUS_CODES = {0: "unset", 1: "ok", 2: "error"}


class OtlpError(ValueError):
    """The bytes are not a readable OTLP trace export."""


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if pos >= len(buf) or shift > 63:
            raise OtlpError("truncated or oversized varint")
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def fields(buf: bytes) -> Iterator[tuple[int, int, int | bytes]]:
    """Yield (field number, wire type, value) for each field of one message."""
    pos, end = 0, len(buf)
    while pos < end:
        key, pos = _varint(buf, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value, pos = buf[pos:pos + 8], pos + 8
        elif wire == 2:
            size, pos = _varint(buf, pos)
            value, pos = buf[pos:pos + size], pos + size
        elif wire == 5:
            value, pos = buf[pos:pos + 4], pos + 4
        else:
            raise OtlpError(f"unsupported wire type {wire}")
        if pos > end:
            raise OtlpError("field runs past the end of the message")
        yield number, wire, value


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace")


def _signed(value: int) -> int:
    return value - (1 << 64) if value >= 1 << 63 else value


def _any_value(buf: bytes) -> object:
    for number, wire, value in fields(buf):
        if number == 1 and wire == 2:
            return _text(value)
        if number == 2 and wire == 0:
            return bool(value)
        if number == 3 and wire == 0:
            return _signed(value)
        if number == 4 and wire == 1:
            return struct.unpack("<d", value)[0]
        if number == 5 and wire == 2:      # ArrayValue
            return [_any_value(v) for n, w, v in fields(value) if n == 1 and w == 2]
    return None                            # kvlist and bytes are not needed here


def _attributes(pairs: list[bytes]) -> dict[str, object]:
    out: dict[str, object] = {}
    for pair in pairs:
        key, value = "", None
        for number, wire, raw in fields(pair):
            if number == 1 and wire == 2:
                key = _text(raw)
            elif number == 2 and wire == 2:
                value = _any_value(raw)
        if key:
            out[key] = value
    return out


def _fixed64(raw: bytes) -> int:
    return struct.unpack("<Q", raw)[0] if len(raw) == 8 else 0


def _event(buf: bytes) -> dict:
    event = {"name": "", "time": 0, "attrs": []}
    for number, wire, value in fields(buf):
        if number == 1 and wire == 1:
            event["time"] = _fixed64(value)
        elif number == 2 and wire == 2:
            event["name"] = _text(value)
        elif number == 3 and wire == 2:
            event["attrs"].append(value)
    event["attrs"] = _attributes(event["attrs"])
    return event


def _span(buf: bytes) -> dict:
    span = {"trace_id": "", "span_id": "", "parent_id": "", "name": "", "kind": "unspecified",
            "start": 0, "end": 0, "attrs": [], "events": [], "status": "unset", "status_message": ""}
    for number, wire, value in fields(buf):
        if wire == 2:
            if number == 1:
                span["trace_id"] = value.hex()
            elif number == 2:
                span["span_id"] = value.hex()
            elif number == 4:
                span["parent_id"] = value.hex()
            elif number == 5:
                span["name"] = _text(value)
            elif number == 9:
                span["attrs"].append(value)
            elif number == 11:
                span["events"].append(_event(value))
            elif number == 15:
                for n, w, v in fields(value):
                    if n == 2 and w == 2:
                        span["status_message"] = _text(v)
                    elif n == 3 and w == 0:
                        span["status"] = STATUS_CODES.get(v, "unset")
        elif wire == 0 and number == 6:
            span["kind"] = SPAN_KINDS.get(value, "unspecified")
        elif wire == 1 and number == 7:
            span["start"] = _fixed64(value)
        elif wire == 1 and number == 8:
            span["end"] = _fixed64(value)
    span["attrs"] = _attributes(span["attrs"])
    if len(span["trace_id"]) != 32 or len(span["span_id"]) != 16:
        raise OtlpError("a span without a 16-byte trace id and an 8-byte span id")
    return span


def decode_traces(body: bytes) -> list[dict]:
    """The spans in one ``ExportTraceServiceRequest``, each with ``service`` and ``scope`` added.

    Raises :class:`OtlpError` when the bytes are not such a message.
    """
    return decode_traces_limited(body, None)[0]


def decode_traces_limited(body: bytes, max_spans: int | None) -> tuple[list[dict], int]:
    """Like :func:`decode_traces`, but at most *max_spans* spans are decoded; the rest are only
    counted. Returns ``(spans, spans not decoded)``."""
    spans: list[dict] = []
    skipped = 0
    try:
        for number, wire, resource_spans in fields(body):
            if number != 1 or wire != 2:
                continue
            service, scopes = "", []
            for n, w, value in fields(resource_spans):
                if n == 1 and w == 2:      # Resource: only service.name is kept
                    attrs = _attributes([v for rn, rw, v in fields(value) if rn == 1 and rw == 2])
                    service = str(attrs.get("service.name") or "")
                elif n == 2 and w == 2:
                    scopes.append(value)
            for scope_spans in scopes:
                scope, raw_spans = "", []
                for n, w, value in fields(scope_spans):
                    if n == 1 and w == 2:
                        for sn, sw, sv in fields(value):
                            if sn == 1 and sw == 2:
                                scope = _text(sv)
                    elif n == 2 and w == 2:
                        raw_spans.append(value)
                for raw in raw_spans:
                    if max_spans is not None and len(spans) >= max_spans:
                        skipped += 1
                        continue
                    span = _span(raw)
                    span["service"], span["scope"] = service, scope
                    spans.append(span)
    except (struct.error, IndexError) as exc:
        raise OtlpError(str(exc)) from exc
    return spans, skipped
