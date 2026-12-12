"""An optional encrypted workspace. SQLite runs in memory under a single-writer lock."""
import os
from pathlib import Path
import sqlite3
import tempfile

MAGIC = b"SDV1"


class Vault(sqlite3.Connection):
    def __init__(self, directory, password, source=None):
        super().__init__(":memory:")
        self.path = Path(directory) / "scope.vault"
        self.lock = None
        try:
            self._open(password, source)
        except BaseException:
            self.close()
            raise

    def _open(self, password, source):
        try:
            from cryptography.exceptions import InvalidTag
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        except ImportError as exc:
            raise ValueError("Install ScopeDesk with the full extra to open vaults") from exc
        if not hasattr(self, "serialize"):
            raise ValueError("Encrypted workspaces require Python 3.11+ with SQLite serialization")
        self.lock = sqlite3.connect(str(self.path) + ".lock", timeout=0)
        self.lock.execute("BEGIN EXCLUSIVE")
        self.execute("PRAGMA temp_store=MEMORY")
        if source is None:
            data = self.path.read_bytes()
            if not data.startswith(MAGIC) or len(data) < 48:
                raise ValueError("Invalid vault file")
            self.header = data[:20]
        else:
            if self.path.exists() or (self.path.parent / "scope.sqlite3").exists():
                raise ValueError("Choose a new workspace folder")
            if len(password) < 12:
                raise ValueError("Use a passphrase of at least 12 characters")
            self.header = MAGIC + os.urandom(16)
        key = Scrypt(salt=self.header[4:], length=32, n=2**15, r=8, p=1).derive(password.encode())
        self.cipher = AESGCM(key)
        if source is None:
            try:
                self.restore(data)
            except InvalidTag as exc:
                raise ValueError("Incorrect passphrase or damaged vault") from exc
        else:
            source.backup(self)
            self.persist()

    def persist(self):
        nonce = os.urandom(12)
        encrypted = self.cipher.encrypt(nonce, self.serialize(), self.header)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".scope-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(self.header + nonce + encrypted)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)

    def restore(self, data):
        self.deserialize(self.cipher.decrypt(data[20:32], data[32:], self.header))
        self.execute("PRAGMA foreign_keys=ON")

    def __exit__(self, kind, value, trace):
        changed = self.in_transaction
        result = super().__exit__(kind, value, trace)
        if kind is None and changed:
            # SQLite serialization must happen after the in-memory commit.
            # The previous authenticated file is the recovery point until replace.
            try:
                self.persist()
            except BaseException:
                try:
                    self.restore(self.path.read_bytes())
                except BaseException:
                    self.close()
                    raise RuntimeError("Vault recovery failed. Reopen the last saved file.")
                raise
        return result

    def close(self):
        super().close()
        if self.lock is not None:
            self.lock.close()
