"""Capture TLS client certificates from Uvicorn connections for ASGI authorization."""

import hashlib
import threading

from uvicorn.protocols.http.h11_impl import H11Protocol


_CERTIFICATES = {}
_CERTIFICATES_LOCK = threading.RLock()


def _connection_key(client, server):
    if client is None or server is None:
        return None

    return tuple(client), tuple(server)


class TLSClientCertificateH11Protocol(H11Protocol):
    """Uvicorn HTTP/1.1 protocol that records verified TLS peer certificates."""

    def connection_made(self, transport):
        super().connection_made(transport)

        key = _connection_key(self.client, self.server)
        if key is None:
            return

        ssl_object = transport.get_extra_info("ssl_object")
        certificate_der = (
            ssl_object.getpeercert(binary_form=True)
            if ssl_object is not None
            else None
        )

        with _CERTIFICATES_LOCK:
            if certificate_der:
                _CERTIFICATES[key] = certificate_der
            else:
                _CERTIFICATES.pop(key, None)

    def connection_lost(self, exc):
        key = _connection_key(self.client, self.server)

        if key is not None:
            with _CERTIFICATES_LOCK:
                _CERTIFICATES.pop(key, None)

        super().connection_lost(exc)


class TLSClientCertificateMiddleware:
    """Expose the verified TLS peer certificate in ASGI request state."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        state = scope.setdefault("state", {})
        key = _connection_key(scope.get("client"), scope.get("server"))

        with _CERTIFICATES_LOCK:
            certificate_der = _CERTIFICATES.get(key) if key else None

        state["tls_client_certificate_der"] = certificate_der
        state["tls_client_certificate_sha256"] = (
            hashlib.sha256(certificate_der).hexdigest()
            if certificate_der
            else None
        )

        await self.app(scope, receive, send)
