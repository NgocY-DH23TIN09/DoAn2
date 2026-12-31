from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from bson import ObjectId
from docx import Document
from fastapi.testclient import TestClient
from requests import Timeout

from backend.database import (
    approvals_collection,
    audit_logs_collection,
    auth_sessions_collection,
    documents_collection,
    oauth_login_states,
    password_reset_tokens_collection,
    schedules_collection,
    settings_collection,
    tasks_collection,
    users_collection,
)
from backend.routers import assistant, meetings, oauth
from backend.security import create_access_token
from main import app


@pytest.fixture
def client():
    with TestClient(app) as http:
        yield http


def account(role, **fields):
    suffix = uuid4().hex
    user = {"username": suffix, "full_name": role, "role": role, "email": f"{suffix}@example.com", **fields}
    user["_id"] = users_collection.insert_one(user).inserted_id
    return user, authorization(user)


def authorization(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(user['_id']), 'role': user['role']})}"}


def test_module_permissions_and_role_ceiling(client):
    _, manager = account("manager")
    _, employee = account("employee")
    admin = authorization(users_collection.find_one({"username": "admin"}))
    payload = {"full_name": "Test member", "email": f"{uuid4().hex}@example.com", "role": "admin"}
    assert client.post("/api/v1/employees/", headers=manager, json=payload).status_code == 403
    assert client.post("/api/v1/employees/", headers=manager, json={**payload, "role": "employee"}).status_code == 200
    assert client.get("/api/v1/employees/", headers=employee).status_code == 403
    assert client.get("/api/v1/reports/overview", headers=employee).status_code == 403
    assert client.get("/api/v1/reports/overview", headers=manager).status_code == 200
    try:
        settings_collection.update_one(
            {"_id": "global_config"},
            {"$set": {"permissions": {"manager": ["documents", "comms"], "employee": ["comms"]}}},
            upsert=True,
        )
        current_permissions = client.get("/api/v1/settings/", headers=admin).json()["permissions"]
        assert "comms" not in current_permissions["manager"]
        assert "comms" not in current_permissions["employee"]
        response = client.put("/api/v1/settings/", headers=admin, json={"permissions": {"manager": ["documents"]}})
        assert response.is_success
        assert client.get("/api/v1/reports/overview", headers=manager).status_code == 403
        assert client.get("/api/v1/employees/", headers=manager).status_code == 403
        assert client.get("/api/auth/me", headers=manager).json()["permissions"] == ["documents"]
        response = client.put("/api/v1/settings/", headers=admin, json={"ai_auto_summarize": False})
        assert response.is_success
        assert client.get("/api/v1/settings/", headers=admin).json()["permissions"]["manager"] == ["documents"]
        assert client.put("/api/v1/settings/", headers=admin, json={"require_two_step_approval": True}).is_success
        doc = client.post("/api/documents/", headers=admin, data={
            "title": "Tài liệu không tự tóm tắt", "doc_number": uuid4().hex,
            "content": "Nội dung này đủ dài để có thể được tự động tóm tắt.",
        })
        assert doc.is_success and doc.json()["ai_summary"] is None
    finally:
        settings_collection.delete_one({"_id": "global_config"})


def test_employee_legacy_override_gets_default_approval_actions(client):
    user, headers = account("employee", permissions={
        "documents": ["view"],
        "tasks": ["view", "edit"],
    })
    profile = client.get("/api/auth/me", headers=headers)
    assert profile.is_success
    assert "approvals" in profile.json()["permissions"]
    assert profile.json()["permission_actions"]["approvals"] == ["view", "add", "edit"]

    users_collection.update_one(
        {"_id": user["_id"]},
        {"$set": {"permissions": {
            "documents": ["view"],
            "tasks": ["view", "edit"],
            "approvals": [],
        }}},
    )
    revoked = client.get("/api/auth/me", headers=headers)
    assert revoked.is_success
    assert "approvals" not in revoked.json()["permissions"]
    assert revoked.json()["permission_actions"].get("approvals", []) == []


