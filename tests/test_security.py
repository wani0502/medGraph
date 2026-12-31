import sqlite3
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.agent import memory
from backend.agent import routes as agent_routes
from backend.agent.reports import MAX_REPORT_BYTES
from backend.auth import security


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_medgraph.db"
    monkeypatch.setenv("MEDGRAPH_DB_PATH", str(db_file))
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-at-least-32-characters-long")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setattr(main_module.neo4j_client, "verify_connection", lambda: False)
    monkeypatch.setattr(main_module.neo4j_client, "close", lambda: None)
    monkeypatch.setattr(
        agent_routes,
        "get_generator",
        lambda: SimpleNamespace(client=object()),
    )
    return db_file


def _register(client: TestClient, email: str, password: str = "StrongPass123!"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )


def test_unauthenticated_endpoints_return_401(env):
    with TestClient(main_module.app) as client:
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/agent/chats").status_code == 401
        assert client.post("/api/agent/chats", json={"title": "Test"}).status_code == 401
        assert client.get("/api/agent/chats/abc123").status_code == 401
        assert client.patch("/api/agent/chats/abc123", json={"title": "Nope"}).status_code == 401
        assert client.delete("/api/agent/chats/abc123").status_code == 401
        assert client.post("/api/agent/ask", json={"query": "diabetes drugs"}).status_code == 401
        assert client.post("/api/agent/stream", json={"query": "diabetes drugs"}).status_code == 401
        assert client.get("/api/agent/memory").status_code == 401
        assert client.post(
            "/api/agent/memory/facts",
            json={"category": "condition", "fact": "Type 2 diabetes"},
        ).status_code == 401
        assert client.delete("/api/agent/memory/facts/1").status_code == 401
        assert client.delete("/api/agent/reports/1").status_code == 401
        assert client.delete("/api/agent/messages").status_code == 401
        assert client.delete("/api/agent/memory").status_code == 401
        assert client.post("/api/agent/checkup").status_code == 401
        assert client.post("/api/agent/checkup/complete", json={}).status_code == 401
        assert client.post(
            "/api/agent/reports",
            files={"file": ("lab.txt", b"HbA1c 6.4%", "text/plain")},
        ).status_code == 401


def test_auth_lifecycle_and_token_validation(env):
    with TestClient(main_module.app) as client:
        reg = _register(client, "alice@example.com")
        assert reg.status_code == 201
        body = reg.json()
        assert body["email"] == "alice@example.com"
        assert "password_hash" not in body

        dup = _register(client, "alice@example.com")
        assert dup.status_code == 409

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["id"] == body["id"]

        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").status_code == 401

        bad_pw = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "wrong"},
        )
        missing_email = client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert bad_pw.status_code == 401
        assert missing_email.status_code == 401
        assert bad_pw.json()["detail"] == missing_email.json()["detail"]

        tampered = jwt.encode(
            {
                "sub": body["id"],
                "type": "access",
                "iat": int(time.time()),
                "exp": int(time.time()) + 3600,
            },
            "wrong-secret-key-that-does-not-match-env-32bytes",
            algorithm="HS256",
        )
        assert client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tampered}"},
        ).status_code == 401

        expired = jwt.encode(
            {
                "sub": body["id"],
                "type": "access",
                "iat": int(time.time()) - 7200,
                "exp": int(time.time()) - 3600,
            },
            "test-secret-key-at-least-32-characters-long",
            algorithm="HS256",
        )
        assert client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired}"},
        ).status_code == 401


