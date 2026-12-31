"""Mock SMTP relay: captures every message sent to it (MVP3 M3-14; TC-4.16-05, TC-SAFE-03).

The operator's relay (SRS 3.3) is replaced in tests by :class:`MockSmtpRelay`, a small SMTP
server on ``127.0.0.1`` that speaks the subset ``smtplib`` uses (``EHLO``/``HELO``, ``AUTH
PLAIN`` and ``AUTH LOGIN``, ``MAIL FROM``, ``RCPT TO``, ``DATA``, ``RSET``, ``NOOP``,
``QUIT``) and keeps every message it accepts in :attr:`MockSmtpRelay.captured`: the envelope
sender, the envelope recipients and the parsed message. Nothing is ever relayed onwards.

``fail_next`` makes the next ``MAIL FROM`` answer ``451`` (a temporary relay failure), so a
sender's failure handling can be tested. No TLS: the product's SMTP client uses
``security=none`` only against this relay (outside production).

    with MockSmtpRelay() as relay:
        ...  # send to relay.host, relay.port
        assert [m.rcpt_to for m in relay.captured] == [["me@example.edu"]]
"""

import base64
import socketserver
import threading
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage
from types import TracebackType


@dataclass(frozen=True)
class CapturedMail:
    mail_from: str
    rcpt_to: list[str]
    data: bytes
    auth_user: str | None

    @property
    def message(self) -> EmailMessage:
        parsed = message_from_bytes(self.data, policy=policy.default)
        if not isinstance(parsed, EmailMessage):
            raise TypeError("not an email message")
        return parsed


@dataclass
class RelayState:
    captured: list[CapturedMail] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)  # every command verb, in order
    fail_next: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


def _address(argument: str) -> str:
    """``FROM:<a@b>`` or ``TO:<a@b> SIZE=1`` → ``a@b``."""
    value = argument.split(":", 1)[1].strip() if ":" in argument else argument
    value = value.split(" ", 1)[0]
    return value.strip("<>")


class _Handler(socketserver.StreamRequestHandler):
    server: "_Server"

    def reply(self, line: str) -> None:
        self.wfile.write(f"{line}\r\n".encode())
        self.wfile.flush()

    def readline(self) -> str | None:
        raw = self.rfile.readline(65536)
        if not raw:
            return None
        return raw.decode("utf-8", "replace").rstrip("\r\n")

    def handle(self) -> None:
        state = self.server.state
        mail_from: str | None = None
        rcpt_to: list[str] = []
        auth_user: str | None = None
        self.reply("220 mock-smtp ready")
        while (line := self.readline()) is not None:
            verb, _, argument = line.partition(" ")
            verb = verb.upper()
            with state.lock:
                state.commands.append(verb)
            if verb in ("EHLO", "HELO"):
                if verb == "EHLO":
                    self.reply("250-mock-smtp")
                    self.reply("250-AUTH PLAIN LOGIN")
                    self.reply("250 8BITMIME")
                else:
                    self.reply("250 mock-smtp")
            elif verb == "AUTH":
                mechanism, _, initial = argument.partition(" ")
                if mechanism.upper() == "PLAIN":
                    if not initial:
                        self.reply("334 ")
                        initial = self.readline() or ""
                    parts = base64.b64decode(initial).split(b"\0")
                    auth_user = parts[1].decode() if len(parts) == 3 else None
                elif mechanism.upper() == "LOGIN":
                    self.reply("334 VXNlcm5hbWU6")
                    auth_user = base64.b64decode(self.readline() or "").decode()
                    self.reply("334 UGFzc3dvcmQ6")
                    self.readline()
                else:
                    self.reply("504 unrecognised mechanism")
                    continue
                self.reply("235 authenticated")
            elif verb == "MAIL":
                with state.lock:
                    failing = state.fail_next > 0
                    if failing:
                        state.fail_next -= 1
                if failing:
                    self.reply("451 temporary relay failure")
                    continue
                mail_from, rcpt_to = _address(argument), []
                self.reply("250 OK")
            elif verb == "RCPT":
                if mail_from is None:
                    self.reply("503 MAIL first")
                    continue
                rcpt_to.append(_address(argument))
                self.reply("250 OK")
            elif verb == "DATA":
                if mail_from is None or not rcpt_to:
                    self.reply("503 RCPT first")
                    continue
                self.reply("354 end with <CRLF>.<CRLF>")
                lines: list[bytes] = []
                while True:
                    raw = self.rfile.readline(1 << 20)
                    if not raw or raw in (b".\r\n", b".\n"):
                        break
                    lines.append(raw[1:] if raw.startswith(b"..") else raw)
                with state.lock:
                    state.captured.append(
                        CapturedMail(mail_from, list(rcpt_to), b"".join(lines), auth_user)
                    )
                mail_from, rcpt_to = None, []
                self.reply("250 OK queued")
            elif verb == "RSET":
                mail_from, rcpt_to = None, []
                self.reply("250 OK")
            elif verb == "NOOP":
                self.reply("250 OK")
            elif verb == "QUIT":
                self.reply("221 bye")
                return
            else:
                self.reply("502 not implemented")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, state: RelayState) -> None:
        self.state = state
        super().__init__(("127.0.0.1", 0), _Handler)


class MockSmtpRelay:
    """A capturing SMTP relay on a free local port, for the length of a ``with`` block."""

    def __init__(self) -> None:
        self.state = RelayState()
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def host(self) -> str:
        return "127.0.0.1"

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("the relay is not running")
        return int(self._server.server_address[1])

    @property
    def captured(self) -> list[CapturedMail]:
        with self.state.lock:
            return list(self.state.captured)

    def fail_next(self, times: int = 1) -> None:
        with self.state.lock:
            self.state.fail_next += times

    def clear(self) -> None:
        with self.state.lock:
            self.state.captured.clear()
            self.state.commands.clear()
            self.state.fail_next = 0

    def start(self) -> "MockSmtpRelay":
        self._server = _Server(self.state)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def __enter__(self) -> "MockSmtpRelay":
        return self.start()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()
