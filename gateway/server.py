"""Loopback Dashboard reads and explicit identity, config, model-test and stop requests.

The web layer remains outside Core. Writes share the same origin and CSRF guard;
model testing can call a provider but cannot issue game inputs. Reads are projected
from current persisted state, and overlapping control/test requests are serialized.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import threading
from collections.abc import Callable, Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar, cast
from urllib.parse import parse_qs, urlparse

from gateway import server_config
from gateway.config_write import (
    CONFIG_PATH,
    CONFIG_SAVE_PATH,
    MAX_CONFIG_BODY_BYTES,
    config_read,
    save_from_request,
)
from gateway.config_write import (
    SCHEMA as CONFIG_SCHEMA,
)
from gateway.dashboard_assets import DashboardAssets
from gateway.goal_read import GOAL_PATH, goal_read
from gateway.identity import (
    CSRF_HEADER,
    IDENTITY_PATH,
    IDENTITY_SCHEMA,
    MAX_RENAME_BODY_BYTES,
    RENAME_PATH,
    authorize_write,
    identity_read,
    new_csrf_token,
    refusal,
    rename_from_request,
)
from gateway.memory_read import MEMORY_PATH, memory_read
from gateway.model_test import MAX_BODY_BYTES as MAX_MODEL_TEST_BODY_BYTES
from gateway.model_test import MODEL_TEST_PATH, test_from_request
from gateway.model_test import SCHEMA as MODEL_TEST_SCHEMA
from gateway.readmodel import (
    ALERTS_PATH,
    DEFAULT_TIMELINE_LIMIT,
    MAX_TIMELINE_LIMIT,
    ROUTES,
    SNAPSHOT_PATH,
    TIMELINE_PATH,
    alerts_payload,
    build_snapshot,
    build_timeline,
)
from gateway.recipe_read import RECIPE_PATH, recipe_read
from gateway.session_control import (
    MAX_STOP_BODY_BYTES,
    SESSION_PATH,
    SESSION_PAUSE_PATH,
    SESSION_RESUME_PATH,
    SESSION_STOP_PATH,
    pause_from_request,
    resume_from_request,
    session_read,
    stop_from_request,
)
from gateway.session_control import (
    SCHEMA as SESSION_SCHEMA,
)
from gateway.session_jobs import ACTIVE, JOB_PATH, START_PATH, SessionJobs
from gateway.session_jobs import SCHEMA as JOB_SCHEMA
from minekin_core.adapters.system.clock import SystemClock
from minekin_core.application.ports.clock import Clock
from minekin_core.cli.session import select_kin, stop_session
from minekin_core.domain.errors import MinekinError

DEFAULT_PORT = 8787
#: A number the operator can raise, and a ceiling so one query cannot ask the ledger to
#: sort the whole table for a panel that shows fifty rows.
TIMELINE_PARAMETER = "limit"

#: The whole authorized surface, methods and all: the three frozen reads, the identity
#: read the rename form reviews, the config read the settings form reviews, the goal read the
#: task panel reviews, the session read, the recipe-coverage read the boundary panel reviews,
#: the memory read the memory panel shows, and the explicit rename, config save, model test,
#: stop, pause and resume requests. `--routes` prints this so the verb scan sees a POST
#: only where one is sanctioned. The goal, recipe and memory paths are reads only — setting
#: a goal stays the config write's job, the recipe catalog is product data no operator
#: edits, and memory is written by the judging sites in Core, never from this surface.
ROUTE_TABLE: tuple[tuple[str, str], ...] = (
    *(("GET", path) for path in ROUTES),
    ("GET", IDENTITY_PATH),
    ("POST", RENAME_PATH),
    ("GET", CONFIG_PATH),
    ("POST", CONFIG_SAVE_PATH),
    ("POST", MODEL_TEST_PATH),
    ("GET", server_config.SERVER_CONFIG_PATH),
    ("POST", server_config.SERVER_SAVE_PATH),
    ("POST", server_config.SERVER_PROBE_PATH),
    ("GET", GOAL_PATH),
    ("GET", SESSION_PATH),
    ("POST", SESSION_STOP_PATH),
    ("POST", SESSION_PAUSE_PATH),
    ("POST", SESSION_RESUME_PATH),
    ("GET", JOB_PATH),
    ("POST", START_PATH),
    ("GET", RECIPE_PATH),
    ("GET", MEMORY_PATH),
)


class ReadService:
    """The Dashboard's reads and authorized requests as callables.

    The CSRF token is generated once per process and handed out only by the same-origin
    identity, config and session reads; every write echoes it back, so a page that could not read
    it (any origin but this one) cannot write either.
    """

    def __init__(self, *, root: Path, kin_selector: str | None, clock: Clock) -> None:
        self._root = root
        self._kin_selector = kin_selector
        self._clock = clock
        self._control_lock = threading.Lock()
        self._model_test_lock = threading.Lock()
        self._server_probe_lock = threading.Lock()
        self.jobs = SessionJobs(root, kin_selector)
        self.csrf_token = new_csrf_token()

    def snapshot(self) -> dict[str, Any]:
        return build_snapshot(self._root, kin_selector=self._kin_selector, clock=self._clock)

    def timeline(self, limit: int) -> list[dict[str, Any]]:
        return build_timeline(self._root, kin_selector=self._kin_selector, limit=limit)

    def alerts(self) -> dict[str, Any]:
        return alerts_payload(
            str(select_kin(self._root, self._kin_selector)), self._clock.utc_now().isoformat()
        )

    def identity(self) -> dict[str, Any]:
        return identity_read(
            self._root,
            kin_selector=self._kin_selector,
            clock=self._clock,
            csrf_token=self.csrf_token,
        )

    def rename(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        return rename_from_request(self._root, kin_selector=self._kin_selector, body=body)

    def config(self) -> dict[str, Any]:
        return config_read(self._root, clock=self._clock, csrf_token=self.csrf_token)

    def goal(self) -> dict[str, Any]:
        return goal_read(self._root, clock=self._clock, csrf_token=self.csrf_token)

    def recipes(self) -> dict[str, Any]:
        return recipe_read(clock=self._clock)

    def memory(self) -> dict[str, Any]:
        return memory_read(self._root, kin_selector=self._kin_selector, clock=self._clock)

    def save_config(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        return save_from_request(self._root, body=body)

    def server_config(self) -> dict[str, Any]:
        return server_config.server_read(self._root, clock=self._clock, csrf_token=self.csrf_token)

    def save_server(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        try:
            return server_config.save_from_request(self._root, body=body)
        except (sqlite3.Error, OSError):
            return refusal(
                500,
                "server_storage_failed",
                "Server settings could not be saved.",
                schema=server_config.SCHEMA,
            )

    def probe_server(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        if not self._server_probe_lock.acquire(blocking=False):
            return refusal(
                409,
                "server_probe_in_progress",
                "A server probe is already running.",
                schema=server_config.SCHEMA,
            )
        try:
            return server_config.probe_from_request(self._root, body=body)
        except (sqlite3.Error, OSError):
            return refusal(
                500,
                "server_storage_failed",
                "Server settings could not be read.",
                schema=server_config.SCHEMA,
            )
        finally:
            self._server_probe_lock.release()

    def test_model(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        if not self._model_test_lock.acquire(blocking=False):
            return refusal(
                409,
                "model_test_in_progress",
                "已有模型连接测试正在执行。",
                schema=MODEL_TEST_SCHEMA,
            )
        try:
            return test_from_request(self._root, body=body)
        finally:
            self._model_test_lock.release()

    def session(self) -> dict[str, Any]:
        result = session_read(
            self._root,
            kin_selector=self._kin_selector,
            clock=self._clock,
            csrf_token=self.csrf_token,
        )
        job = self.jobs.read().get("job")
        result["availableControls"].append("start")
        result["unavailableControls"].pop("start", None)
        if job is not None and job.get("phase") in ACTIVE:
            result["stopAllowed"] = True
        # The pause object is composed from the managed job rather than from the session
        # state: a pause is a control fact, and the frozen state machine has no PAUSED.
        pause = self.jobs.pause_document()
        result["pause"] = pause
        state = pause["state"]
        if state == "running":
            result["availableControls"].append("pause")
            result["unavailableControls"].pop("pause", None)
            result["unavailableControls"]["resume"] = "this session is not paused"
        elif state == "pausing":
            result["unavailableControls"]["pause"] = "a pause request is already being applied"
            result["unavailableControls"]["resume"] = "the pause has not taken effect yet"
        elif state == "paused":
            result["availableControls"].append("resume")
            result["unavailableControls"].pop("resume", None)
            result["unavailableControls"]["pause"] = "this session is already paused"
        elif state == "resuming":
            result["unavailableControls"]["pause"] = "the session is resuming"
            result["unavailableControls"]["resume"] = "a resume request is already being applied"
        else:
            reason = str(pause["reason"] or "a pause is not available for this session")
            result["unavailableControls"]["pause"] = reason
            result["unavailableControls"]["resume"] = reason
        return result

    def start(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        with self._control_lock:
            try:
                return self.jobs.start(body)
            except MinekinError as error:
                return refusal(400, "start_refused", error.category.value, schema=JOB_SCHEMA)
            except (OSError, sqlite3.Error, ValueError):
                return refusal(
                    500,
                    "start_preparation_failed",
                    "Configuration or storage could not be prepared.",
                    schema=JOB_SCHEMA,
                )

    def stop(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        # One control write at a time: the lock serialises a double-click so the second stop
        # waits for the first to run rather than racing it through `stop_session`.
        with self._control_lock:
            if set(body) != {"confirm"} or body.get("confirm") is not True:
                return refusal(
                    400, "invalid_request", "confirm=true is required", schema=SESSION_SCHEMA
                )
            cancelled = self.jobs.request_stop()
            if (
                cancelled
                and session_read(
                    self._root,
                    kin_selector=self._kin_selector,
                    clock=self._clock,
                    csrf_token=self.csrf_token,
                )["state"]
                == "idle"
            ):
                report = stop_session(self._root, kin_selector=self._kin_selector)
                return 202, {
                    "schemaVersion": SESSION_SCHEMA,
                    "state": "idle",
                    "report": report.as_dict(),
                    "jobCancelRequested": True,
                }
            return stop_from_request(self._root, kin_selector=self._kin_selector, body=body)

    def pause(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        # Serialised with start and stop: a pause and a stop must not race the same job.
        with self._control_lock:
            return pause_from_request(self.jobs, body)

    def resume(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        with self._control_lock:
            return resume_from_request(self.jobs, body)


class ReadRequestHandler(BaseHTTPRequestHandler):
    """GET on a read path, a sanctioned write POST, or a refusal.

    The refusal matters as much as the read: `404` is what makes the frontend's
    `contract_mismatch` branch ("Gateway 只读接口尚未实现") true rather than a guess, and
    `405` is the answer to a verb this surface does not have on a given path. A POST to
    Requests outside the explicit route table get a refusal.
    """

    protocol_version = "HTTP/1.1"
    server_version = "MinekinGateway/1"
    service: ClassVar[ReadService]
    dashboard_assets: ClassVar[DashboardAssets | None] = None

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if self.dashboard_assets is not None:
            asset = self.dashboard_assets.get(parsed.path)
            if asset is not None:
                if parsed.path in ("/", "/index.html") and not parsed.query:
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/?adapter=gateway&gateway=.")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", asset.content_type)
                self.send_header("Content-Length", str(len(asset.body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(asset.body)
                return
        if parsed.path == JOB_PATH:
            self._respond(HTTPStatus.OK, self.service.jobs.read())
            return
        if parsed.path == SNAPSHOT_PATH:
            self._respond(HTTPStatus.OK, self.service.snapshot())
            return
        if parsed.path == TIMELINE_PATH:
            limit = _timeline_limit(parse_qs(parsed.query).get(TIMELINE_PARAMETER))
            if isinstance(limit, str):
                self._respond(HTTPStatus.BAD_REQUEST, {"error": limit})
                return
            self._respond(HTTPStatus.OK, self.service.timeline(limit))
            return
        if parsed.path == ALERTS_PATH:
            self._respond(HTTPStatus.OK, self.service.alerts())
            return
        if parsed.path == IDENTITY_PATH:
            self._respond(HTTPStatus.OK, self.service.identity())
            return
        if parsed.path == CONFIG_PATH:
            self._respond(HTTPStatus.OK, self.service.config())
            return
        if parsed.path == server_config.SERVER_CONFIG_PATH:
            self._respond(HTTPStatus.OK, self.service.server_config())
            return
        if parsed.path == GOAL_PATH:
            self._respond(HTTPStatus.OK, self.service.goal())
            return
        if parsed.path == SESSION_PATH:
            self._respond(HTTPStatus.OK, self.service.session())
            return
        if parsed.path == RECIPE_PATH:
            self._respond(HTTPStatus.OK, self.service.recipes())
            return
        if parsed.path == MEMORY_PATH:
            self._respond(HTTPStatus.OK, self.service.memory())
            return
        self._respond(HTTPStatus.NOT_FOUND, {"error": f"{parsed.path} is not a read model path"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == server_config.SERVER_SAVE_PATH:
            self._handle_write(
                server_config.MAX_BODY_BYTES, server_config.SCHEMA, self.service.save_server
            )
            return
        if parsed.path == server_config.SERVER_PROBE_PATH:
            self._handle_write(
                server_config.MAX_BODY_BYTES, server_config.SCHEMA, self.service.probe_server
            )
            return
        if parsed.path == RENAME_PATH:
            self._handle_write(MAX_RENAME_BODY_BYTES, IDENTITY_SCHEMA, self.service.rename)
            return
        if parsed.path == CONFIG_SAVE_PATH:
            self._handle_write(MAX_CONFIG_BODY_BYTES, CONFIG_SCHEMA, self.service.save_config)
            return
        if parsed.path == MODEL_TEST_PATH:
            self._handle_write(
                MAX_MODEL_TEST_BODY_BYTES, MODEL_TEST_SCHEMA, self.service.test_model
            )
            return
        if parsed.path == SESSION_STOP_PATH:
            self._handle_write(MAX_STOP_BODY_BYTES, SESSION_SCHEMA, self.service.stop)
            return
        if parsed.path == SESSION_PAUSE_PATH:
            self._handle_write(MAX_STOP_BODY_BYTES, SESSION_SCHEMA, self.service.pause)
            return
        if parsed.path == SESSION_RESUME_PATH:
            self._handle_write(MAX_STOP_BODY_BYTES, SESSION_SCHEMA, self.service.resume)
            return
        if parsed.path == START_PATH:
            self._handle_write(1024, JOB_SCHEMA, self.service.start)
            return
        self._refuse()

    def _handle_write(
        self,
        max_body_bytes: int,
        schema: str,
        commit: Callable[[Mapping[str, Any]], tuple[int, dict[str, Any]]],
    ) -> None:
        """One read-body → authorize → parse → commit flow, shared by every sanctioned write.

        The rename and the config save differ only by their byte cap, their schema label and
        the service call that commits, so the security-sensitive sequence — read before
        authorizing, authorize before parsing, never interpret JSON from a request that failed
        a source check — is written once rather than copied onto the next write surface.
        """

        raw, guard = self._read_body(max_body_bytes, schema)
        if guard is not None:
            self._respond(*guard)
            return
        denial = authorize_write(
            origin=self.headers.get("Origin"),
            host=self.headers.get("Host"),
            content_type=self.headers.get("Content-Type"),
            supplied_token=self.headers.get(CSRF_HEADER),
            csrf_token=self.service.csrf_token,
            schema=schema,
        )
        if denial is not None:
            self._respond(*denial)
            return
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._respond(
                *refusal(
                    400, "invalid_request", "the request body is not valid JSON", schema=schema
                )
            )
            return
        if not isinstance(document, dict):
            self._respond(
                *refusal(
                    400, "invalid_request", "the request body must be a JSON object", schema=schema
                )
            )
            return
        # A decoded JSON object always has string keys; the `dict` check above is the runtime proof.
        self._respond(*commit(cast("dict[str, Any]", document)))

    def _read_body(
        self, max_body_bytes: int, schema: str
    ) -> tuple[bytes, tuple[int, dict[str, Any]] | None]:
        """The request body, or the refusal that stopped before reading it.

        An oversized body also flags the connection to close: the bytes are left unread on
        the socket, and a keep-alive connection must not hand them to the next request.
        """

        declared = self.headers.get("Content-Length")
        if not declared or not declared.isdigit():
            return b"", refusal(
                400, "invalid_request", "a write must declare a Content-Length", schema=schema
            )
        size = int(declared)
        if size > max_body_bytes:
            self.close_connection = True
            return b"", refusal(
                413, "invalid_request", "the request body is too large", schema=schema
            )
        return self.rfile.read(size), None

    def _refuse(self) -> None:
        # A refused verb may still carry a body this handler never reads. On Windows a socket
        # closed while receive data is pending sends RST (the peer sees WinError 10053), and a
        # keep-alive connection must not hand those leftover bytes to the next request — so
        # drain them first, and only flag the connection closed when it is too large to read.
        self._discard_request_body()
        self._respond(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "the read model serves GET only"})

    def _discard_request_body(self) -> None:
        # Read the declared body so a keep-alive socket never hands it to the next request and
        # Windows never RSTs a close that leaves receive data pending. A body larger than the
        # write cap is not worth buffering — flag the connection closed and leave it unread.
        declared = self.headers.get("Content-Length")
        if not declared or not declared.isdigit():
            return
        size = int(declared)
        if size > MAX_STOP_BODY_BYTES:
            self.close_connection = True
            return
        self.rfile.read(size)

    def do_PUT(self) -> None:
        self._refuse()

    def do_PATCH(self) -> None:
        self._refuse()

    def do_DELETE(self) -> None:
        self._refuse()

    def do_HEAD(self) -> None:
        # `BaseHTTPRequestHandler` would not send a body for HEAD anyway; refusing the
        # verb keeps the answer the same one the other four get.
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, sort_keys=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        # One JSON document per line on stdout would be the audit trail of a service that
        # keeps state; this one answers a poll every few seconds, so the request log is
        # noise a reader has to scroll past to find the start-up line.
        del format, args


def _timeline_limit(raw: list[str] | None) -> int | str:
    """The requested limit, or the message that says why it was refused."""

    if raw is None or not raw:
        return DEFAULT_TIMELINE_LIMIT
    try:
        limit = int(raw[0])
    except ValueError:
        return f"{TIMELINE_PARAMETER}={raw[0]!r} is not an integer"
    if not 1 <= limit <= MAX_TIMELINE_LIMIT:
        return f"{TIMELINE_PARAMETER} must be between 1 and {MAX_TIMELINE_LIMIT}"
    return limit


class GatewayServer(ThreadingHTTPServer):
    """The loopback socket. `allow_reuse_address` so a restart does not wait a minute."""

    allow_reuse_address = True
    daemon_threads = True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gateway.server",
        description=(
            "Serve Dashboard reads over loopback, plus identity rename, config save, "
            "model connection testing and managed session start/stop. "
            "It cannot pause, resume, or directly move a player."
        ),
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path.home() / ".minekin",
        help="the same root `minekin init` writes to (MINEKIN_HOME)",
    )
    parser.add_argument(
        "--kin",
        default=None,
        help="which Kin to report; required once the root holds more than one",
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="bind address; loopback unless you mean otherwise"
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--dashboard-dir",
        type=Path,
        default=None,
        help="optionally serve a trusted dashboard build (dashboard/dist) on this same port",
    )
    parser.add_argument(
        "--routes",
        action="store_true",
        help="print the route table with its methods and exit (the verb scan reads it)",
    )
    return parser


def print_routes() -> int:
    for method, path in ROUTE_TABLE:
        print(f"{method} {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.routes:
        return print_routes()

    try:
        dashboard_assets = DashboardAssets(args.dashboard_dir) if args.dashboard_dir else None
    except (OSError, ValueError) as error:
        print(f"gateway cannot load dashboard build: {type(error).__name__}", file=sys.stderr)
        return 1

    clock: Clock = SystemClock()
    service = ReadService(root=args.data_root, kin_selector=args.kin, clock=clock)
    ReadRequestHandler.service = service
    ReadRequestHandler.dashboard_assets = dashboard_assets
    try:
        # One read up front: a root that is missing or holds two Kins is an operator
        # mistake, and it is cheaper to say so before a browser starts polling.
        service.snapshot()
    except MinekinError as error:
        print(f"gateway cannot read {args.data_root}: {error.safe_message}", file=sys.stderr)
        return 1

    server = GatewayServer((args.host, args.port), ReadRequestHandler)
    print(
        f"gateway reading {args.data_root} on http://{args.host}:{server.server_port}", flush=True
    )
    for method, path in ROUTE_TABLE:
        print(f"{method} {path}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.jobs.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
