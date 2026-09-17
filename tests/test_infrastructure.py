"""Synthetic-only infrastructure checks; no real references or external calls."""
import hashlib
from contextlib import nullcontext
import asyncio
from concurrent.futures import Future
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx
import numpy as np
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.rag.bootstrap import ensure_reference_bundle
from app.rag.model_spec import DIMENSION
from app.rag.store import ReferenceStore, ReferenceUnavailable, write_bundle


class InfrastructureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mom-test-")
        self.root = Path(self.temp.name)
        self.bundle = self.root / "reference.zip"
        self.chunks = [{"text": "Synthetic agenda example", "section_type": "meeting_process"},
                       {"text": "Synthetic result example", "section_type": "meeting_result"}]
        self.vectors = np.zeros((2, DIMENSION), dtype=np.float32)
        self.vectors[1, 0] = 1

    def tearDown(self):
        get_settings.cache_clear()
        self.temp.cleanup()

    def test_bundle_roundtrip_squared_l2_filter_and_no_source_metadata(self):
        digest = write_bundle(self.bundle, self.chunks, self.vectors)
        self.assertEqual(digest, hashlib.sha256(self.bundle.read_bytes()).hexdigest())
        store = ReferenceStore.load(self.bundle)
        result = store.search(self.vectors[0], top_k=5)
        self.assertEqual([r["similarity_distance"] for r in result], [0.0, 1.0])
        self.assertEqual(result[0]["metadata"], {"section_type": "meeting_process"})
        self.assertEqual(len(store.search(self.vectors[0], section_type="meeting_result")), 1)
        self.assertEqual(store.search(self.vectors[0], section_type="nonexistent"), [])

    def test_reject_corruption_and_archive_paths(self):
        write_bundle(self.bundle, self.chunks, self.vectors)
        with zipfile.ZipFile(self.bundle) as z:
            files = {n: z.read(n) for n in z.namelist()}
        files["chunks.json"] = b'[]'
        for extras in [{}, {"../private.txt": b"synthetic"}]:
            with zipfile.ZipFile(self.bundle, "w") as z:
                for n, data in {**files, **extras}.items():
                    z.writestr(n, data)
            with self.assertRaises(ReferenceUnavailable):
                ReferenceStore.load(self.bundle)

    def test_bad_update_preserves_previous_bundle(self):
        digest = write_bundle(self.bundle, self.chunks, self.vectors)
        with self.assertRaises(ReferenceUnavailable):
            write_bundle(self.bundle, [], np.zeros((0, DIMENSION), dtype=np.float32))
        self.assertEqual(hashlib.sha256(self.bundle.read_bytes()).hexdigest(), digest)

    def test_failed_chroma_export_closes_copy_and_preserves_bundle(self):
        from scripts.run_ingest import export_chroma
        digest = write_bundle(self.bundle, self.chunks, self.vectors)
        source = self.root / "old-index"
        source.mkdir()
        (source / "chroma.sqlite3").write_bytes(b"synthetic-index-placeholder")
        closed = []
        client = SimpleNamespace(
            get_collection=lambda _: SimpleNamespace(configuration={"hnsw": {"space": "cosine"}}),
            _system=SimpleNamespace(stop=lambda: closed.append(True)))
        modules = {"chromadb": SimpleNamespace(PersistentClient=lambda *a, **kw: client),
                   "chromadb.config": SimpleNamespace(Settings=lambda **kw: None)}
        with patch.dict(sys.modules, modules):
            with self.assertRaises(ValueError):
                export_chroma(source, self.bundle)
        self.assertEqual(closed, [True])
        self.assertEqual(hashlib.sha256(self.bundle.read_bytes()).hexdigest(), digest)

    def test_nonfinite_and_wrong_model_rejected(self):
        vectors = self.vectors.copy()
        vectors[0, 0] = np.nan
        with self.assertRaises(ReferenceUnavailable):
            write_bundle(self.bundle, self.chunks, vectors)
        write_bundle(self.bundle, self.chunks, self.vectors)
        with zipfile.ZipFile(self.bundle) as z:
            files = {n: z.read(n) for n in z.namelist()}
        manifest = json.loads(files["manifest.json"])
        manifest["revision"] = "wrong-model"
        files["manifest.json"] = json.dumps(manifest).encode()
        with zipfile.ZipFile(self.bundle, "w") as z:
            for name, data in files.items():
                z.writestr(name, data)
        with self.assertRaises(ReferenceUnavailable):
            ReferenceStore.load(self.bundle)

    def settings(self, **kwargs):
        return Settings(reference_bundle=self.bundle, model_dir=self.root / "model", **kwargs)

    def test_private_download_checksum_and_no_credential_redirect(self):
        body = b"synthetic download bytes"
        digest = hashlib.sha256(body).hexdigest()
        config = self.settings(reference_url="https://api.github.com/repos/example/private/contents/reference.zip?ref=example",
                               reference_token="synthetic-test-token", reference_sha256=digest)
        response = httpx.Response(200, content=body, request=httpx.Request("GET", config.reference_url))
        with patch("app.rag.bootstrap.httpx.stream", return_value=nullcontext(response)) as stream:
            self.assertTrue(ensure_reference_bundle(config))
            self.assertFalse(stream.call_args.kwargs["follow_redirects"])
        self.assertEqual(self.bundle.read_bytes(), body)
        with patch("app.rag.bootstrap.httpx.stream") as stream:
            self.assertTrue(ensure_reference_bundle(config))
            stream.assert_not_called()

    def test_private_download_failure_does_not_replace_existing(self):
        self.bundle.write_bytes(b"old synthetic bundle")
        config = self.settings(reference_url="https://api.github.com/repos/example/private/contents/reference.zip",
                               reference_token="synthetic-token", reference_sha256="0" * 64)
        response = httpx.Response(200, content=b"wrong", request=httpx.Request("GET", config.reference_url))
        with patch("app.rag.bootstrap.httpx.stream", return_value=nullcontext(response)):
            with self.assertRaisesRegex(RuntimeError, "Private reference download failed"):
                ensure_reference_bundle(config)
        self.assertEqual(self.bundle.read_bytes(), b"old synthetic bundle")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_download_rejects_untrusted_host_before_sending_token(self):
        config = self.settings(reference_url="https://untrusted.invalid/reference.zip",
                               reference_token="synthetic-token", reference_sha256="0" * 64)
        with patch("app.rag.bootstrap.httpx.stream") as stream:
            with self.assertRaises(RuntimeError):
                ensure_reference_bundle(config)
            stream.assert_not_called()

    def test_missing_resources_keep_health_but_disable_review(self):
        from app.main import create_app
        config = self.settings(member_password="synthetic-member-password")
        with TestClient(create_app(config)) as client:
                self.assertEqual(client.get("/").status_code, 200)
                self.assertEqual(client.get("/health").status_code, 200)
                self.assertEqual(client.get("/ready").status_code, 503)
                self.assertEqual(client.post("/auth/login", json={"password": config.member_password}).status_code, 200)
                self.assertEqual(client.post("/review", files={"file": ("example.pdf", b"%PDF", "application/pdf")}).status_code, 503)
                for url in ["/data/reference/reference.zip", "/data/chroma_db/chroma.sqlite3", "/.env", "/backend/app/config.py"]:
                    self.assertEqual(client.get(url).status_code, 404)


class ReviewLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_keeps_file_and_slot_until_worker_finishes(self):
        from fastapi import UploadFile
        from app.routers.review import review_mom_document

        class DeferredExecutor:
            def __init__(self):
                self.future = Future()
                self.path = None

            def submit(self, fn, path):
                self.path = Path(path)
                return self.future

        executor = DeferredExecutor()
        slot = asyncio.Lock()
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            review_ready=True, executor=executor, review_slot=slot,
            settings=Settings(reference_bundle=ROOT, model_dir=ROOT))))
        from starlette.datastructures import Headers
        upload = UploadFile(file=io.BytesIO(b"%PDF-1.4 synthetic"), filename="example.pdf", headers=Headers({"content-type": "application/pdf"}))
        with tempfile.TemporaryDirectory(prefix="mom-cancel-") as temporary:
            with patch("tempfile.tempdir", temporary):
                task = asyncio.create_task(review_mom_document(request, upload))
                for _ in range(100):
                    if executor.path is not None:
                        break
                    await asyncio.sleep(0.01)
                self.assertIsNotNone(executor.path)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertTrue(executor.path.exists())
                self.assertTrue(slot.locked())
                self.assertTrue(upload.file.closed)
                executor.future.set_result(None)
                for _ in range(100):
                    if not slot.locked():
                        break
                    await asyncio.sleep(0.01)
                self.assertFalse(slot.locked())
                self.assertFalse(executor.path.exists())

    async def test_busy_review_does_not_queue_another_worker_job(self):
        from fastapi import UploadFile, HTTPException
        from app.routers.review import review_mom_document
        slot = asyncio.Lock()
        await slot.acquire()
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            review_ready=True, review_slot=slot)))
        from starlette.datastructures import Headers
        upload = UploadFile(file=io.BytesIO(b"%PDF-1.4 synthetic"), filename="example.pdf", headers=Headers({"content-type": "application/pdf"}))
        with self.assertRaises(HTTPException) as error:
            await review_mom_document(request, upload)
        self.assertEqual(error.exception.status_code, 503)
        self.assertTrue(upload.file.closed)


if __name__ == "__main__":
    unittest.main()
