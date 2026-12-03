"""Transport for YooKassa's Streamable HTTP MCP endpoint."""

import http.client
import json
import urllib.error
import urllib.request

from .order_payment import PaymentSourceError

URL = "https://mcp.yookassa.ru/"
PROTOCOL = "2025-03-26"
MAX_REPLY = 256 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class YooKassaMcpRequest:
    """Use a fresh MCP session per request."""

    def __init__(self, token, *, opener=None):
        if not token or not token.isascii() or not token.isprintable() or any(
            char.isspace() for char in token
        ):
            raise ValueError("Invalid MCP token format")
        self._opener = opener or urllib.request.build_opener(_NoRedirect())
        self._token = token

    def __call__(self, method, params):
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        try:
            server = self._send(headers, "initialize", {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "bellezza-b2", "version": "1.0"},
            }, 1)
            version = server.get("protocolVersion")
            if version not in {PROTOCOL, "2025-06-18", "2025-11-25"}:
                raise PaymentSourceError()
            headers["MCP-Protocol-Version"] = version
            self._send(headers, "notifications/initialized", {})
            return self._send(headers, method, params, 2)
        except urllib.error.HTTPError as error:
            raise PaymentSourceError(f"ЮКасса MCP HTTP {error.code}") from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise TimeoutError() from None
            raise PaymentSourceError() from None
        except (http.client.HTTPException, ValueError, KeyError, TypeError):
            raise PaymentSourceError() from None

    def _send(self, headers, method, params, request_id=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        request = urllib.request.Request(URL, json.dumps(message).encode(), headers)
        with self._opener.open(request, timeout=10) as response:
            if method == "initialize":
                session = response.headers.get("Mcp-Session-Id")
                if session:
                    headers["Mcp-Session-Id"] = session
            if request_id is None:
                return None
            reply = _read_reply(response, request_id)
        if (
            not isinstance(reply, dict)
            or reply.get("id") != request_id
            or not isinstance(reply.get("result"), dict)
            or "error" in reply
        ):
            raise PaymentSourceError()
        return reply["result"]


class YooKassaPaymentRequest(YooKassaMcpRequest):
    """Read only one known payment for the operator reconciliation flow."""

    def __call__(self, method, params):
        if (
            method != "tools/call"
            or params.get("name") != "get_payment"
            or set(params) != {"name", "arguments"}
            or not isinstance(params["arguments"], dict)
            or set(params["arguments"]) != {"id"}
            or not isinstance(params["arguments"]["id"], str)
            or not params["arguments"]["id"]
        ):
            raise PaymentSourceError()
        return super().__call__(method, params)


def _read_reply(response, request_id):
    if response.headers.get_content_type() != "text/event-stream":
        payload = response.read(MAX_REPLY + 1)
        if len(payload) > MAX_REPLY:
            raise PaymentSourceError()
        return json.loads(payload)

    event = []
    remaining = MAX_REPLY
    while remaining > 0:
        raw = response.readline(remaining + 1)
        if not raw or len(raw) > remaining:
            break
        remaining -= len(raw)
        line = raw.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            event.append(line[5:].lstrip(b" "))
        elif not line and event:
            reply = json.loads(b"\n".join(event))
            if isinstance(reply, dict) and reply.get("id") == request_id:
                return reply
            event.clear()
    raise PaymentSourceError()
