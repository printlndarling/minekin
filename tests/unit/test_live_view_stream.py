"""The live view only serves frames it actually captured, and says when it has none."""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
from tools import live_view_stream as live

FRAME_ONE = b"\xff\xd8one\xff\xd9"
FRAME_TWO = b"\xff\xd8two\xff\xd9"


def test_parser_cuts_frames_that_arrive_across_chunks() -> None:
    parser = live.MjpegParser()
    assert parser.feed(FRAME_ONE[:3]) == []
    assert parser.feed(FRAME_ONE[3:] + FRAME_TWO[:2]) == [FRAME_ONE]
    assert parser.feed(FRAME_TWO[2:]) == [FRAME_TWO]


def test_parser_drops_a_partial_frame_before_the_next_start_marker() -> None:
    parser = live.MjpegParser()
    assert parser.feed(b"junk\xff\xd8half") == []
    assert parser.feed(b"-frame\xff\xd9tail" + FRAME_TWO) == [
        b"\xff\xd8half-frame\xff\xd9",
        FRAME_TWO,
    ]


def test_status_without_a_frame_names_that_it_is_not_streaming() -> None:
    relay = live.FrameRelay()
    status = relay.status()
    assert status == {
        "streaming": False,
        "frames": 0,
        "last_frame_age_ms": None,
        "error": None,
    }


def test_status_stops_calling_an_old_frame_live() -> None:
    relay = live.FrameRelay(stale_after_s=0.02)
    relay.publish(FRAME_ONE)
    assert relay.status()["streaming"] is True
    time.sleep(0.05)
    assert relay.status()["streaming"] is False
    assert relay.status()["frames"] == 1


def test_capture_failure_is_a_named_error_not_a_blank_picture() -> None:
    relay = live.FrameRelay()
    relay.set_error("ffmpeg could not start: missing")
    status = relay.status()
    assert status["streaming"] is False
    assert status["error"] == "ffmpeg could not start: missing"


def test_ffmpeg_command_grabs_the_named_display() -> None:
    command = live.ffmpeg_command(
        ffmpeg="/usr/bin/ffmpeg",
        display=":99",
        width=1280,
        height=720,
        output_width=960,
        fps=8,
    )
    assert command[0] == "/usr/bin/ffmpeg"
    assert "-f" in command and command[command.index("-f") + 1] == "x11grab"
    assert command[command.index("-i") + 1] == ":99"
    assert "1280x720" in command
    assert "pipe:1" in command


def _serve(relay: live.FrameRelay) -> tuple[live.LiveViewServer, threading.Thread]:
    server = live.LiveViewServer(("127.0.0.1", 0), live.make_handler(relay))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _get(server: live.LiveViewServer, path: str) -> tuple[int, bytes, str]:
    port = server.server_address[1]
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as response:
        return response.status, response.read(), response.headers.get("Content-Type", "")


def test_http_status_and_frame_come_from_the_relay() -> None:
    relay = live.FrameRelay()
    server, thread = _serve(relay)
    try:
        status, body, content_type = _get(server, "/status")
        assert status == 200
        assert content_type.startswith("application/json")
        assert json.loads(body)["streaming"] is False

        relay.publish(FRAME_ONE)
        status, body, content_type = _get(server, "/frame.jpg")
        assert status == 200
        assert content_type == "image/jpeg"
        assert body == FRAME_ONE
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_stream_response_is_multipart_mjpeg_and_carries_the_frame() -> None:
    relay = live.FrameRelay()
    server, thread = _serve(relay)
    port = server.server_address[1]
    relay.publish(FRAME_ONE)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
            client.sendall(b"GET /stream.mjpg HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
            received = b""
            deadline = time.monotonic() + 3
            while FRAME_ONE not in received and time.monotonic() < deadline:
                chunk = client.recv(4096)
                if not chunk:
                    break
                received += chunk
        assert b"multipart/x-mixed-replace" in received
        assert FRAME_ONE in received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_stream_does_not_serve_arbitrary_files() -> None:
    relay = live.FrameRelay()
    server, thread = _serve(relay)
    try:
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(
                f"http://127.0.0.1:{server.server_address[1]}/etc/passwd", timeout=3
            )
        assert refused.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
