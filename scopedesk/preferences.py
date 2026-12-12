"""Optional desktop integrations. No automatic downloads or account changes."""
import http.client
import re
import sys

from . import __version__
from .core import require


def updates():
    connection = http.client.HTTPSConnection("raw.githubusercontent.com", timeout=10)
    try:
        connection.request("GET", "/agraw22-sudo/ScopeDesk-framework/main/pyproject.toml")
        response = connection.getresponse()
        require(response.status == 200, "Could not check the published version")
        match = re.search(r'^version = "([0-9]+\.[0-9]+\.[0-9]+)"$', response.read(64000).decode(), re.M)
        require(match, "Unknown version format")
        latest = match[1]
        return {"installed": __version__, "main": latest,
                "update available": tuple(map(int,latest.split("."))) > tuple(map(int,__version__.split("."))),
                "instructions": "https://github.com/agraw22-sudo/ScopeDesk-framework#install-and-start"}
    finally:
        connection.close()


def windows_key(provider, value=None):
    require(provider in ("OpenAI", "OpenRouter", "Anthropic", "Gemini"), "Choose a cloud AI provider")
    if sys.platform != "win32" and value is None:
        return None
    require(sys.platform == "win32", "Use provider environment variables on this platform")
    try:
        from win32ctypes.pywin32 import win32cred as store, pywintypes
    except ImportError:
        require(value is None, "Install the full Windows extra first")
        return None
    target = "ScopeDesk/AI/" + provider
    try:
        if value is None:
            entry = store.CredRead(target, store.CRED_TYPE_GENERIC)
            return entry["CredentialBlob"].decode("utf-16-le") if entry else None
        require(value and value.isascii() and value.isprintable() and len(value) <= 1200, "Invalid key format")
        store.CredWrite(dict(Type=store.CRED_TYPE_GENERIC, TargetName=target, UserName="ScopeDesk",
                             CredentialBlob=value, Persist=store.CRED_PERSIST_LOCAL_MACHINE))
    except pywintypes.error as error:
        if value is None and error.winerror == 1168:
            return None
        raise ValueError("Windows Credential Manager unavailable") from None
