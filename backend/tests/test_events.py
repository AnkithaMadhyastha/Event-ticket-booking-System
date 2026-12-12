import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db
from app import models
from app.security import hash_password, create_access_token


@pytest.fixture
def event_client():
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

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


@pytest.fixture
def admin_headers(event_client):
    _, TestingSessionLocal = event_client

    db = TestingSessionLocal()

    admin = models.User(
        email="admin@example.com",
        hashed_password=hash_password("admin123"),
        is_admin=True
    )

    db.add(admin)
    db.commit()
    db.refresh(admin)

    token = create_access_token({"sub": str(admin.id)})
    db.close()

    return {"Authorization": f"Bearer {token}"}


def test_event_list_endpoint_exists(event_client):
    client, _ = event_client

    response = client.get("/api/events")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_event_creation_requires_authentication(event_client):
    client, _ = event_client

    response = client.post(
        "/api/events",
        json={
            "title": "Tech Conference",
            "description": "Technology event",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    assert response.status_code == 401


def test_event_creation_rejects_zero_seats(event_client, admin_headers):
    client, _ = event_client

    response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Tech Conference",
            "description": "Technology event",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 0
        }
    )

    assert response.status_code == 422


def test_normal_user_cannot_create_event(event_client):
    client, TestingSessionLocal = event_client

    db = TestingSessionLocal()

    user = models.User(
        email="user@example.com",
        hashed_password=hash_password("user12345"),
        is_admin=False
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id)})
    db.close()

    response = client.post(
        "/api/events",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Tech Conference",
            "description": "Technology event",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    assert response.status_code == 403

def test_admin_can_create_event(event_client, admin_headers):
    client, _ = event_client

    response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Developer Conference",
            "description": "A conference for Python developers",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    assert response.status_code == 201

    data = response.json()

    assert data["title"] == "Python Developer Conference"
    assert data["total_seats"] == 100
    assert data["available_seats"] == 100