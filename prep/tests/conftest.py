import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests must not use the network: any real connection attempt fails loudly."""
    def blocked(*args, **kwargs):
        raise RuntimeError("network access is disabled in tests; mock the HTTP layer")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture(autouse=True)
def no_real_onedrive(monkeypatch):
    """`pack` copies to the real OneDrive folder by default: tests never see it, so nothing lands in the cloud."""
    for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(name, raising=False)
