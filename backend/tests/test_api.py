"""API contract, LLM failure modes, RBAC, PDF, RAG and health coverage."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app import config as config_module
from app import llm, seed

CIT30_REPORT = (
    "Project: CIT-30\n"
    "Technician Work Report\n"
    "Pada hari ini teknisi telah menyelesaikan instalasi access point di lokasi pelanggan. "
    "Konfigurasi VLAN masih dalam proses pengerjaan. "
    "Pengujian koneksi jaringan belum dilakukan karena akses ke switch utama belum diberikan "
    "oleh tim terkait. Dokumentasi pekerjaan juga belum dibuat."
)

EXPECTED_KEYS = {"project", "completed", "in_progress", "pending", "blockers"}


def gemini_envelope(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
    )


@pytest.fixture()
def live_mode(monkeypatch):
    monkeypatch.setattr(config_module.settings, "llm_mode", "live")
    monkeypatch.setattr(config_module.settings, "gemini_api_key", "AIzaTEST-KEY")


# --------------------------------------------------------------------- core contract


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["provider"] == "gemini"
    assert body["llm_mode"] in {"live", "mock"}
    assert body["reports_count"] >= 2


def test_cit30_benchmark_without_token(client):
    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == EXPECTED_KEYS, "response must expose exactly the five contract keys"
    assert body["project"] == "CIT-30"
    assert "Instalasi access point" in body["completed"]
    assert "Konfigurasi VLAN" in body["in_progress"]
    assert "Pengujian koneksi jaringan" in body["pending"]
    assert "Dokumentasi pekerjaan" in body["pending"]
    assert "Akses ke switch utama belum diberikan" in body["blockers"]
    assert all(isinstance(body[key], list) for key in EXPECTED_KEYS - {"project"})
    assert int(response.headers["X-Report-Id"]) > 0
    assert response.headers["X-LLM-Mode"] == "mock"
    assert response.headers["X-Session-Id"]


def test_project_is_null_when_not_mentioned(client):
    response = client.post(
        "/api/analyze", json={"report_text": "Instalasi kabel selesai. Dokumentasi belum dibuat."}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["project"] is None
    assert "project" in body


@pytest.mark.parametrize(
    "payload",
    [
        {"report_text": ""},
        {"report_text": "   "},
        {"report_text": 123},
        {"report_text": None},
        {},
        {"report_text": "x" * 25_001},
        {"report_text": ["not", "a", "string"]},
    ],
)
def test_invalid_payloads_return_400(client, payload):
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"
    assert response.json()["error"]


def test_malformed_body_returns_400(client):
    response = client.post(
        "/api/analyze", content="{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"


def test_body_that_is_not_an_object_returns_400(client):
    response = client.post("/api/analyze", json=["report_text"])
    assert response.status_code == 400


def test_invalid_bearer_token_is_treated_as_guest(client):
    response = client.post(
        "/api/analyze",
        json={"report_text": "Pengujian koneksi jaringan belum dilakukan."},
        headers={"Authorization": "Bearer definitely-not-a-jwt"},
    )
    assert response.status_code == 200
    assert response.json()["pending"]


def test_mock_splits_causal_sentence_into_pending_and_blockers(client):
    response = client.post(
        "/api/analyze",
        json={
            "report_text": (
                "Project: OPS-77. Pengujian koneksi jaringan belum dilakukan karena "
                "akses ke switch utama belum diberikan oleh tim terkait."
            )
        },
    )
    body = response.json()
    assert "Pengujian koneksi jaringan" in body["pending"]
    assert "Akses ke switch utama belum diberikan" in body["blockers"]


# --------------------------------------------------------------------- LLM failures


def test_live_mode_sanitizes_markdown_fenced_json(client, live_mode, monkeypatch):
    analysis = {
        "project": "CIT-30",
        "completed": ["Instalasi access point"],
        "in_progress": [],
        "pending": ["Pengujian koneksi"],
        "blockers": [],
    }
    payload = {
        "candidates": [
            {"content": {"parts": [{"text": "```json\n" + json.dumps(analysis) + "\n```"}]}}
        ]
    }
    monkeypatch.setattr(
        llm, "_post_generate", lambda url, body, timeout: httpx.Response(200, json=payload)
    )

    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})
    assert response.status_code == 200
    assert response.json()["project"] == "CIT-30"
    assert response.headers["X-LLM-Mode"] == "live"


def test_live_mode_unparseable_output_returns_502(client, live_mode, monkeypatch):
    payload = {"candidates": [{"content": {"parts": [{"text": "sorry, I cannot help"}]}}]}
    monkeypatch.setattr(
        llm, "_post_generate", lambda url, body, timeout: httpx.Response(200, json=payload)
    )

    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})
    assert response.status_code == 502
    assert response.json()["code"] == "LLM_INVALID_RESPONSE"


def test_live_mode_schema_violation_returns_502(client, live_mode, monkeypatch):
    envelope = gemini_envelope({"project": "CIT-30", "completed": "not-a-list"})
    monkeypatch.setattr(
        llm, "_post_generate", lambda url, body, timeout: envelope
    )

    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})
    assert response.status_code == 502


def test_live_mode_timeout_returns_503(client, live_mode, monkeypatch):
    def boom(url, body, timeout):
        raise httpx.ConnectTimeout("upstream timed out")

    monkeypatch.setattr(llm, "_post_generate", boom)

    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})
    assert response.status_code == 503
    assert response.json()["code"] == "LLM_UNAVAILABLE"


def test_live_mode_provider_outage_returns_503(client, live_mode, monkeypatch):
    monkeypatch.setattr(
        llm, "_post_generate", lambda url, body, timeout: httpx.Response(429, json={})
    )

    response = client.post("/api/analyze", json={"report_text": CIT30_REPORT})
    assert response.status_code == 503


def test_live_mode_falls_back_to_secondary_model(client, live_mode, monkeypatch):
    calls: list[str] = []
    analysis = {
        "project": None,
        "completed": [],
        "in_progress": [],
        "pending": ["Uji koneksi"],
        "blockers": [],
    }

    def fake(url, body, timeout):
        calls.append(url)
        # Both hosts reject the primary model, so the fallback model is required.
        if len(calls) <= 2:
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        return gemini_envelope(analysis)

    monkeypatch.setattr(llm, "_post_generate", fake)

    response = client.post("/api/analyze", json={"report_text": "Uji koneksi belum dilakukan."})
    assert response.status_code == 200
    assert len(calls) >= 3
    assert any(config_module.settings.fallback_model in url for url in calls)


# --------------------------------------------------------------------- auth & RBAC


def test_register_login_and_me(client):
    email = f"tech-{uuid.uuid4().hex[:8]}@example.com"
    register = client.post(
        "/api/auth/register",
        json={"name": "Field Tech", "email": email, "password": "secret123"},
    )
    assert register.status_code == 200
    assert register.json()["user"]["role"] == "technician"

    login = client.post(
        "/api/auth/login", json={"email": email, "password": "secret123"}
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    assert login.json()["token_type"] == "bearer"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == email


def test_login_with_wrong_password_returns_401(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@halcom.local", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "A", "email": "not-an-email", "password": "secret123"},
        {"name": "A", "email": "a@b.co", "password": "123"},
        {"name": "", "email": "a@b.co", "password": "secret123"},
    ],
)
def test_register_validation(client, payload):
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 400


def test_auth_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_admin_overview_rbac(client, admin_headers, technician_headers):
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/overview", headers=technician_headers).status_code == 403

    response = client.get("/api/admin/overview", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert {"total_reports", "completion_ratio", "blockers_by_project", "reports_by_user"} <= set(body)
    assert body["total_reports"] >= 2


def test_guest_sees_seed_reports_only(client):
    first = client.get("/api/reports", headers={"X-Session-Id": str(uuid.uuid4())}).json()
    second = client.get("/api/reports", headers={"X-Session-Id": str(uuid.uuid4())}).json()
    assert first["scope"] == "guest"
    assert all(report["is_seed"] for report in first["reports"])
    assert all(not report["can_delete"] for report in first["reports"])
    assert {r["id"] for r in first["reports"]} == {r["id"] for r in second["reports"]}


def test_guest_session_reports_are_isolated(client):
    session_a, session_b = str(uuid.uuid4()), str(uuid.uuid4())
    created = client.post(
        "/api/analyze",
        json={"report_text": "Project: ISO-11. Instalasi kabel selesai."},
        headers={"X-Session-Id": session_a},
    )
    assert created.status_code == 200
    report_id = int(created.headers["X-Report-Id"])

    own = client.get("/api/reports", headers={"X-Session-Id": session_a}).json()
    other = client.get("/api/reports", headers={"X-Session-Id": session_b}).json()
    assert report_id in {report["id"] for report in own["reports"]}
    assert report_id not in {report["id"] for report in other["reports"]}
    assert client.get(f"/api/reports/{report_id}", headers={"X-Session-Id": session_b}).status_code == 404


def test_delete_report_permissions(client, admin_headers, technician_headers):
    created = client.post(
        "/api/analyze",
        json={"report_text": "Project: DEL-01. Instalasi kabel selesai."},
        headers=technician_headers,
    )
    report_id = int(created.headers["X-Report-Id"])

    assert client.delete(f"/api/reports/{report_id}").status_code == 401

    seed_id = client.get("/api/reports", headers=technician_headers).json()["reports"]
    seed_report = next(report for report in seed_id if report["is_seed"])
    assert client.delete(
        f"/api/reports/{seed_report['id']}", headers=technician_headers
    ).status_code == 403

    other = client.post(
        "/api/analyze",
        json={"report_text": "Project: ADM-09. Pengujian belum dilakukan."},
        headers=admin_headers,
    )
    other_id = int(other.headers["X-Report-Id"])
    assert client.delete(
        f"/api/reports/{other_id}", headers=technician_headers
    ).status_code == 403

    assert client.delete(f"/api/reports/{report_id}", headers=technician_headers).status_code == 200
    assert client.delete(f"/api/reports/{other_id}", headers=admin_headers).status_code == 200


def test_report_detail_returns_source_text(client, admin_headers):
    listing = client.get("/api/reports", headers=admin_headers).json()["reports"]
    report_id = listing[0]["id"]
    detail = client.get(f"/api/reports/{report_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["report_text"]


# --------------------------------------------------------------------- PDF


def build_pdf(text: str) -> bytes:
    content = f"BT /F1 12 Tf 50 750 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(output)


def test_pdf_analysis_accepts_valid_file(client):
    pdf = build_pdf("Project: PDF-12. Instalasi kabel selesai. Dokumentasi belum dibuat.")
    response = client.post(
        "/api/analyze/pdf",
        files={"file": ("report.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == EXPECTED_KEYS
    assert body["project"] == "PDF-12"
    assert int(response.headers["X-Report-Id"]) > 0


def test_pdf_analysis_rejects_non_pdf(client):
    response = client.post(
        "/api/analyze/pdf",
        files={"file": ("report.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"


def test_pdf_analysis_rejects_fake_pdf_bytes(client):
    response = client.post(
        "/api/analyze/pdf",
        files={"file": ("report.pdf", b"not really a pdf", "application/pdf")},
    )
    assert response.status_code == 400


def test_pdf_analysis_rejects_empty_text_pdf(client):
    response = client.post(
        "/api/analyze/pdf",
        files={"file": ("blank.pdf", build_pdf(""), "application/pdf")},
    )
    assert response.status_code == 400


def test_extract_pdf_returns_preview_text(client):
    pdf = build_pdf("Project: EXT-55. Pengujian belum dilakukan.")
    response = client.post(
        "/api/extract-pdf", files={"file": ("preview.pdf", pdf, "application/pdf")}
    )
    assert response.status_code == 200
    assert "EXT-55" in response.json()["extracted_text"]


# --------------------------------------------------------------------- RAG


def test_rag_chat_is_grounded_and_cited(client):
    session = str(uuid.uuid4())
    response = client.post(
        "/api/rag/chat",
        json={"question": "What blockers exist on CIT-30?"},
        headers={"X-Session-Id": session},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["citations"], "RAG must cite retrieved reports"
    assert body["llm_mode"] in {"live", "mock"}
    assert "Akses ke switch utama belum diberikan" in body["answer"]
    assert "[Report #" in body["answer"]


def test_rag_rejects_empty_question(client):
    assert client.post("/api/rag/chat", json={"question": "   "}).status_code == 400
    assert client.post("/api/rag/chat", json={}).status_code == 400


def test_rag_history_persists_and_clears(client):
    session = str(uuid.uuid4())
    headers = {"X-Session-Id": session}

    client.post(
        "/api/rag/chat",
        json={"question": "List all pending tasks across reports"},
        headers=headers,
    )
    history = client.get("/api/rag/history", headers=headers).json()["messages"]
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[1]["role"] == "assistant"
    assert history[1]["citations"]

    cleared = client.delete("/api/rag/history", headers=headers)
    assert cleared.status_code == 200
    assert client.get("/api/rag/history", headers=headers).json()["messages"] == []


def test_rag_answers_when_nothing_matches(client):
    session = str(uuid.uuid4())
    response = client.post(
        "/api/rag/chat",
        json={"question": "How many satellites orbit Jupiter?"},
        headers={"X-Session-Id": session},
    )
    assert response.status_code == 200
    assert response.json()["citations"] == []


# --------------------------------------------------------------------- seed hygiene


def test_seed_is_idempotent(client):
    before = client.get("/api/health").json()["reports_count"]
    seed.seed_demo_data()
    after = client.get("/api/health").json()["reports_count"]
    assert before == after
