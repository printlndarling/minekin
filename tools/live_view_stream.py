"""Serve the real game window as a loopback MJPEG stream.

This is the demo's frame source: ffmpeg grabs the virtual display the managed
Minecraft client already renders into, and this process hands those frames to the
dashboard. It is a read surface only — it starts no client, sends no input, and
keeps one frame in memory.

The stream is not a product video channel. It is reachable because the runner
publishes one loopback port; inside the container it listens on the interface the
published port forwards to, and `run.sh` writes the host side as 127.0.0.1. It
serves no files, accepts GET only, and names its one upstream command in argv.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

#: A frame older than this is not a live picture. The capture runs at `--fps`, so
#: two seconds is many missed frames, not jitter.
STALE_AFTER_S = 2.0

#: The JPEG start-of-image and end-of-image markers. ffmpeg's mjpeg muxer writes
#: concatenated JPEGs to the pipe, so these are the only frame boundaries there are.
SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


class MjpegParser:
    """Cut a byte stream into complete JPEG frames.

    Chunks do not line up with frames: one chunk can hold half a frame, and one
    frame can arrive across three chunks. The buffer keeps the unfinished tail and
    drops bytes before the next start marker, so a fragment of a frame that was
    already served never becomes a picture of its own.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        self._buffer.extend(chunk)
        frames: list[bytes] = []
        while True:
            start = self._buffer.find(SOI)
            if start < 0:
                # Keep only a trailing 0xff: it can be the first byte of the next marker.
                if self._buffer and self._buffer[-1] == 0xFF:
                    del self._buffer[:-1]
                else:
                    self._buffer.clear()
                break
            if start > 0:
                del self._buffer[:start]
            end = self._buffer.find(EOI, 2)
            if end < 0:
                break
            frames.append(bytes(self._buffer[: end + 2]))
            del self._buffer[: end + 2]
        return frames


class FrameRelay:
    """The newest frame, and a way for each viewer to wait for the next one."""

    def __init__(self, *, stale_after_s: float = STALE_AFTER_S) -> None:
        self._condition = threading.Condition()
        self._frame: bytes | None = None
        self._count = 0
        self._published_at: float | None = None
        self._error: str | None = None
        self._stale_after_s = stale_after_s

    def publish(self, frame: bytes) -> None:
        with self._condition:
            self._frame = frame
            self._count += 1
            self._published_at = time.monotonic()
            self._error = None
            self._condition.notify_all()

    def set_error(self, message: str) -> None:
        with self._condition:
            self._error = message
            self._condition.notify_all()

    def latest(self) -> tuple[int, bytes] | None:
        with self._condition:
            if self._frame is None:
                return None
            return self._count, self._frame

    def wait_for(self, after: int, timeout: float) -> tuple[int, bytes] | None:
        """The next frame newer than `after`, or None when `timeout` passes first."""
        deadline = time.monotonic() + timeout
        with self._condition:
            while self._count <= after or self._frame is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            return self._count, self._frame

    def status(self) -> dict[str, Any]:
        with self._condition:
            age = None if self._published_at is None else time.monotonic() - self._published_at
            streaming = (
                self._frame is not None
                and self._error is None
                and age is not None
                and age <= self._stale_after_s
            )
            return {
                "streaming": streaming,
                "frames": self._count,
                "last_frame_age_ms": None if age is None else round(age * 1000),
                "error": self._error,
            }


def capture_ffmpeg(
    relay: FrameRelay,
    command: Sequence[str],
    *,
    stop: threading.Event,
) -> None:
    """Run ffmpeg and publish every JPEG frame until it exits or `stop` is set.

    stderr is inherited deliberately: it lands in the run's own log beside the
    client's, so an ffmpeg that cannot open the display says so where the operator
    already looks. No frame is ever synthesized here.
    """
    try:
        process = subprocess.Popen(
            list(command),
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=0,
        )
    except OSError as error:
        relay.set_error(f"ffmpeg could not start: {error}")
        return
    parser = MjpegParser()
    assert process.stdout is not None
    try:
        while not stop.is_set():
            chunk = process.stdout.read(65536)
            if not chunk:
                break
            for frame in parser.feed(chunk):
                relay.publish(frame)
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        if not stop.is_set() and process.returncode not in (0, -15):
            relay.set_error(f"ffmpeg exited with status {process.returncode}")


def ffmpeg_command(
    *,
    ffmpeg: str,
    display: str,
    width: int,
    height: int,
    output_width: int,
    fps: int,
) -> list[str]:
    """The one capture command, spelled once so the log can name it."""
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "x11grab",
        "-draw_mouse",
        "0",
        "-framerate",
        str(fps),
        "-video_size",
        f"{width}x{height}",
        "-i",
        display,
        "-vf",
        f"scale={output_width}:-2",
        "-q:v",
        "6",
        "-f",
        "mjpeg",
        "pipe:1",
    ]


def make_handler(relay: FrameRelay) -> type[BaseHTTPRequestHandler]:
    class LiveViewHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"
        server_version = "MinekinLiveView/1"
        relay_ref: ClassVar[FrameRelay] = relay

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/status":
                self._json(HTTPStatus.OK, self.relay_ref.status())
                return
            if path == "/frame.jpg":
                latest = self.relay_ref.latest()
                if latest is None:
                    self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "no frame yet"})
                    return
                self._jpeg(latest[1])
                return
            if path == "/stream.mjpg":
                self._stream()
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "not a live view path"})

        def do_HEAD(self) -> None:
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self) -> None:
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _jpeg(self, frame: bytes) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(frame)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(frame)

        def _stream(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            sent = 0
            try:
                while True:
                    arrived = self.relay_ref.wait_for(sent, timeout=5.0)
                    if arrived is None:
                        # The capture is silent. A closed connection is better than
                        # pretending the last picture is still the world.
                        if self.relay_ref.status()["error"] is not None:
                            return
                        continue
                    sent, frame = arrived
                    self.wfile.write(b"--frame\r\n")
                    self.wfile.write(b"Content-Type: image/jpeg\r\n")
                    self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii"))
                    self.wfile.write(frame)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def log_message(self, format: str, *args: Any) -> None:
            del format, args

    return LiveViewHandler


class LiveViewServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.live_view_stream",
        description="Serve the runner's game display as a loopback MJPEG stream.",
    )
    parser.add_argument("--display", required=True, help="the X display, e.g. :99")
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--ffmpeg", default="/usr/bin/ffmpeg")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--output-width", type=int, default=960)
    parser.add_argument("--fps", type=int, default=8)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        print(f"live view: --port must be between 1 and 65535, got {args.port}", file=sys.stderr)
        return 2
    relay = FrameRelay()
    stop = threading.Event()
    command = ffmpeg_command(
        ffmpeg=args.ffmpeg,
        display=args.display,
        width=args.width,
        height=args.height,
        output_width=args.output_width,
        fps=args.fps,
    )
    capture = threading.Thread(
        target=capture_ffmpeg,
        args=(relay, command),
        kwargs={"stop": stop},
        name="minekin-live-capture",
        daemon=True,
    )
    server = LiveViewServer((args.host, args.port), make_handler(relay))
    capture.start()
    print(
        f"live view serving {args.display} on http://{args.host}:{server.server_port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        capture.join(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
