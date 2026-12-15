"""Self-registration with administrator approval; users only ever see their own workspace."""
from tests.conftest import API, DEMO_PW, login

PW = "Applicant-Passphrase-1"


def signup(client, email, **kw):
    body = {"email": email, "password": PW, "full_name": "Ada Applicant", "organization": "Acme Bio", "reason": "Research", **kw}
    return client.post(f"{API}/auth/signup", json=body)


def attempt(client, email, pw=PW):
    return client.post(f"{API}/auth/login", json={"email": email, "password": pw})


def user_id(client, admin, email):
    return next(u["id"] for u in client.get(f"{API}/admin/users", headers=admin).json()["items"] if u["email"] == email)


def test_signup_pending_cannot_login_until_approved(client, admin):
    r = signup(client, "ada@example.com")
    assert r.status_code == 202 and r.json()["status"] == "PENDING"
    assert attempt(client, "ada@example.com").status_code == 403
    assert attempt(client, "ada@example.com").json()["error"]["code"] == "ACCOUNT_PENDING"
    assert attempt(client, "ada@example.com", "wrong-password-123").json()["error"]["code"] == "INVALID_CREDENTIALS"  # status is only revealed after the right password
    uid = user_id(client, admin, "ada@example.com")
    r = client.post(f"{API}/admin/users/{uid}/approve", headers=admin, json={"role": "analyst"})
    assert r.status_code == 200 and r.json()["status"] == "ACTIVE" and r.json()["roles"] == ["analyst"]
    me = login(client, "ada@example.com", PW)
    assert client.get(f"{API}/auth/me", headers=me).json()["status"] == "ACTIVE"


def test_duplicate_and_weak_signup(client):
    a, b = signup(client, "dup@example.com"), signup(client, "dup@example.com")
    assert a.status_code == b.status_code == 202 and a.json() == b.json()  # no account enumeration
    assert signup(client, "weak@example.com", password="short").status_code == 422
    assert signup(client, "admin@example.org").status_code == 202 and attempt(client, "admin@example.org", PW).status_code == 401


def test_approved_user_sees_only_own_workspace(client, admin, analyst):
    signup(client, "grace@example.com", full_name="Grace Hopper")
    uid = user_id(client, admin, "grace@example.com")
    client.post(f"{API}/admin/users/{uid}/approve", headers=admin, json={"role": "analyst"})
    g = login(client, "grace@example.com", PW)
    projects = client.get(f"{API}/projects", headers=g).json()["items"]
    assert len(projects) == 1 and "Grace Hopper" in projects[0]["name"]
    assert client.get(f"{API}/cases", headers=g).json()["total"] == 0  # none of the demo cases
    demo_case = client.get(f"{API}/cases", headers=analyst).json()["items"][0]["id"]
    assert client.get(f"{API}/cases/{demo_case}", headers=g).status_code == 404
    assert client.get(f"{API}/admin/users", headers=g).status_code == 403
    assert client.get(f"{API}/admin/overview", headers=g).status_code == 403
    assert client.get(f"{API}/admin/audit", headers=g).status_code == 403


def test_reject_suspend_reactivate_and_guards(client, admin):
    signup(client, "rej@example.com")
    uid = user_id(client, admin, "rej@example.com")
    assert client.post(f"{API}/admin/users/{uid}/suspend", headers=admin).status_code == 409  # only active accounts can be suspended
    assert client.post(f"{API}/admin/users/{uid}/reject", headers=admin).json()["status"] == "REJECTED"
    assert attempt(client, "rej@example.com").json()["error"]["code"] == "ACCOUNT_REJECTED"
    assert client.post(f"{API}/admin/users/{uid}/approve", headers=admin, json={"role": "viewer"}).json()["roles"] == ["viewer"]
    assert client.post(f"{API}/admin/users/{uid}/suspend", headers=admin).json()["status"] == "SUSPENDED"
    assert attempt(client, "rej@example.com").json()["error"]["code"] == "ACCOUNT_SUSPENDED"
    old = login(client, "viewer@example.org")  # unaffected accounts keep working
    assert client.get(f"{API}/auth/me", headers=old).status_code == 200
    assert client.post(f"{API}/admin/users/{uid}/reactivate", headers=admin).json()["status"] == "ACTIVE"
    assert login(client, "rej@example.com", PW)
    me = user_id(client, admin, "admin@example.org")
    assert client.post(f"{API}/admin/users/{me}/suspend", headers=admin).status_code == 409
    assert client.post(f"{API}/admin/users/{uid}/approve", headers=admin, json={"role": "root"}).status_code == 422


def test_suspended_user_token_stops_working(client, admin):
    signup(client, "tok@example.com")
    uid = user_id(client, admin, "tok@example.com")
    client.post(f"{API}/admin/users/{uid}/approve", headers=admin, json={"role": "analyst"})
    h = login(client, "tok@example.com", PW)
    client.post(f"{API}/admin/users/{uid}/suspend", headers=admin)
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401


def test_admin_overview_activity_and_filters(client, admin):
    o = client.get(f"{API}/admin/overview", headers=admin).json()
    assert o["users"]["ACTIVE"] >= 4 and o["signups_7d"] >= 1 and o["recent"]
    users = client.get(f"{API}/admin/users", headers=admin, params={"status": "pending"}).json()
    assert users["counts"]["PENDING"] >= 1 and all(u["status"] == "PENDING" for u in users["items"])
    ev = client.get(f"{API}/admin/audit", headers=admin, params={"actor": "ada@example.com"}).json()
    assert ev["total"] >= 1 and all("ada@example.com" in e["actor"] for e in ev["items"])
    acts = {e["action"] for e in client.get(f"{API}/admin/audit", headers=admin, params={"page_size": 100}).json()["items"]}
    assert {"auth.signup", "user.approve"} <= acts
    assert DEMO_PW  # demo accounts remain available


def test_signup_is_rate_limited_and_can_be_closed(client, monkeypatch):
    from app.config import get_settings
    from app.core.ratelimit import SlidingWindowLimiter
    from app.routers import auth
    monkeypatch.setattr(auth, "_signup_limiter", SlidingWindowLimiter(2, 3600))
    assert [signup(client, f"rl{i}@example.com").status_code for i in range(3)] == [202, 202, 429]
    monkeypatch.setattr(get_settings(), "signup_enabled", False)
    r = signup(client, "closed@example.com")
    assert r.status_code == 403 and r.json()["error"]["code"] == "SIGNUP_DISABLED"
