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

def test_get_event_by_id(event_client, admin_headers):
    client, _ = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Conference",
            "description": "Python developers meetup",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    response = client.get(f"/api/events/{event_id}")

    assert response.status_code == 200
    assert response.json()["title"] == "Python Conference"
    assert response.json()["available_seats"] == 100

def test_get_nonexistent_event_returns_404(event_client):
    client, _ = event_client

    response = client.get("/api/events/9999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Event not found"

def test_admin_can_update_event(event_client, admin_headers):
    client, _ = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Conference",
            "description": "Python meetup",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    response = client.put(
        f"/api/events/{event_id}",
        headers=admin_headers,
        json={"title": "Advanced Python Conference"}
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Advanced Python Conference"
    assert response.json()["total_seats"] == 100

def test_normal_user_cannot_update_event(event_client, admin_headers):
    client, TestingSessionLocal = event_client

    # Create an event as admin
    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Conference",
            "description": "Python meetup",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    # Create a normal user
    db = TestingSessionLocal()
    user = models.User(
        email="normaluser@example.com",
        hashed_password=hash_password("user12345"),
        is_admin=False
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id)})
    db.close()

    # Attempt to update the event
    response = client.put(
        f"/api/events/{event_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": "Unauthorized Update"}
    )

    assert response.status_code == 403

def test_admin_can_delete_event(event_client, admin_headers):
    client, _ = event_client

    # Create an event
    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Conference",
            "description": "Python meetup",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    # Delete the event
    response = client.delete(
        f"/api/events/{event_id}",
        headers=admin_headers
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Event deleted successfully"

    # Verify that the event no longer exists
    get_response = client.get(f"/api/events/{event_id}")

    assert get_response.status_code == 404

def test_normal_user_cannot_delete_event(event_client, admin_headers):
    client, TestingSessionLocal = event_client

    # Admin creates an event
    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Python Conference",
            "description": "Python meetup",
            "venue": "Bengaluru",
            "event_date": "2027-01-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    # Create a normal user
    db = TestingSessionLocal()

    user = models.User(
        email="deleteuser@example.com",
        hashed_password=hash_password("user12345"),
        is_admin=False
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id)})
    db.close()

    # Normal user attempts deletion
    response = client.delete(
        f"/api/events/{event_id}",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403

    # Confirm event still exists
    get_response = client.get(f"/api/events/{event_id}")
    assert get_response.status_code == 200

def test_update_nonexistent_event_returns_404(event_client, admin_headers):
    client, _ = event_client

    response = client.put(
        "/api/events/9999",
        headers=admin_headers,
        json={"title": "Updated Conference"}
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Event not found"