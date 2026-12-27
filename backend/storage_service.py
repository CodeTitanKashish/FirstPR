"""Private cloud object-storage abstraction (Cloudflare R2 / S3-compatible).

Provides strict user-scoped key validation, SHA-256 verification on both upload
and retrieval, size bounds, and zero browser-exposed credentials.
In tests/local dev, uses InMemoryObjectStorage (no persistent local user files).
"""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from threading import Lock
from typing import Any

from backend.config import (
    APP_ENV,
    R2_ACCESS_KEY_ID,
    R2_BUCKET,
    R2_ENDPOINT_URL,
    R2_REGION,
    R2_SECRET_ACCESS_KEY,
)

MAX_OBJECT_SIZE_BYTES = 100 * 1024  # Matches Phase 7 per-file limit (100 KB)
_KEY_PART_RE = re.compile(r"^[A-Za-z0-9._\-]+$")
_ALLOWED_CATEGORIES = frozenset({"suggestions", "contributions", "pull-requests", "snapshots"})


class ObjectStorageError(RuntimeError):
    """Base error for private object storage failures."""


class ObjectNotFoundError(ObjectStorageError):
    """Raised when a requested object key does not exist."""


class ObjectAccessDeniedError(ObjectStorageError):
    """Raised when a key fails user-ownership or path-safety validation."""


class ObjectIntegrityError(ObjectStorageError):
    """Raised when object content does not match expected SHA-256 digest."""


@dataclass(frozen=True)
class ObjectMetadata:
    key: str
    size_bytes: int
    sha256: str
    content_type: str


def build_user_object_key(user_id: int, category: str, scope_id: int | str, filename: str) -> str:
    """Build a strictly validated, user-scoped object key."""
    if int(user_id) < 1:
        raise ObjectAccessDeniedError("Invalid user identifier for object key.")
    if category not in _ALLOWED_CATEGORIES:
        raise ObjectAccessDeniedError(f"Unsupported object category '{category}'.")
    scope_str = str(scope_id).strip()
    if not scope_str or ".." in scope_str or not _KEY_PART_RE.match(scope_str):
        raise ObjectAccessDeniedError("Invalid object scope identifier.")
    clean_name = filename.strip().replace("\\", "/")
    parts = [p for p in clean_name.split("/") if p]
    if not parts or any(p in (".", "..") or not _KEY_PART_RE.match(p) for p in parts):
        raise ObjectAccessDeniedError("Invalid object filename.")
    return f"users/{int(user_id)}/{category}/{scope_str}/{'/'.join(parts)}"


def validate_object_key_for_user(key: str, user_id: int) -> str:
    """Ensure an object key is well-formed and belongs strictly to `user_id`."""
    if not isinstance(key, str) or not key or "\\" in key or "\x00" in key:
        raise ObjectAccessDeniedError("Invalid object key.")
    if key.startswith("/") or ".." in key.split("/"):
        raise ObjectAccessDeniedError("Unsafe object key.")
    expected_prefix = f"users/{int(user_id)}/"
    if not key.startswith(expected_prefix):
        raise ObjectAccessDeniedError("Object key does not belong to the authenticated user.")
    return key


class ObjectStorageBackend(ABC):
    """Abstract interface for private durable object storage."""

    @abstractmethod
    def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        expected_sha256: str | None = None,
    ) -> ObjectMetadata:
        """Store bytes under `key`, verifying size and optional expected SHA-256."""

    @abstractmethod
    def get(
        self,
        key: str,
        *,
        expected_sha256: str | None = None,
    ) -> bytes:
        """Retrieve bytes for `key`, verifying optional expected SHA-256."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if `key` exists."""

    @abstractmethod
    def metadata(self, key: str) -> ObjectMetadata:
        """Return stored metadata for `key`."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete `key` if present."""


class InMemoryObjectStorage(ObjectStorageBackend):
    """Thread-safe in-memory object store for isolated tests and local dev."""

    def __init__(self) -> None:
        self._objects: dict[str, tuple[bytes, ObjectMetadata]] = {}
        self._lock = Lock()

    def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        expected_sha256: str | None = None,
    ) -> ObjectMetadata:
        if len(data) > MAX_OBJECT_SIZE_BYTES:
            raise ObjectStorageError(
                f"Object exceeds maximum allowed size ({MAX_OBJECT_SIZE_BYTES} bytes)."
            )
        digest = hashlib.sha256(data).hexdigest()
        if expected_sha256 and digest != expected_sha256.strip().lower():
            raise ObjectIntegrityError("Uploaded object SHA-256 does not match expected digest.")
        meta = ObjectMetadata(
            key=key,
            size_bytes=len(data),
            sha256=digest,
            content_type=content_type,
        )
        with self._lock:
            self._objects[key] = (bytes(data), meta)
        return meta

    def get(self, key: str, *, expected_sha256: str | None = None) -> bytes:
        with self._lock:
            entry = self._objects.get(key)
        if entry is None:
            raise ObjectNotFoundError(f"Object '{key}' not found.")
        data, _ = entry
        if expected_sha256:
            actual = hashlib.sha256(data).hexdigest()
            if actual != expected_sha256.strip().lower():
                raise ObjectIntegrityError(f"Object '{key}' failed SHA-256 verification.")
        return bytes(data)

    def exists(self, key: str) -> bool:
        with self._lock:
            return key in self._objects

    def metadata(self, key: str) -> ObjectMetadata:
        with self._lock:
            entry = self._objects.get(key)
        if entry is None:
            raise ObjectNotFoundError(f"Object '{key}' not found.")
        return entry[1]

    def delete(self, key: str) -> None:
        with self._lock:
            self._objects.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._objects.clear()


