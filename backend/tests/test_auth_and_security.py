import io


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_health_security_headers_and_json_errors(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["complaints_count"] >= 22
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    not_found = client.get("/api/does-not-exist")
    assert not_found.status_code == 404
    assert "error" in not_found.get_json()

    bad_method = client.delete("/api/health")
    assert bad_method.status_code == 405
    assert "error" in bad_method.get_json()


def test_registration_validation_and_role_enforcement(client):
    # Invalid email
    r1 = client.post(
        "/api/auth/register",
        json={"email": "bad-email", "password": "Password@123", "full_name": "Test User"},
    )
    assert r1.status_code == 400

    # Short password
    r2 = client.post(
        "/api/auth/register",
        json={"email": "new@example.com", "password": "123", "full_name": "Test User"},
    )
    assert r2.status_code == 400

    # Non-string injection
    r3 = client.post(
        "/api/auth/register",
        json={"email": ["x@y.com"], "password": "Password@123", "full_name": "Test User"},
    )
    assert r3.status_code == 400

    # Valid registration ignores attempted privilege escalation (role="admin")
    r4 = client.post(
        "/api/auth/register",
        json={
            "email": "newcitizen@example.com",
            "password": "Password@123",
            "full_name": "New Citizen",
            "role": "admin",
        },
    )
    assert r4.status_code == 201
    body = r4.get_json()
    assert body["user"]["role"] == "citizen"
    assert "access_token" in body

    # Duplicate email -> 409
    r5 = client.post(
        "/api/auth/register",
        json={"email": "newcitizen@example.com", "password": "Password@123", "full_name": "Dup"},
    )
    assert r5.status_code == 409


def test_login_auth_cache_control_and_inactive_user(client):
    ok = client.post(
        "/api/auth/login",
        json={"email": "citizen@nivaran.gov.in", "password": "Citizen@123"},
    )
    assert ok.status_code == 200
    assert ok.headers.get("Cache-Control") == "no-store"
    token = ok.get_json()["access_token"]

    me = client.get("/api/auth/me", headers=_auth_header(token))
    assert me.status_code == 200
    assert me.get_json()["email"] == "citizen@nivaran.gov.in"

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "citizen@nivaran.gov.in", "password": "WrongPassword"},
    )
    assert bad_pw.status_code == 401

    inactive = client.post(
        "/api/auth/login",
        json={"email": "inactive@nivaran.gov.in", "password": "Citizen@123"},
    )
    assert inactive.status_code == 403


def test_rbac_and_idor_protections(client, seeded):
    t_c1 = seeded["tokens"]["citizen1"]
    t_c2 = seeded["tokens"]["citizen2"]
    t_water = seeded["tokens"]["water_officer"]
    t_admin = seeded["tokens"]["admin"]

    # Unauthenticated mine=true blocked
    assert client.get("/api/complaints?mine=true").status_code == 401

    # Citizen cannot access admin routes or recompute clusters
    assert client.get("/api/admin/users", headers=_auth_header(t_c1)).status_code == 403
    assert client.post("/api/clusters/recompute", headers=_auth_header(t_c1)).status_code == 403

    # IDOR: Citizen 2 cannot verify or reopen Citizen 1's complaint
    res_idor = client.post(
        f"/api/complaints/{seeded['resolved_citizen1_cid']}/verify",
        headers=_auth_header(t_c2),
        json={"verified": True},
    )
    assert res_idor.status_code == 403

    # IDOR: Citizen 1 cannot view or mark Citizen 2's notification as read
    list_c1 = client.get("/api/notifications", headers=_auth_header(t_c1))
    assert list_c1.status_code == 200
    assert all(n["id"] != seeded["notif_c2_id"] for n in list_c1.get_json()["items"])

    res_notif = client.patch(
        f"/api/notifications/{seeded['notif_c2_id']}/read",
        headers=_auth_header(t_c1),
    )
    assert res_notif.status_code == 403

    # Cross-department protection: Water officer cannot update Sanitation complaint
    res_dept = client.patch(
        f"/api/complaints/{seeded['sanitation_cid']}/status",
        headers=_auth_header(t_water),
        json={"status": "Resolved"},
    )
    assert res_dept.status_code == 403

    # Cross-department protection: Water officer cannot approve/complete Sanitation action
    res_act = client.patch(
        f"/api/actions/{seeded['proposed_action_id']}/decision",
        headers=_auth_header(t_water),
        json={"status": "Completed"},
    )
    assert res_act.status_code == 403

    # Admin self-protection & FK validation
    self_demote = client.patch(
        f"/api/admin/users/{seeded['users']['admin']}",
        headers=_auth_header(t_admin),
        json={"role": "citizen"},
    )
    assert self_demote.status_code == 400

    bad_dept = client.patch(
        f"/api/admin/users/{seeded['users']['water_officer']}",
        headers=_auth_header(t_admin),
        json={"department_id": 99999},
    )
    assert bad_dept.status_code == 400


def test_upload_magic_byte_validation_and_traversal_defense(client, seeded):
    # Spoofed PNG containing HTML script should be rejected
    res_spoof = client.post(
        "/api/complaints",
        data={
            "title": "Spoofed attachment test",
            "description": "Testing magic byte validation on PNG file upload",
            "ward_id": str(seeded["wards"]["w12"]),
            "attachment": (io.BytesIO(b"<script>alert(1)</script>"), "evil.png"),
        },
        content_type="multipart/form-data",
    )
    assert res_spoof.status_code == 400
    assert "PNG signature" in res_spoof.get_json()["error"]

    # Disallowed extension (.svg) should be rejected
    res_ext = client.post(
        "/api/complaints",
        data={
            "title": "SVG attachment test",
            "description": "Testing extension allowlist enforcement on upload",
            "ward_id": str(seeded["wards"]["w12"]),
            "attachment": (io.BytesIO(b"<svg></svg>"), "vector.svg"),
        },
        content_type="multipart/form-data",
    )
    assert res_ext.status_code == 400

    # Binary null bytes disguised as .txt should be rejected
    res_txt = client.post(
        "/api/complaints",
        data={
            "title": "Binary text upload test",
            "description": "Testing UTF-8 validation on text upload",
            "ward_id": str(seeded["wards"]["w12"]),
            "attachment": (io.BytesIO(b"abc\x00\xff\xfe"), "payload.txt"),
        },
        content_type="multipart/form-data",
    )
    assert res_txt.status_code == 400

    # Path traversal on upload serving returns 404
    assert client.get("/api/uploads/..%2Fconfig.py").status_code == 404
    assert client.get("/api/uploads/../app.py").status_code == 404


def test_input_validation_prevents_500_errors(client, seeded):
    assert client.get("/api/complaints?limit=-5").status_code == 400
    assert client.get("/api/complaints?ward_id=notanint").status_code == 400
    assert client.post("/api/ai/preview", json={"title": "water", "ward_id": "abc"}).status_code == 400
    assert client.post("/api/complaints", json=[]).status_code == 400
    assert client.post(
        "/api/complaints",
        json={
            "title": "Invalid GPS coordinates",
            "description": "Testing coordinate bounds rejection",
            "ward_id": seeded["wards"]["w12"],
            "latitude": 150.0,
            "longitude": 77.2,
        },
    ).status_code == 400
    assert client.post(
        f"/api/complaints/{seeded['resolved_citizen1_cid']}/feedback",
        json={"rating": 0, "comment": "out of range"},
    ).status_code == 400
    assert client.post(
        "/api/innovation/what-if",
        json={"ward_id": "invalid", "crew_boost_pct": 10},
    ).status_code == 400
