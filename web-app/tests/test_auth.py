"""Tests for register, login, logout, and protected routes."""

USERNAME = "test_user"
PASSWORD = "test_password"


def register(client, username=USERNAME, password=PASSWORD):
    """Register a user with the given client."""
    return client.post("/register", data={"username": username, "password": password})


def login(client, password=PASSWORD, next_url=None):
    """Log in with the given client, optionally with a ?next= target."""
    url = "/login" if next_url is None else f"/login?next={next_url}"
    return client.post(url, data={"username": USERNAME, "password": password})


def test_protected_page_redirects_to_login(app):
    """A logged out visit to the dashboard redirects to the login page."""
    response = app.test_client().get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_protected_api_returns_401(app):
    """A logged out API call gets a 401 instead of a redirect."""
    response = app.test_client().get("/api/inventory")
    assert response.status_code == 401
    assert response.get_json() == {"error": "Login required"}


def test_login_and_register_pages_render(app):
    """The login and register pages load without logging in."""
    client = app.test_client()
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200


def test_register_logs_user_in(app):
    """Registering creates the account and logs the user in."""
    client = app.test_client()
    response = register(client)
    assert response.status_code == 302
    assert client.get("/").status_code == 200


def test_register_rejects_short_password(app):
    """Passwords under 8 characters are rejected."""
    response = register(app.test_client(), password="short")
    assert response.status_code == 400


def test_register_rejects_duplicate_username(app):
    """The same username cannot be registered twice."""
    register(app.test_client())
    response = register(app.test_client())
    assert response.status_code == 400


def test_login_success(app):
    """The right password logs the user in and opens the dashboard."""
    register(app.test_client())
    client = app.test_client()
    response = login(client)
    assert response.status_code == 302
    assert client.get("/").status_code == 200


def test_login_wrong_password(app):
    """A wrong password returns 401 and does not log the user in."""
    register(app.test_client())
    client = app.test_client()
    response = login(client, password="wrongpass1")
    assert response.status_code == 401
    assert client.get("/").status_code == 302


def test_login_follows_safe_next(app):
    """After login, a local ?next= page is followed."""
    register(app.test_client())
    response = login(app.test_client(), next_url="/capture")
    assert response.headers["Location"].endswith("/capture")


def test_login_ignores_unsafe_next(app):
    """After login, an outside ?next= link is ignored (no open redirect)."""
    register(app.test_client())
    response = login(app.test_client(), next_url="//wrong.com")
    assert "wrong.com" not in response.headers["Location"]


def test_logout_clears_session(app):
    """After logging out, protected pages redirect to login again."""
    client = app.test_client()
    register(client)
    client.post("/logout")
    assert client.get("/").status_code == 302
