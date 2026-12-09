"""Allowlist egress proxy for sandboxed orchestration turns (HU-10).

This file runs *inside* a small Docker container, not in Baton: `baton.egress`
passes its source to `python3 -I -c` on the agents' sandbox image. It must stay
standard-library only and work on Python 3.11 (the image's Debian Python).

The worker or colleague container sits on an `--internal` Docker network with
no route out. Its only way out is this proxy, which is attached to both that
network and Docker's default bridge. The proxy accepts `CONNECT host:port`
only (HTTPS tunnels), and only when:

- the host is in the allowlist (an exact name, or a suffix entry such as
  `.example.com` that matches `api.example.com` but not `example.com`);
- the port is allowed (443 by default);
- every address the name resolves to is a public one (no host, LAN or
  metadata addresses), and the tunnel goes to the address that was checked.

Every decision is printed as one JSON line, so `docker logs` is the evidence.

`--forward` (GN-193) adds plain TCP forwards, one per port, from the proxy to
the same port on this computer (`host.docker.internal`): a Confirm chat with a
local model reaches its `llama-server` that way and nothing else on the host.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import select
import socket
import socketserver
import sys
import threading

READY_LINE = "egress-proxy ready"
_MAX_HEADER = 8192
_IDLE_SECONDS = 600


def host_allowed(host: str, allow: tuple[str, ...]) -> bool:
    """True when `host` matches an exact entry or a `.suffix` entry of `allow`."""
    name = host.lower().rstrip(".")
    if not name:
        return False
    for entry in allow:
        entry = entry.lower().rstrip(".")
        if entry.startswith("."):
            if name.endswith(entry) and len(name) > len(entry):
                return True
        elif name == entry:
            return True
    return False


def _log(event: str, host: str, port: int, reason: str = "") -> None:
    print(json.dumps({"event": event, "host": host, "port": port, "reason": reason}), flush=True)


def _reply(sock: socket.socket, status: str) -> None:
    try:
        sock.sendall(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
    except OSError:  # silent: the client already left
        pass


def _pipe(a: socket.socket, b: socket.socket) -> None:
    sockets = [a, b]
    while True:
        ready, _, _ = select.select(sockets, [], [], _IDLE_SECONDS)
        if not ready:
            return
        for src in ready:
            dst = b if src is a else a
            try:
                data = src.recv(65536)
            except OSError:
                return
            if not data:
                return
            try:
                dst.sendall(data)
            except OSError:
                return


class _Handler(socketserver.BaseRequestHandler):
    server: _Server

    def handle(self) -> None:
        client: socket.socket = self.request
        client.settimeout(30)
        data = b""
        try:
            while b"\r\n\r\n" not in data:
                chunk = client.recv(4096)
                if not chunk:
                    return
                data += chunk
                if len(data) > _MAX_HEADER:
                    _reply(client, "431 Request Header Fields Too Large")
                    return
        except OSError:
            return
        head, _, rest = data.partition(b"\r\n\r\n")
        parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
        if len(parts) != 3 or parts[0].upper() != "CONNECT":
            _log("deny", "", 0, "only CONNECT tunnels are allowed")
            _reply(client, "405 Method Not Allowed")
            return
        host, _, port_text = parts[1].rpartition(":")
        host = host.strip("[]")
        try:
            port = int(port_text)
        except ValueError:
            _reply(client, "400 Bad Request")
            return
        if port not in self.server.ports or not host_allowed(host, self.server.allow):
            _log("deny", host, port, "not in the allowlist")
            _reply(client, "403 Forbidden")
            return
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            _log("deny", host, port, "name does not resolve")
            _reply(client, "502 Bad Gateway")
            return
        addresses = [info for info in infos if info[0] in (socket.AF_INET, socket.AF_INET6)]
        if not addresses:
            _reply(client, "502 Bad Gateway")
            return
        if not self.server.allow_private and any(
            not ipaddress.ip_address(info[4][0]).is_global for info in addresses
        ):
            _log("deny", host, port, "resolves to a non-public address")
            _reply(client, "403 Forbidden")
            return
        # Connect to the addresses that were just checked (never a fresh lookup), in order.
        upstream = None
        for family, _, _, _, sockaddr in addresses:
            candidate = socket.socket(family, socket.SOCK_STREAM)
            try:
                candidate.settimeout(15)
                candidate.connect(sockaddr)
                candidate.settimeout(None)
            except OSError:
                candidate.close()
                continue
            upstream = candidate
            break
        if upstream is None:
            _log("deny", host, port, "upstream unreachable")
            _reply(client, "502 Bad Gateway")
            return
        _log("allow", host, port)
        client.settimeout(None)
        try:
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
            _pipe(client, upstream)
        except OSError:  # silent: either side closed the tunnel
            pass
        finally:
            upstream.close()


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, allow: tuple[str, ...], ports: frozenset[int], allow_private: bool):
        self.allow = allow
        self.ports = ports
        self.allow_private = allow_private
        super().__init__(address, _Handler)


class _ForwardHandler(socketserver.BaseRequestHandler):
    server: _ForwardServer

    def handle(self) -> None:
        target = (self.server.target_host, self.server.target_port)
        try:
            upstream = socket.create_connection(target, timeout=15)
        except OSError:
            _log("deny", target[0], target[1], "local model unreachable")
            return
        upstream.settimeout(None)
        try:
            _pipe(self.request, upstream)
        except OSError:  # silent: either side closed the connection
            pass
        finally:
            upstream.close()


class _ForwardServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, target_host: str, target_port: int):
        self.target_host = target_host
        self.target_port = target_port
        super().__init__(address, _ForwardHandler)


def make_forward_server(bind: str, port: int, target_host: str, target_port: int | None = None) -> _ForwardServer:
    """A plain TCP forward from `bind:port` to `target_host:target_port` (same port by default)."""
    return _ForwardServer((bind, port), target_host, target_port or port)


def make_server(bind: str, port: int, allow: tuple[str, ...], *, ports: frozenset[int] = frozenset({443}),
                allow_private: bool = False) -> _Server:
    return _Server((bind, port), tuple(allow), ports, allow_private)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Allowlist CONNECT proxy (Baton HU-10)")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=3128)
    parser.add_argument("--allow", default="", help="comma-separated host names or .suffixes")
    parser.add_argument("--ports", default="443", help="comma-separated destination ports")
    parser.add_argument("--forward", default="", help="comma-separated ports forwarded to --forward-host")
    parser.add_argument("--forward-host", default="host.docker.internal")
    args = parser.parse_args(argv)
    allow = tuple(h.strip() for h in args.allow.split(",") if h.strip())
    ports = frozenset(int(p) for p in args.ports.split(",") if p.strip())
    forwards = sorted({int(p) for p in args.forward.split(",") if p.strip()})
    server = make_server(args.bind, args.port, allow, ports=ports)
    for fport in forwards:
        fwd = make_forward_server(args.bind, fport, args.forward_host)
        threading.Thread(target=fwd.serve_forever, daemon=True, name=f"forward-{fport}").start()
    print(READY_LINE, json.dumps({"allow": list(allow), "ports": sorted(ports), "forward": forwards}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
