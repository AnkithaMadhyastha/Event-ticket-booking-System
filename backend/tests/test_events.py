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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 0,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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
            "total_seats": 100,
            "event_code": "PYCONF2027",
            "category": "conference",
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


def test_admin_can_create_event_with_code_and_category(
    event_client, admin_headers
):
    client, _ = event_client

    response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "TECH2027",
            "title": "Technology Summit",
            "description": "Technology event",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    assert response.status_code == 201
    data = response.json()
    assert data["event_code"] == "TECH2027"
    assert data["category"] == "conference"


def test_duplicate_event_code_is_rejected(
    event_client, admin_headers
):
    client, _ = event_client

    event_data = {
        "event_code": "TECH2027",
        "title": "Technology Summit",
        "venue": "Bengaluru",
        "category": "conference",
        "event_date": "2027-05-15T10:00:00",
        "total_seats": 100,
        "ticket_price": 500
    }

    first = client.post(
        "/api/events", headers=admin_headers, json=event_data
    )
    assert first.status_code == 201

    second = client.post(
        "/api/events", headers=admin_headers, json=event_data
    )

    assert second.status_code == 409
    assert second.json()["detail"] == "Event code already exists"


def test_event_creation_requires_event_code(
    event_client, admin_headers
):
    client, _ = event_client

    response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "title": "Technology Summit",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100
        }
    )

    assert response.status_code == 422


def test_event_creation_requires_category(
    event_client, admin_headers
):
    client, _ = event_client

    response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "TECH2027",
            "title": "Technology Summit",
            "venue": "Bengaluru",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100
        }
    )

    assert response.status_code == 422


def test_admin_can_update_event_code_and_category(
    event_client, admin_headers
):
    client, _ = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "TECH2027",
            "title": "Technology Summit",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100
        }
    )

    event_id = create_response.json()["id"]

    response = client.put(
        f"/api/events/{event_id}",
        headers=admin_headers,
        json={
            "event_code": "AI2027",
            "category": "workshop"
        }
    )

    assert response.status_code == 200
    assert response.json()["event_code"] == "AI2027"
    assert response.json()["category"] == "workshop"


def test_updating_event_to_duplicate_code_is_rejected(
    event_client, admin_headers
):
    client, _ = event_client

    first = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "TECH2027",
            "title": "Technology Summit",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100
        }
    )

    second = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "AI2027",
            "title": "AI Workshop",
            "venue": "Mysuru",
            "category": "workshop",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 50
        }
    )

    second_id = second.json()["id"]

    response = client.put(
        f"/api/events/{second_id}",
        headers=admin_headers,
        json={"event_code": "TECH2027"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Event code already exists"

def test_search_events_by_title(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "PYTHON2027",
            "title": "Python Developer Conference",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "JAVA2027",
            "title": "Java Workshop",
            "venue": "Mysuru",
            "category": "workshop",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 50,
            "ticket_price": 300
        }
    )

    response = client.get(
        "/api/events/search",
        params={"name": "Python"}
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["title"] == "Python Developer Conference"

def test_search_events_by_venue(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "TECH2027",
            "title": "Technology Summit",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "MUSIC2027",
            "title": "Music Festival",
            "venue": "Mysuru",
            "category": "festival",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 200,
            "ticket_price": 800
        }
    )

    response = client.get(
        "/api/events/search",
        params={"venue": "Bengaluru"}
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["venue"] == "Bengaluru"


def test_admin_can_add_event_seats(event_client, admin_headers):
    client, _ = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "ADDSEATS2027",
            "title": "Seat Addition Test",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    assert create_response.status_code == 201
    event_id = create_response.json()["id"]

    response = client.post(
        f"/api/events/{event_id}/add-seats",
        headers=admin_headers,
        json={"seats": 50}
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Seats added successfully"
    assert response.json()["total_seats"] == 150
    assert response.json()["available_seats"] == 150


def test_normal_user_cannot_add_event_seats(
    event_client, admin_headers
):
    client, TestingSessionLocal = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "USERSEATS2027",
            "title": "User Seat Test",
            "venue": "Mysuru",
            "category": "workshop",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 300
        }
    )

    assert create_response.status_code == 201
    event_id = create_response.json()["id"]

    db = TestingSessionLocal()
    user = models.User(
        email="normaluser@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id)})
    db.close()

    response = client.post(
        f"/api/events/{event_id}/add-seats",
        headers={"Authorization": f"Bearer {token}"},
        json={"seats": 50}
    )

    assert response.status_code == 403


@pytest.mark.parametrize("seats", [0, -5])
def test_add_event_seats_rejects_non_positive_values(
    event_client, admin_headers, seats
):
    client, _ = event_client

    create_response = client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "INVALIDSEATS2027",
            "title": "Invalid Seat Test",
            "venue": "Udupi",
            "category": "conference",
            "event_date": "2027-07-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 400
        }
    )

    assert create_response.status_code == 201
    event_id = create_response.json()["id"]

    response = client.post(
        f"/api/events/{event_id}/add-seats",
        headers=admin_headers,
        json={"seats": seats}
    )

    assert response.status_code == 422


