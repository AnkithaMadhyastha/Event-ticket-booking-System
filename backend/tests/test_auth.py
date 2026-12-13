import os
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db


@pytest.fixture
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine
    )

    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def test_user_can_register(client):
    response = client.post(
        "/api/auth/register",
        json={
            "email": "test@example.com",
            "password": "secret123"
        }
    )

    assert response.status_code == 201
    assert response.json()["email"] == "test@example.com"


def test_duplicate_email_registration(client):
    data = {
        "email": "test@example.com",
        "password": "secret123"
    }

    client.post("/api/auth/register", json=data)

    response = client.post("/api/auth/register", json=data)

    assert response.status_code == 409

def test_user_can_login(client):
    client.post(
        "/api/auth/register",
        json={
            "email": "login@example.com",
            "password": "secret123"
        }
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "login@example.com",
            "password": "secret123"
        }
    )

    assert response.status_code == 200
    assert "access_token" in response.json()
    assert response.json()["token_type"] == "bearer"


def test_login_with_wrong_password(client):
    client.post(
        "/api/auth/register",
        json={
            "email": "login@example.com",
            "password": "secret123"
        }
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "login@example.com",
            "password": "wrong123"
        }
    )

    assert response.status_code == 401


def test_login_with_unknown_email(client):
    response = client.post(
        "/api/auth/login",
        json={
            "email": "unknown@example.com",
            "password": "secret123"
        }
    )

    assert response.status_code == 401

def test_user_can_access_protected_profile(client):
    client.post(
        "/api/auth/register",
        json={
            "email": "profile@example.com",
            "password": "secret123"
        }
    )

    login = client.post(
        "/api/auth/login",
        json={
            "email": "profile@example.com",
            "password": "secret123"
        }
    )

    token = login.json()["access_token"]

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert response.json()["email"] == "profile@example.com"


def test_protected_profile_rejects_invalid_token(client):
    response = client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer invalid-token"}
    )

    assert response.status_code == 401


def test_protected_profile_requires_token(client):
    response = client.get("/api/auth/me")

    assert response.status_code == 401
    
def test_registration_rejects_short_password(client):
    response = client.post(
        "/api/auth/register",
        json={
            "email": "short@example.com",
            "password": "123"
        }
    )

    assert response.status_code == 422

def test_registration_stores_hashed_password(client):
    from app.models import User
    from app.dependencies import get_db
    from app.security import verify_password

    client.post(
        "/api/auth/register",
        json={
            "email": "hashcheck@example.com",
            "password": "secret123"
        }
    )

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)

    try:
        user = db.query(User).filter(
            User.email == "hashcheck@example.com"
        ).first()

        assert user is not None
        assert user.hashed_password != "secret123"
        assert verify_password("secret123", user.hashed_password)
    finally:
        db.close()
        db_generator.close()
def test_protected_profile_rejects_expired_token(client):
    from datetime import datetime, timedelta, timezone
    from jose import jwt
    from app.security import SECRET_KEY, ALGORITHM

    expired_token = jwt.encode(
        {
            "sub": "1",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5)
        },
        SECRET_KEY,
        algorithm=ALGORITHM
    )

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"}
    )

    assert response.status_code == 401

def test_production_requires_secret_key():
    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env.pop("SECRET_KEY", None)

    result = subprocess.run(
        [sys.executable, "-c", "import app.security"],
        env=env,
        capture_output=True,
        text=True
    )

    assert result.returncode != 0
    assert "SECRET_KEY must be configured in production" in result.stderr


def test_development_allows_default_secret_key():
    env = os.environ.copy()
    env["ENVIRONMENT"] = "development"
    env.pop("SECRET_KEY", None)

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.security import SECRET_KEY; "
            "assert SECRET_KEY == 'dev-only-change-this-secret-key'"
        ],
        env=env,
        capture_output=True,
        text=True
    )

    assert result.returncode == 0, result.stderr