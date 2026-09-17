"""Real PDF + ONNX + bundle + SDK + subprocess API, with a LOCAL fake LLM.

Set RUN_MODEL_TESTS=1 after preparing the pinned public model. No confidential
PDFs are used and no request is sent to an external LLM provider.
"""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


@unittest.skipUnless(os.environ.get("RUN_MODEL_TESTS") == "1", "prepare model and set RUN_MODEL_TESTS=1")
class ReviewIntegrationTests(unittest.TestCase):
    def test_complete_synthetic_review_and_cleanup(self):
        self.run_complete_synthetic_review(serverless=False)

    def test_complete_serverless_review_and_cleanup(self):
        self.run_complete_synthetic_review(serverless=True)

    def run_complete_synthetic_review(self, serverless):
        import fitz
        from fastapi.testclient import TestClient
        from app.config import get_settings
        from app.rag.embedding import MiniLMEncoder
        from app.rag.store import write_bundle
        from app.rag.ingest import ingest_all_documents

        received = []
        fail = [False]

        class LLMHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if fail[0]:
                    self.send_response(503)
                    self.end_headers()
                    return
                body = json.dumps({"choices": [{"message": {"role": "assistant", "content": json.dumps({
                    "overall_verdict": "Synthetic example requires checking the listed findings.",
                    "ready_for_legal": False,
                    "findings": [{"category": "Synthetic consistency", "severity": "warning", "message": "Synthetic review finding."}]
                })}, "finish_reason": "stop", "index": 0}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), LLMHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix="mom-integration-") as temporary:
                root = Path(temporary)
                bundle = root / ("mom-reviewer/reference.zip" if serverless else "reference.zip")
                model_dir = ROOT / "data/models/all-MiniLM-L6-v2"
                text = "Synthetic reference: the example team agreed to hold a fictional workshop."
                write_bundle(bundle, [{"text": text, "section_type": "meeting_result"}],
                             MiniLMEncoder(model_dir).encode([text]))
                with fitz.open() as doc:
                    page = doc.new_page()
                    page.insert_text((50, 50), "Example Workshop Meeting\nMINUTES OF MEETING\nRecorded by: Alex Example\nAbstract\nExample Organization\n1 January 2030\nexample@example.invalid\n1. Attendance List\n2. Meeting Location\nBuilding: Example Hall\nConference Room: Room Example\nConference Line: -\nWeb Address: -\n3. Meeting Countdown\nTuesday, 1 January 2030\nMeeting Schedule Start: 10:00\nMeeting Schedule End: 11:00\n4. Meeting Process\n5. Meeting Result\nThe example team agreed:\n1. Hold a fictional workshop.\n2. Prepare a sample agenda.\n3. Discuss the sample next time.", fontsize=10)
                    pdf = doc.tobytes()
                reference_pdf = root / "synthetic-reference.pdf"
                reference_pdf.write_bytes(pdf)
                preparation = ingest_all_documents(root, root / "prepared-reference.zip", model_dir)
                self.assertEqual(preparation["total_documents"], 1)
                self.assertGreater(preparation["total_chunks"], 0)
                reference_pdf.unlink()
                env = {"REFERENCE_BUNDLE_PATH": str(bundle), "REFERENCE_BUNDLE_URL": "",
                       "REFERENCE_BUNDLE_SHA256": "", "EMBEDDING_MODEL_DIR": str(model_dir),
                       "OPENAI_API_KEY": "synthetic-local-test-key",
                       "LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1", "LLM_MODEL": "synthetic-test",
                       "TEMP": temporary, "TMP": temporary, "MAX_UPLOAD_MB": "1",
                       "APP_ENV": "development", "MEMBER_PASSWORD": "synthetic-member-password",
                       "APP_RUNTIME": "vercel" if serverless else "local", "VERCEL": "0"}
                with patch.dict(os.environ, env), patch("tempfile.tempdir", temporary):
                    get_settings.cache_clear()
                    from app.main import create_app
                    with TestClient(create_app()) as client:
                        self.assertEqual(client.get("/ready").status_code, 200)
                        self.assertEqual(client.post("/review", files={"file": ("example.pdf", pdf, "application/pdf")}).status_code, 401)
                        self.assertEqual(client.post("/auth/login", json={"password": env["MEMBER_PASSWORD"]}).status_code, 200)
                        response = client.post("/review", files={"file": ("example.pdf", pdf, "application/pdf")})
                        self.assertEqual(response.status_code, 200, response.text)
                        data = response.json()
                        self.assertEqual(set(data), {"source_file", "rule_based_issues", "llm_findings", "llm_overall_verdict", "llm_ready_for_legal"})
                        self.assertEqual(data["source_file"], "example.pdf")
                        self.assertEqual(data["llm_findings"][0]["severity"], "warning")
                        self.assertTrue(data["rule_based_issues"])
                        prompt = json.dumps(received[0]["messages"])
                        self.assertNotIn(text, prompt)
                        self.assertIn("decisions are presented in a dedicated section", prompt)
                        self.assertNotIn(str(root), prompt)
                        self.assertEqual([m["role"] for m in received[0]["messages"]], ["system", "user"])
                        self.assertEqual(list(root.glob("*.pdf")), [])
                        fail[0] = True
                        self.assertEqual(client.post("/review", files={"file": ("example.pdf", pdf)}).status_code, 503)
                        self.assertEqual(list(root.glob("*.pdf")), [])
                        self.assertEqual(client.post("/review", files={"file": ("invalid.pdf", b"not a PDF")}).status_code, 400)
                        self.assertEqual(client.post("/review", files={"file": ("invalid.pdf", b"%PDF-1.4 corrupt")}).status_code, 400)
                        with fitz.open() as limited:
                            for _ in range(51):
                                limited.new_page()
                            oversized = limited.tobytes()
                        self.assertEqual(client.post("/review", files={"file": ("pages.pdf", oversized)}).status_code, 413)
                        with fitz.open(stream=pdf, filetype="pdf") as unlocked:
                            encrypted = unlocked.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="synthetic-owner", user_pw="synthetic-reader")
                        self.assertEqual(client.post("/review", files={"file": ("locked.pdf", encrypted)}).status_code, 400)
                        self.assertEqual(list(root.glob("*.pdf")), [])
                        self.assertEqual(client.get("/ready").status_code, 200)
                        self.assertEqual(client.post("/review", files={"file": ("large.pdf", b"x" * (1024 * 1024 + 1))}).status_code, 413)
                        self.assertEqual(list(root.glob("*.pdf")), [])
                        self.assertEqual(len(received), 2)
                get_settings.cache_clear()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