def test_event_list_returns_only_upcoming_events(event_client):
    from datetime import datetime, timedelta

    client, TestingSessionLocal = event_client
    db = TestingSessionLocal()

    past_event = models.Event(
        event_code="PAST2026",
        title="Past Event",
        venue="Bengaluru",
        category="conference",
        event_date=datetime.now() - timedelta(days=2),
        total_seats=100,
        available_seats=100,
        ticket_price=500
    )

    future_event = models.Event(
        event_code="FUTURE2027",
        title="Future Event",
        venue="Mysuru",
        category="conference",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100,
        ticket_price=500
    )

    db.add_all([past_event, future_event])
    db.commit()
    db.close()

    response = client.get("/api/events")

    assert response.status_code == 200
    event_codes = [event["event_code"] for event in response.json()]
    assert "FUTURE2027" in event_codes
    assert "PAST2026" not in event_codes


def test_event_list_can_include_past_events(event_client):
    from datetime import datetime, timedelta

    client, TestingSessionLocal = event_client
    db = TestingSessionLocal()

    past_event = models.Event(
        event_code="ADMINPAST2026",
        title="Admin Past Event",
        venue="Udupi",
        category="conference",
        event_date=datetime.now() - timedelta(days=2),
        total_seats=100,
        available_seats=100,
        ticket_price=500
    )

    db.add(past_event)
    db.commit()
    db.close()

    response = client.get("/api/events?include_past=true")

    assert response.status_code == 200
    event_codes = [event["event_code"] for event in response.json()]
    assert "ADMINPAST2026" in event_codes

def test_search_events_by_category(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "AIWORKSHOP2027",
            "title": "AI Workshop",
            "venue": "Bengaluru",
            "category": "workshop",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "MUSICFEST2027",
            "title": "Music Festival",
            "venue": "Mysuru",
            "category": "festival",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 800
        }
    )

    response = client.get(
        "/api/events/search",
        params={"category": "workshop"}
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["category"] == "workshop"

def test_search_events_by_minimum_price(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "BUDGET2027",
            "title": "Budget Workshop",
            "venue": "Bengaluru",
            "category": "workshop",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 200
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "PREMIUM2027",
            "title": "Premium Conference",
            "venue": "Mysuru",
            "category": "conference",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 1000
        }
    )

    response = client.get(
        "/api/events/search",
        params={"min_price": 500}
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["ticket_price"] == 1000

def test_search_events_by_maximum_price(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "ECONOMY2027",
            "title": "Economy Workshop",
            "venue": "Bengaluru",
            "category": "workshop",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 200
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "LUXURY2027",
            "title": "Luxury Conference",
            "venue": "Mysuru",
            "category": "conference",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 1000
        }
    )

    response = client.get(
        "/api/events/search",
        params={"max_price": 500}
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["ticket_price"] == 200

def test_search_events_by_date_range(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "MAY2027",
            "title": "May Technology Summit",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "JUNE2027",
            "title": "June Music Festival",
            "venue": "Mysuru",
            "category": "festival",
            "event_date": "2027-06-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 800
        }
    )

    response = client.get(
        "/api/events/search",
        params={
            "start_date": "2027-05-01T00:00:00",
            "end_date": "2027-05-31T23:59:59"
        }
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["title"] == "May Technology Summit"
def test_search_events_with_combined_filters(event_client, admin_headers):
    client, _ = event_client

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "COMBINED2027",
            "title": "AI Conference",
            "venue": "Bengaluru",
            "category": "conference",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 500
        }
    )

    client.post(
        "/api/events",
        headers=admin_headers,
        json={
            "event_code": "OTHER2027",
            "title": "Music Festival",
            "venue": "Mysuru",
            "category": "festival",
            "event_date": "2027-05-15T10:00:00",
            "total_seats": 100,
            "ticket_price": 800
        }
    )

    response = client.get(
        "/api/events/search",
        params={
            "category": "conference",
            "min_price": 300,
            "max_price": 700,
            "start_date": "2027-05-01T00:00:00",
            "end_date": "2027-05-31T23:59:59"
        }
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["event_code"] == "COMBINED2027"