import asyncio
import json

import pytest

from app.http_boundary import BODY_LIMIT, JSON_LIMIT, HttpBoundary


def invoke(chunks, headers=(), method="POST"):
    sent, received = [], []
    messages = [
        {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
        for i, chunk in enumerate(chunks)
    ]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def downstream(scope, receive, send):
        received.append(await receive())
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    scope = {
        "type": "http",
        "method": method,
        "scheme": "http",
        "headers": [(b"host", b"testserver"), *headers],
    }
    asyncio.run(HttpBoundary(downstream)(scope, receive, send))
    return next(
        item["status"] for item in sent if item["type"] == "http.response.start"
    ), received


@pytest.mark.parametrize(
    "raw",
    [
        b'{"x":1,"x":2}',
        b'{"x":{"a":1,"a":2}}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":1e999}',
        b"[]",
        b"null",
        b'"text"',
        b"{",
        b'{"x":"\xff"}',
    ],
)
def test_bad_json_never_reaches_application(raw):
    status, received = invoke([raw], [(b"content-type", b"application/json")])
    assert status == 422 and received == []


@pytest.mark.parametrize(
    "origin",
    [
        b"https://testserver",
        b"http://other.invalid",
        b"null",
        b"http://testserver@other.invalid",
        b"http://testserver/path",
        b"http://testserver?q=1",
    ],
)
def test_foreign_or_malformed_origin_rejected(origin):
    status, received = invoke([b"{}"], [(b"origin", origin)])
    assert status == 403 and received == []


def test_chunked_body_is_replayed_exactly_once():
    status, received = invoke(
        [b'{"a":', b"1}"],
        [(b"content-type", b"application/json"), (b"origin", b"http://testserver")],
    )
    assert status == 204 and received == [
        {"type": "http.request", "body": b'{"a":1}', "more_body": False}
    ]


@pytest.mark.parametrize(
    "content_type,limit",
    [(b"application/json", JSON_LIMIT), (b"multipart/form-data", BODY_LIMIT)],
)
def test_actual_bytes_enforce_limit_despite_false_content_length(content_type, limit):
    status, received = invoke(
        [b"x" * limit, b"x"],
        [(b"content-type", content_type), (b"content-length", b"1")],
    )
    assert status == 413 and received == []


def test_cross_site_fetch_rejected_even_without_origin():
    assert invoke([b"{}"], [(b"sec-fetch-site", b"cross-site")])[0] == 403


def test_read_only_request_can_come_from_another_origin():
    assert invoke([b""], [(b"origin", b"http://other.invalid")], method="GET")[0] == 204