def test_cross_user_isolation_and_session_id_spoofing(env):
    with TestClient(main_module.app) as client_a, TestClient(main_module.app) as client_b:
        user_a = _register(client_a, "usera@example.com").json()
        user_b = _register(client_b, "userb@example.com").json()
        assert user_a["id"] != user_b["id"]

        chat_a = client_a.post("/api/agent/chats", json={"title": "Alice private chat"}).json()
        fact_a = client_a.post(
            "/api/agent/memory/facts",
            json={"category": "medication", "fact": "Metformin 500mg daily"},
        ).json()["saved"][0]
        report_a = memory.save_health_report(
            user_a["id"],
            {
                "filename": "alice_lab.pdf",
                "mime_type": "application/pdf",
                "report_type": "lab_report",
                "report_date": "2026-12-01",
                "summary": "HbA1c 8.1% above target",
                "findings": [{"name": "HbA1c", "value": "8.1", "unit": "%", "status": "high"}],
                "medications": [{"name": "Metformin", "dose": "500mg"}],
                "abnormal_flags": ["Elevated HbA1c"],
                "urgent_signs": [],
                "questions_for_doctor": ["Should dosage be adjusted?"],
            },
        )
        memory.save_message(user_a["id"], "user", "Private symptom note", chat_id=chat_a["id"])

        assert client_b.get(f"/api/agent/chats/{chat_a['id']}").status_code == 404
        assert client_b.patch(
            f"/api/agent/chats/{chat_a['id']}",
            json={"title": "Hijacked"},
        ).status_code == 404
        assert client_b.delete(f"/api/agent/chats/{chat_a['id']}").status_code == 404
        assert client_b.delete(f"/api/agent/memory/facts/{fact_a['id']}").status_code == 404
        assert client_b.delete(f"/api/agent/reports/{report_a['id']}").status_code == 404

        assert client_b.post(
            "/api/agent/ask",
            json={"query": "Tell me about metformin", "chat_id": chat_a["id"], "session_id": user_a["id"]},
        ).status_code == 404
        assert client_b.post(
            "/api/agent/stream",
            json={"query": "Tell me about metformin", "chat_id": chat_a["id"], "session_id": user_a["id"]},
        ).status_code == 404

        spoof_chats = client_b.get(f"/api/agent/chats?session_id={user_a['id']}").json()["chats"]
        assert spoof_chats == []
        spoof_mem = client_b.get(f"/api/agent/memory?session_id={user_a['id']}&chat_id={chat_a['id']}").json()
        assert spoof_mem["facts"] == []
        assert spoof_mem["reports"] == []
        assert spoof_mem["messages"] == []

        client_b.post(
            "/api/agent/memory/facts",
            json={"session_id": user_a["id"], "category": "allergy", "fact": "Penicillin"},
        )
        client_b.delete(f"/api/agent/memory?session_id={user_a['id']}")

        alice_mem = client_a.get("/api/agent/memory").json()
        assert len(alice_mem["facts"]) == 1
        assert alice_mem["facts"][0]["fact"] == "Metformin 500mg daily"
        assert len(alice_mem["reports"]) == 1
        assert len(client_a.get("/api/agent/chats").json()["chats"]) == 1


