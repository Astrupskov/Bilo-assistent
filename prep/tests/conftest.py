import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests must not use the network: any real connection attempt fails loudly."""
    def blocked(*args, **kwargs):
        raise RuntimeError("network access is disabled in tests; mock the HTTP layer")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
