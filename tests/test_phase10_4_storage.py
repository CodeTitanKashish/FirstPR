"""Tests for Phase 10.4 private object storage abstraction and Phase 10.3 /ready probe."""

from __future__ import annotations

import hashlib
import unittest

from fastapi.testclient import TestClient

from backend.main import app
from backend.storage_service import (
    MAX_OBJECT_SIZE_BYTES,
    InMemoryObjectStorage,
    ObjectAccessDeniedError,
    ObjectIntegrityError,
    ObjectNotFoundError,
    ObjectStorageError,
    build_user_object_key,
    validate_object_key_for_user,
)


class Phase103And104Tests(unittest.TestCase):
    def test_ready_endpoint_reports_database_connected(self) -> None:
        client = TestClient(app)
        res = client.get("/ready")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"status": "ready", "database": "connected"})

    def test_object_storage_ownership_integrity_and_bounds(self) -> None:
        store = InMemoryObjectStorage()
        key = build_user_object_key(1, "contributions", 42, "src/app.py")
        self.assertEqual(key, "users/1/contributions/42/src/app.py")

        # Cross-user access denied
        with self.assertRaises(ObjectAccessDeniedError):
            validate_object_key_for_user(key, user_id=2)
        self.assertEqual(validate_object_key_for_user(key, user_id=1), key)

        # Path traversal denied
        with self.assertRaises(ObjectAccessDeniedError):
            build_user_object_key(1, "contributions", 42, "../secret.py")

        data = b"def greet():\n    return 'hello'\n"
        digest = hashlib.sha256(data).hexdigest()

        # Put with wrong digest fails
        with self.assertRaises(ObjectIntegrityError):
            store.put(key, data, expected_sha256="0" * 64)

        # Put with matching digest succeeds
        meta = store.put(key, data, content_type="text/plain", expected_sha256=digest)
        self.assertEqual(meta.sha256, digest)
        self.assertTrue(store.exists(key))
        self.assertEqual(store.get(key, expected_sha256=digest), data)

        # Get with wrong digest fails
        with self.assertRaises(ObjectIntegrityError):
            store.get(key, expected_sha256="f" * 64)

        # Oversized object rejected
        with self.assertRaises(ObjectStorageError):
            store.put(key, b"x" * (MAX_OBJECT_SIZE_BYTES + 1))

        # Delete & missing object
        store.delete(key)
        self.assertFalse(store.exists(key))
        with self.assertRaises(ObjectNotFoundError):
            store.get(key)


if __name__ == "__main__":
    unittest.main()