def test_approval_process_question_requires_exact_phrases():
    terms = {"quy", "trinh", "ky", "phe", "duyet"}
    wrong = {
        "_id": ObjectId(),
        "title": "XAY DUNG GIAO DIEN",
        "content": "Trình bày kỹ thuật duyệt giao diện và xây dựng hệ thống.",
    }
    assert assistant._relevant_source(
        wrong,
        terms,
        False,
        approval_process_question=True,
    ) is None

    correct = {
        "_id": ObjectId(),
        "title": "Quy trình trình ký và phê duyệt",
        "content": "Quy trình trình ký và phê duyệt gồm tạo phiếu, chọn người duyệt, ký cấp một và ký cấp hai.",
    }
    source = assistant._relevant_source(
        correct,
        terms,
        False,
        approval_process_question=True,
    )
    assert source is not None
    assert source[1]["title"] == correct["title"]


def test_approval_process_question_finds_old_targeted_source(client, monkeypatch):
    monkeypatch.setattr(assistant, "SEARCH_DOCUMENT_LIMIT", 1)
    _, headers = account("manager")
    old_id = ObjectId()
    old = {
        "_id": old_id,
        "doc_number": "OLD-APPROVAL-PROCESS",
        "title": "Quy trình trình ký và phê duyệt - hồ sơ cũ",
        "content": "Quy trình trình ký và phê duyệt gồm tạo phiếu, chọn người duyệt và ký từng cấp.",
        "created_at": datetime.now(timezone.utc) - timedelta(days=30),
    }
    documents_collection.insert_one(old)
    for index in range(2):
        documents_collection.insert_one({
            "title": f"Tài liệu mới {index}",
            "doc_number": f"NEW-{index}",
            "content": "Nội dung thiết kế giao diện và xây dựng hệ thống.",
            "created_at": datetime.now(timezone.utc) - timedelta(days=index),
        })

    result = client.post(
        "/api/v1/assistant/ask",
        headers=headers,
        json={"question": "Quy trình trình ký và phê duyệt hiện tại như thế nào?"},
    )
    assert result.is_success
    assert result.json()["sources"][0]["document_id"] == str(old_id)