class S3ObjectStorage(ObjectStorageBackend):
    """S3-compatible private bucket backend (Cloudflare R2 in production)."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        region_name: str = "auto",
        client: Any | None = None,
    ) -> None:
        if not bucket or not endpoint_url or not access_key_id or not secret_access_key:
            raise ObjectStorageError(
                "Cloudflare R2 bucket, endpoint URL, and credentials are required."
            )
        self._bucket = bucket
        if client is not None:
            self._client = client
        else:
            import boto3  # Imported lazily so dev/tests do not require boto3
            from botocore.config import Config

            self._client = boto3.client(
                "s3",
                endpoint_url=endpoint_url,
                aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
                region_name=region_name,
                config=Config(s3={"addressing_style": "path"}),
            )

    def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        expected_sha256: str | None = None,
    ) -> ObjectMetadata:
        if len(data) > MAX_OBJECT_SIZE_BYTES:
            raise ObjectStorageError(
                f"Object exceeds maximum allowed size ({MAX_OBJECT_SIZE_BYTES} bytes)."
            )
        digest = hashlib.sha256(data).hexdigest()
        if expected_sha256 and digest != expected_sha256.strip().lower():
            raise ObjectIntegrityError("Uploaded object SHA-256 does not match expected digest.")
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            Metadata={"sha256": digest},
        )
        return ObjectMetadata(
            key=key,
            size_bytes=len(data),
            sha256=digest,
            content_type=content_type,
        )

    def get(self, key: str, *, expected_sha256: str | None = None) -> bytes:
        resp = self._client.get_object(Bucket=self._bucket, Key=key)
        data = resp["Body"].read()
        if expected_sha256:
            actual = hashlib.sha256(data).hexdigest()
            if actual != expected_sha256.strip().lower():
                raise ObjectIntegrityError(f"Object '{key}' failed SHA-256 verification.")
        return data

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except Exception:
            return False

    def metadata(self, key: str) -> ObjectMetadata:
        resp = self._client.head_object(Bucket=self._bucket, Key=key)
        meta = resp.get("Metadata") or {}
        return ObjectMetadata(
            key=key,
            size_bytes=int(resp.get("ContentLength", 0)),
            sha256=str(meta.get("sha256", "")),
            content_type=str(resp.get("ContentType", "application/octet-stream")),
        )

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)


_default_storage: ObjectStorageBackend | None = None


def init_object_storage(
    *,
    app_env: str | None = None,
    backend: ObjectStorageBackend | None = None,
) -> ObjectStorageBackend:
    """Initialize and return the active object storage backend."""
    global _default_storage
    if backend is not None:
        _default_storage = backend
        return _default_storage

    env = (app_env if app_env is not None else APP_ENV).strip().lower()
    if env == "production":
        _default_storage = S3ObjectStorage(
            bucket=R2_BUCKET,
            endpoint_url=R2_ENDPOINT_URL,
            access_key_id=R2_ACCESS_KEY_ID,
            secret_access_key=R2_SECRET_ACCESS_KEY,
            region_name=R2_REGION,
        )
    else:
        _default_storage = InMemoryObjectStorage()
    return _default_storage


def reset_object_storage(backend: ObjectStorageBackend | None = None) -> ObjectStorageBackend:
    """Replace the active storage backend (used by isolated tests)."""
    global _default_storage
    _default_storage = backend if backend is not None else InMemoryObjectStorage()
    return _default_storage


def get_object_storage() -> ObjectStorageBackend:
    """Return the active private object storage backend."""
    global _default_storage
    if _default_storage is None:
        return init_object_storage()
    if APP_ENV == "production" and isinstance(_default_storage, InMemoryObjectStorage):
        raise ObjectStorageError(
            "InMemoryObjectStorage is prohibited in production. Configure Cloudflare R2."
        )
    return _default_storage