def test_field_level_encryption_at_rest_and_legacy_plaintext(env):
    with TestClient(main_module.app) as client:
        user = _register(client, "crypto@example.com").json()
        uid = user["id"]
        chat = client.post("/api/agent/chats", json={"title": "Lab review"}).json()
        memory.save_profile_facts(uid, [{"category": "condition", "fact": "Type 2 Diabetes"}])
        memory.save_message(uid, "user", "My fasting glucose is 165", chat_id=chat["id"])
        memory.save_health_report(
            uid,
            {
                "filename": "panel.pdf",
                "mime_type": "application/pdf",
                "report_type": "lab_report",
                "report_date": "2026-12-10",
                "summary": "HbA1c 8.1% elevated",
                "findings": [{"name": "Glucose", "value": "165", "status": "high"}],
                "medications": [{"name": "Metformin 500mg"}],
                "abnormal_flags": ["High HbA1c"],
                "urgent_signs": [],
                "questions_for_doctor": ["Recheck in 3 months?"],
            },
        )
        memory.log_checkup(uid, "routine_review", "Discussed insulin sensitivity")

        conn = sqlite3.connect(str(env))
        fact_raw = conn.execute("SELECT fact FROM user_profile_facts").fetchone()[0]
        msg_raw = conn.execute("SELECT content FROM messages").fetchone()[0]
        rep_row = conn.execute(
            "SELECT summary, findings_json, medications_json, abnormal_flags_json FROM health_reports"
        ).fetchone()
        chk_raw = conn.execute("SELECT note FROM checkup_log").fetchone()[0]

        assert fact_raw.startswith("enc:v1:") and "Type 2 Diabetes" not in fact_raw
        assert msg_raw.startswith("enc:v1:") and "165" not in msg_raw
        assert rep_row[0].startswith("enc:v1:") and "HbA1c" not in rep_row[0]
        assert rep_row[1].startswith("enc:v1:") and "Glucose" not in rep_row[1]
        assert rep_row[2].startswith("enc:v1:") and "Metformin" not in rep_row[2]
        assert rep_row[3].startswith("enc:v1:") and "HbA1c" not in rep_row[3]
        assert chk_raw.startswith("enc:v1:") and "insulin" not in chk_raw

        conn.execute(
            """
            INSERT INTO user_profile_facts (session_id, category, fact, source, created_at, updated_at)
            VALUES (?, 'history', 'Legacy plaintext fact', 'chat', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """,
            (uid,),
        )
        conn.commit()
        conn.close()

        snap = memory.get_memory_snapshot(uid, chat_id=chat["id"])
        facts_text = {f["fact"] for f in snap["facts"]}
        assert "Type 2 Diabetes" in facts_text
        assert "Legacy plaintext fact" in facts_text
        assert snap["messages"][0]["content"] == "My fasting glucose is 165"
        assert snap["reports"][0]["summary"] == "HbA1c 8.1% elevated"
        assert snap["checkups"][0]["note"] == "Discussed insulin sensitivity"


def test_upload_magic_byte_and_size_validation(env):
    assert security.validate_upload_bytes("a.pdf", b"%PDF-1.7\nbody") == "application/pdf"
    assert security.validate_upload_bytes("a.png", b"\x89PNG\r\n\x1a\nxxxx") == "image/png"
    assert security.validate_upload_bytes("a.jpg", b"\xff\xd8\xff\xe0xxxx") == "image/jpeg"
    assert security.validate_upload_bytes("a.webp", b"RIFF\x00\x00\x00\x00WEBPdata") == "image/webp"
    assert security.validate_upload_bytes("a.csv", b"test,val\nHbA1c,7.2") == "text/csv"
    assert security.validate_upload_bytes("a.md", b"# Lab summary") == "text/markdown"
    assert security.validate_upload_bytes("a.txt", b"normal glucose") == "text/plain"

    with TestClient(main_module.app) as client:
        _register(client, "uploader@example.com")

        spoof_pdf = client.post(
            "/api/agent/reports",
            files={"file": ("evil.pdf", b"MZ\x90\x00fake-exe", "application/pdf")},
        )
        assert spoof_pdf.status_code == 400

        spoof_png = client.post(
            "/api/agent/reports",
            files={"file": ("fake.png", b"plain text not png", "image/png")},
        )
        assert spoof_png.status_code == 400

        bin_csv = client.post(
            "/api/agent/reports",
            files={"file": ("bad.csv", b"col\x00\x01\x02", "text/csv")},
        )
        assert bin_csv.status_code == 400

        bad_ext = client.post(
            "/api/agent/reports",
            files={"file": ("page.html", b"<script>alert(1)</script>", "text/html")},
        )
        assert bad_ext.status_code == 400

        too_big = client.post(
            "/api/agent/reports",
            files={"file": ("huge.txt", b"a" * (MAX_REPORT_BYTES + 1), "text/plain")},
        )
        assert too_big.status_code == 413