def test_manager_and_admin_can_edit_delete_all_accounts(client):
    _, manager = account("manager")
    employee, _ = account("employee")
    _, admin = account("admin")
    _, other_manager = account("manager")
    _, admin_headers = account("admin")
    second_employee, _ = account("employee")

    response = client.patch(
        f"/api/v1/employees/{employee['_id']}",
        headers=manager,
        json={"full_name": "Nhân viên đã sửa"},
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Nhân viên đã sửa"
    assert client.patch(
        f"/api/v1/employees/{admin['_id']}",
        headers=manager,
        json={"full_name": "Admin đã sửa", "role": "manager"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/employees/{other_manager['_id']}",
        headers=manager,
        json={"full_name": "Quản lý khác đã sửa"},
    ).status_code == 200
    assert client.delete(
        f"/api/v1/employees/{employee['_id']}",
        headers=manager,
    ).status_code == 200
    assert client.delete(
        f"/api/v1/employees/{admin['_id']}",
        headers=manager,
    ).status_code == 200
    assert client.delete(
        f"/api/v1/employees/{other_manager['_id']}",
        headers=manager,
    ).status_code == 200
    assert client.patch(
        f"/api/v1/employees/{second_employee['_id']}",
        headers=admin_headers,
        json={"full_name": "Admin đã sửa nhân viên"},
    ).status_code == 200
    assert client.delete(
        f"/api/v1/employees/{second_employee['_id']}",
        headers=admin_headers,
    ).status_code == 200


def test_manager_can_edit_delete_other_users_schedule(client):
    _, employee_headers = account("employee")
    _, manager = account("manager")
    create = client.post(
        "/api/v1/schedules/",
        headers=employee_headers,
        json={
            "title": "Lịch cá nhân",
            "start_time": "2026-12-30T10:00:00+07:00",
            "end_time": "2026-12-30T11:00:00+07:00",
            "scope": "personal",
        },
    )
    assert create.status_code == 200
    schedule_id = create.json()["id"]
    assert client.patch(
        f"/api/v1/schedules/{schedule_id}",
        headers=manager,
        json={"title": "Quản lý đã sửa"},
    ).status_code == 200
    assert client.delete(
        f"/api/v1/schedules/{schedule_id}",
        headers=manager,
    ).status_code == 200

    admin_create = client.post(
        "/api/v1/schedules/",
        headers=employee_headers,
        json={
            "title": "Lịch cho Admin sửa",
            "start_time": "2026-12-30T12:00:00+07:00",
            "end_time": "2026-12-30T13:00:00+07:00",
            "scope": "personal",
        },
    )
    assert admin_create.status_code == 200
    admin_schedule_id = admin_create.json()["id"]
    _, admin_headers = account("admin")
    assert client.patch(
        f"/api/v1/schedules/{admin_schedule_id}",
        headers=admin_headers,
        json={"title": "Admin đã sửa"},
    ).status_code == 200
    assert client.delete(
        f"/api/v1/schedules/{admin_schedule_id}",
        headers=admin_headers,
    ).status_code == 200


def test_reports_group_blank_departments_as_unassigned(client):
    user, headers = account("manager", department="  ")
    try:
        response = client.get("/api/v1/reports/overview", headers=headers)
        assert response.status_code == 200
        departments = response.json()["employees_by_department"]
        counts = {item["department"]: item["count"] for item in departments}
        assert "" not in counts
        assert counts["Chưa phân phòng"] >= 1
    finally:
        users_collection.delete_one({"_id": user["_id"]})


def test_reports_include_rejected_documents_in_status_breakdown(client):
    user, headers = account("manager")
    statuses = ("pending", "approved", "rejected")
    document_ids = []
    try:
        before = client.get("/api/v1/reports/overview", headers=headers)
        assert before.status_code == 200
        before_kpis = before.json()["kpis"]
        document_ids = [
            documents_collection.insert_one({
                "status": status,
                "creator_id": str(user["_id"]),
                "doc_number": uuid4().hex,
            }).inserted_id
            for status in statuses
        ]

        after = client.get("/api/v1/reports/overview", headers=headers)

        assert after.status_code == 200
        after_kpis = after.json()["kpis"]
        assert after_kpis["total_documents"] == before_kpis["total_documents"] + len(statuses)
        assert after_kpis["pending_documents"] == before_kpis["pending_documents"] + 1
        assert after_kpis["approved_documents"] == before_kpis["approved_documents"] + 1
        assert after_kpis["rejected_documents"] == before_kpis["rejected_documents"] + 1
    finally:
        if document_ids:
            documents_collection.delete_many({"_id": {"$in": document_ids}})
        users_collection.delete_one({"_id": user["_id"]})


def test_blocked_token_is_denied_by_shared_dependency(client):
    user, headers = account("employee")
    assert client.get("/api/auth/me", headers=headers).is_success
    users_collection.update_one({"_id": user["_id"]}, {"$set": {"is_active": False}})
    for path in ("/api/auth/me", "/api/tasks/", "/api/v1/documents", "/api/v1/schedules/"):
        assert client.get(path, headers=headers).status_code == 403


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_oauth_binds_pkce_to_browser_and_denies_locked_accounts(client, provider, monkeypatch):
    monkeypatch.setenv(f"{provider.upper()}_CLIENT_ID", "test-id")
    monkeypatch.setenv(f"{provider.upper()}_CLIENT_SECRET", "test-secret")
    user, _ = account("employee", oauth_provider=provider, oauth_subject=uuid4().hex, is_active=False)
    starts_at = f"/api/auth/{provider}/login"
    callback = f"/api/auth/{provider}/callback"
    redirect = client.get(starts_at, follow_redirects=False)
    params = parse_qs(urlsplit(redirect.headers["Location"]).query)
    state = params["state"][0]
    assert params["code_challenge_method"] == ["S256"]
    calls = []

    def exchange(url, *, data, **kwargs):
        assert data["code_verifier"]
        import base64
        from hashlib import sha256
        assert params["code_challenge"] == [base64.urlsafe_b64encode(sha256(data["code_verifier"].encode()).digest()).decode().rstrip("=")]
        calls.append(url)
        return SimpleNamespace(status_code=200, json=lambda: {"access_token": "provider-token"})

    profile = {"email": user["email"], "email_verified": True, "sub": user["oauth_subject"], "id": user["oauth_subject"], "mail": user["email"]}
    monkeypatch.setattr(oauth.requests, "post", exchange)
    monkeypatch.setattr(oauth.requests, "get", lambda *args, **kwargs: SimpleNamespace(status_code=200, json=lambda: profile))
    query = {"state": state, "code": "provider-code"}
    with TestClient(app) as different_browser:
        assert different_browser.get(callback, params=query).status_code == 400
    assert calls == []
    denied = client.get(callback, params=query)
    assert denied.status_code == 403 and "localStorage" not in denied.text
    assert client.get(callback, params=query).status_code == 400
    assert len(calls) == 1

    users_collection.update_one({"_id": user["_id"]}, {"$set": {"is_active": True}})
    redirect = client.get(starts_at, follow_redirects=False)
    params = parse_qs(urlsplit(redirect.headers["Location"]).query)
    assert client.get(callback, params={"state": params["state"][0], "code": "provider-code"}).status_code == 200


def test_oauth_expiry_and_network_errors(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")

    def start_flow():
        redirect = client.get("/api/auth/google/login", follow_redirects=False)
        return parse_qs(urlsplit(redirect.headers["Location"]).query)["state"][0]

    stale_state = start_flow()
    oauth_login_states.update_one({"_id": oauth._digest(stale_state)}, {
        "$set": {"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)}
    })
    assert client.get("/api/auth/google/callback", params={"state": stale_state, "code": "expired"}).status_code == 400

    def timeout(*args, **kwargs):
        raise Timeout()

    monkeypatch.setattr(oauth.requests, "post", timeout)
    bad = client.get("/api/auth/google/callback", params={"state": start_flow(), "code": "provider-code"})
    assert bad.status_code == 503 and "Không kết nối được" in bad.text
    assert "&lt;" in oauth._oauth_error_page("ký tự < trong văn bản").body.decode()


def test_approval_concurrency_and_unique_codes(client):
    user, headers = account("employee")
    payload = {"title": "Phiếu kiểm thử", "content": "Xác nhận quy trình.", "approver_id": str(user["_id"])}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: client.post("/api/v1/approvals/", headers=headers, json=payload), range(8)))
        assert all(response.is_success for response in results)
        codes = {item.json()["code"] for item in results}
        assert len(codes) == 8
        item_id = results[0].json()["id"]

        def decide(action):
            return client.post(f"/api/v1/approvals/{item_id}/decide", headers=headers, json={"action": action})

        decisions = list(pool.map(decide, ("approved", "rejected")))
    assert sorted(response.status_code for response in decisions) == [200, 409]
    stored = approvals_collection.find_one({"_id": ObjectId(item_id)})
    assert len(stored["history"]) == 2
    assert stored["status"] == next(response.json()["status"] for response in decisions if response.is_success)


def test_bound_proposal_schedule_and_input_validation(client):
    admin = authorization(users_collection.find_one({"username": "admin"}))
    endpoint = "/api/v1/schedules/"
    starts = {"title": "Lịch kiểm thử", "start_time": "2026-11-30T09:00", "end_time": "2026-11-30T10:00:00+07:00"}
    created = client.post(endpoint, headers=admin, json=starts)
    assert created.is_success
    event = created.json()
    assert event["start_time"] == "2026-11-30T02:00:00+00:00"
    assert event in client.get(endpoint, headers=admin).json()
    assert client.post(endpoint, headers=admin, json={**starts, "end_time": "2026-11-30T02:00:00Z"}).status_code == 422
    assert client.post(endpoint, headers=admin, json={**starts, "title": "   "}).status_code == 422
    assert client.get("/api/v1/comms/chat/general", headers=admin).status_code == 404

    payload = {"title": "Tên văn bản", "doc_number": uuid4().hex, "doc_type": "internal"}
    for key in payload:
        assert client.post("/api/documents/", headers=admin, data={**payload, key: "   "}).status_code == 422
    document = client.post("/api/documents/", headers=admin, data=payload).json()
    proposal = {"approved_title": "Tên duyệt", "category": "Nội bộ"}
    url = f"/api/v1/assistant/proposals/{document['id']}/approve"
    assert client.post(url, headers=admin, json={**proposal, "document_id": str(ObjectId())}).status_code == 409
    assert client.post(url, headers=admin, json={**proposal, "document_id": document["id"]}).status_code == 200
    assert client.post(url, headers=admin, json={**proposal, "document_id": document["id"]}).status_code == 409


def test_question_retrieves_signature_late_in_document_and_reports_scope(client, monkeypatch):
    monkeypatch.setattr(assistant, "SEARCH_DOCUMENT_LIMIT", 1)
    _, headers = account("manager")

    def create_document(text):
        return client.post("/api/documents/", headers=headers, data={
            "title": "Biên bản kiểm thử", "doc_number": uuid4().hex, "content": text,
        }).json()["id"]

    older = create_document("Người ký: Nguyễn Văn A")
    latest = create_document("Nội dung đầu văn bản. " * 90 + "\nNgười ký: Trần Văn B")
    result = client.post("/api/v1/assistant/ask", headers=headers, json={"question": "Ai ký?"}).json()
    assert result["sources"][0]["document_id"] == latest
    assert "Trần Văn B" in result["sources"][0]["snippet"]
    assert result["search_scope"]["limit_reached"] and result["scope_warning"]
    selected = client.post("/api/v1/assistant/ask", headers=headers, json={"question": "ai ky", "document_ids": [older]}).json()
    assert "Nguyễn Văn A" in selected["sources"][0]["snippet"] and selected["scope_warning"] is None


def test_wiki_search_uses_summary_when_content_is_missing_and_filters_weak_matches(client):
    _, headers = account("manager")
    now = datetime.now(timezone.utc)
    unrelated_id = ObjectId()
    relevant_id = ObjectId()
    documents_collection.insert_many([
        {
            "_id": unrelated_id,
            "title": "Tài liệu sinh viên",
            "doc_number": uuid4().hex,
            "doc_type": "internal",
            "content": "Sinh viên tham gia kỳ thi học kỳ.",
            "status": "approved",
            "creator_id": "test",
            "created_at": now,
        },
        {
            "_id": relevant_id,
            "title": "Kế hoạch đối thoại",
            "doc_number": uuid4().hex,
            "doc_type": "internal",
            "content": None,
            "ai_summary": "Kế hoạch đối thoại với sinh viên về nội dung đào tạo.",
            "status": "approved",
            "creator_id": "test",
            "created_at": now,
        },
    ])

    response = client.post(
        "/api/v1/assistant/ask",
        headers=headers,
        json={"question": "Kế hoạch đối thoại sinh viên"},
    )

    assert response.status_code == 200
    result = response.json()
    assert [source["document_id"] for source in result["sources"]] == [str(relevant_id)]
    assert result["sources"][0]["snippet"] == "Kế hoạch đối thoại với sinh viên về nội dung đào tạo."


def test_meeting_link_lookup_failure_preserves_event_and_word_export(client, monkeypatch):
    _, headers = account("employee")
    inserted = {"id": "calendar-id", "htmlLink": "https://calendar.google.com/calendar/event?eid=test"}
    create = SimpleNamespace(execute=lambda: inserted)

    def fail_lookup(**kwargs):
        raise Timeout()

    events = SimpleNamespace(insert=lambda **kwargs: create, get=fail_lookup)
    monkeypatch.setattr(meetings, "_get_google_calendar_service", lambda user_id: SimpleNamespace(events=lambda: events))
    monkeypatch.setattr(meetings, "time", SimpleNamespace(sleep=lambda _: None))
    future = datetime.now(timezone.utc) + timedelta(days=1)
    response = client.post("/api/v1/meetings/google/create", headers=headers, json={"title": "Kiểm thử", "start_at": future.isoformat()})
    assert response.is_success
    event = response.json()
    assert event["status"] == "conference_pending" and event["event_id"] == inserted["id"]
    assert event["calendar_url"] == inserted["htmlLink"]

    generated = client.post("/api/v1/meetings/generate-minutes", headers=headers, json={
        "title": "Họp kiểm thử", "meeting_date": "2026-11-27", "participants": ["Nguyễn A"],
        "raw_notes": "Giao công việc và cần hoàn thành trước ngày đề ra.",
    }).json()
    url = f"/api/v1/meetings/{generated['id']}/docx"
    assert client.get(url).status_code == 401
    output = client.get(url, headers=headers)
    assert output.is_success
    exported = Document(BytesIO(output.content))
    assert exported.paragraphs[0].text == generated["title"]
    assert any("Nguyễn A" in paragraph.text for paragraph in exported.paragraphs)


def test_task_schedule_document_update_delete_and_audit(client):
    manager, headers = account("manager")
    admin = authorization(users_collection.find_one({"username": "admin"}))

    task = client.post("/api/tasks/", headers=headers, json={
        "title": "Công việc ban đầu",
        "description": "Mô tả",
        "assignee_id": str(manager["_id"]),
    })
    assert task.is_success
    task_id = task.json()["id"]
    updated = client.patch(f"/api/tasks/{task_id}", headers=headers, json={"title": "Công việc đã sửa"})
    assert updated.is_success and updated.json()["title"] == "Công việc đã sửa"
    assert client.delete(f"/api/tasks/{task_id}", headers=headers).is_success

    schedule = client.post("/api/v1/schedules/", headers=headers, json={
        "title": "Lịch ban đầu",
        "start_time": "2026-12-20T09:00:00+07:00",
        "end_time": "2026-12-20T10:00:00+07:00",
    })
    assert schedule.is_success
    schedule_id = schedule.json()["id"]
    changed = client.patch(f"/api/v1/schedules/{schedule_id}", headers=headers, json={"title": "Lịch đã sửa"})
    assert changed.is_success and changed.json()["title"] == "Lịch đã sửa"
    assert client.delete(f"/api/v1/schedules/{schedule_id}", headers=headers).is_success

    document = client.post("/api/documents/", headers=admin, data={
        "title": "Văn bản ban đầu",
        "doc_number": uuid4().hex,
        "content": "Nội dung kiểm thử.",
    })
    assert document.is_success
    document_id = document.json()["id"]
    changed_document = client.patch(f"/api/v1/documents/{document_id}", headers=admin, json={
        "title": "Văn bản đã sửa",
        "content": "Nội dung đã sửa.",
    })
    assert changed_document.is_success
    assert changed_document.json()["title"] == "Văn bản đã sửa"

    assert audit_logs_collection.find_one({"entity_type": "task", "action": "create"})


def test_password_reset_and_session_revocation(client):
    user, headers = account("employee")
    password = "SessionTest@123"
    users_collection.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": __import__("backend.security", fromlist=["hash_password"]).hash_password(password)}},
    )
    login = client.post("/api/auth/login", json={"username": user["email"], "password": password})
    assert login.is_success
    session_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/auth/sessions", headers=session_headers).is_success

    forgot = client.post("/api/auth/forgot-password", json={"identifier": user["email"]})
    assert forgot.is_success
    reset_token = forgot.json().get("reset_token")
    assert reset_token
    reset_result = client.post("/api/auth/reset-password", json={
        "token": reset_token,
        "new_password": "ResetSession@123",
    })
    assert reset_result.is_success
    assert client.post(
        "/api/auth/login",
        json={"username": user["email"], "password": "ResetSession@123"},
    ).is_success
    reset_login = client.post(
        "/api/auth/login",
        json={"username": user["email"], "password": "ResetSession@123"},
    )
    assert reset_login.is_success
    reset_headers = {"Authorization": f"Bearer {reset_login.json()['access_token']}"}
    changed = client.post(
        "/api/auth/change-password",
        headers=reset_headers,
        json={"current_password": "ResetSession@123", "new_password": "NewSession@123"},
    )
    assert changed.is_success
    assert client.get("/api/auth/me", headers=session_headers).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"username": user["email"], "password": "NewSession@123"},
    ).is_success


def test_report_exports_return_downloadable_files(client):
    _, headers = account("manager")
    csv_response = client.get("/api/v1/reports/export/csv", headers=headers)
    assert csv_response.status_code == 200
    assert "text/csv" in csv_response.headers["content-type"]
    assert "bao-cao-nexusoffice.csv" in csv_response.headers["content-disposition"]
    assert "Nhân viên" in csv_response.text
    assert "Biên bản cuộc họp" in csv_response.text

    xlsx_response = client.get("/api/v1/reports/export/xlsx", headers=headers)
    assert xlsx_response.status_code == 200
    assert "spreadsheetml.sheet" in xlsx_response.headers["content-type"]
    assert "bao-cao-nexusoffice.xlsx" in xlsx_response.headers["content-disposition"]
    assert xlsx_response.content[:2] == b"PK"
    from openpyxl import load_workbook
    workbook = load_workbook(BytesIO(xlsx_response.content), read_only=True)
    assert any(
        row[0] == "Biên bản cuộc họp"
        for row in workbook.active.iter_rows(min_row=2, values_only=True)
    )
    workbook.close()


def test_two_step_approval_and_meeting_action_create_task(client):
    first_user, first_headers = account("manager")
    second_user, second_headers = account("manager")
    requester, requester_headers = account("employee")
    admin = authorization(users_collection.find_one({"username": "admin"}))

    assert client.put("/api/v1/settings/", headers=admin, json={"require_two_step_approval": True}).is_success
    try:
        submitted = client.post("/api/v1/approvals/", headers=requester_headers, json={
            "title": "Trình ký hai cấp",
            "content": "Nội dung trình ký cần hai người duyệt.",
            "request_type": "document",
            "approver_ids": [str(first_user["_id"]), str(second_user["_id"])],
        })
        assert submitted.is_success
        approval_id = submitted.json()["id"]
        first_decision = client.post(f"/api/v1/approvals/{approval_id}/decide", headers=first_headers, json={"action": "approved"})
        assert first_decision.is_success and first_decision.json()["status"] == "pending"
        second_decision = client.post(f"/api/v1/approvals/{approval_id}/decide", headers=second_headers, json={"action": "approved"})
        assert second_decision.is_success and second_decision.json()["status"] == "approved"
    finally:
        settings_collection.delete_one({"_id": "global_config"})

    _, headers = account("employee")
    meeting = client.post("/api/v1/meetings/generate-minutes", headers=headers, json={
        "title": "Họp kiểm thử đầu việc",
        "meeting_date": "2026-12-20",
        "participants": ["Nguyễn A"],
        "raw_notes": "Cần hoàn thành báo cáo trước ngày 25/12.",
    })
    assert meeting.is_success
    meeting_id = meeting.json()["id"]
    assignee_id = str(users_collection.find_one({"role": "employee"})["_id"])
    converted = client.post(
        f"/api/v1/meetings/{meeting_id}/action-items/tasks",
        headers=headers,
        json={"action_item_index": 0, "assignee_id": assignee_id, "deadline": "2026-12-25T10:00:00+07:00"},
    )
    assert converted.is_success
    assert tasks_collection.find_one({"_id": ObjectId(converted.json()["id"])})
