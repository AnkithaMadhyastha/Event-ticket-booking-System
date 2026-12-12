
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db
from app import models
from app.security import hash_password, create_access_token
from datetime import datetime, timedelta


@pytest.fixture
def booking_client():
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
        yield client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()

@pytest.fixture
def user_headers(booking_client):
    from app.database import SessionLocal

    # Use the test database through the overridden dependency.
    db = next(app.dependency_overrides[get_db]())

    user = models.User(
        email="user@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token({"sub": str(user.id)})
    db.close()

    return {"Authorization": f"Bearer {token}"}


def test_booking_requires_authentication(booking_client):
    response = booking_client.post(
        "/api/bookings",
        json={
            "event_id": 1,
            "quantity": 2
        }
    )

    assert response.status_code == 401

def test_user_can_book_tickets(booking_client, user_headers):
    # Create an event in the test database.
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Python Conference",
        description="Technology event",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={
            "event_id": event_id,
            "quantity": 2
        }
    )

    assert response.status_code == 201
    assert response.json()["quantity"] == 2
    assert response.json()["event_id"] == event_id
    assert response.json()["status"] == "confirmed"
def test_booking_rejected_when_seats_insufficient(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Python Conference",
        description="Technology event",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=5,
        available_seats=1
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Not enough seats available"

def test_booking_rejected_for_nonexistent_event(booking_client, user_headers):
    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": 9999, "quantity": 2}
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Event not found"

def test_booking_reduces_available_seats(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 3}
    )

    assert response.status_code == 201

    db = next(app.dependency_overrides[get_db]())
    updated_event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert updated_event.available_seats == 97

    db.close()

def test_user_cannot_create_duplicate_active_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Python Conference",
        description="Technology event",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    first_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    second_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 1}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["detail"] == "You already have an active booking for this event"


def test_user_can_view_own_bookings(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    assert booking_response.status_code == 201

    response = booking_client.get(
        "/api/bookings/my",
        headers=user_headers
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["event_id"] == event_id
    assert response.json()[0]["quantity"] == 2
    assert response.json()[0]["status"] == "confirmed"

def test_user_cannot_view_other_users_bookings(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id

    # Create a second user.
    second_user = models.User(
        email="second@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )

    db.add(second_user)
    db.commit()
    db.refresh(second_user)

    second_token = create_access_token({"sub": str(second_user.id)})
    second_headers = {"Authorization": f"Bearer {second_token}"}

    db.close()

    # First user creates a booking.
    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    assert booking_response.status_code == 201

    # Second user should not see the first user's booking.
    response = booking_client.get(
        "/api/bookings/my",
        headers=second_headers
    )

    assert response.status_code == 200
    assert response.json() == []

def test_user_can_cancel_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 3}
    )

    booking_id = booking_response.json()["id"]

    response = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=user_headers
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Booking cancelled successfully"

    db = next(app.dependency_overrides[get_db]())
    updated_event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    updated_booking = db.query(models.Booking).filter(
        models.Booking.id == booking_id
    ).first()

    assert updated_event.available_seats == 100
    assert updated_booking.status == "cancelled"

    db.close()

def test_user_cannot_cancel_other_users_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)

    second_user = models.User(
        email="second@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )

    db.add(second_user)
    db.commit()
    db.refresh(second_user)

    second_token = create_access_token({"sub": str(second_user.id)})
    second_headers = {"Authorization": f"Bearer {second_token}"}

    event_id = event.id
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    booking_id = booking_response.json()["id"]

    response = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=second_headers
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Booking not found"
def test_user_cannot_cancel_booking_twice(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="AI Conference",
        description="AI Technology",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=100,
        available_seats=100
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    booking_id = booking_response.json()["id"]

    first_cancel = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=user_headers
    )

    second_cancel = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=user_headers
    )

    assert first_cancel.status_code == 200
    assert second_cancel.status_code == 409
    assert second_cancel.json()["detail"] == "Booking is already cancelled"

def test_booking_more_than_available_seats(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Python Conference",
        description="Technology event",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=5,
        available_seats=5
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={
            "event_id": event_id,
            "quantity": 10
        }
    )

    assert response.status_code == 409

def test_booking_rejected_when_event_is_full(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Full Event",
        description="No seats available",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=5,
        available_seats=0
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={
            "event_id": event_id,
            "quantity": 1
        }
    )

    assert response.status_code == 409
def test_cancellation_restores_available_seats(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Python Conference",
        description="Technology event",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=10,
        available_seats=10
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={
            "event_id": event_id,
            "quantity": 3
        }
    )

    assert booking_response.status_code == 201

    booking_id = booking_response.json()["id"]

    cancel_response = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=user_headers
    )

    assert cancel_response.status_code == 200

    db = next(app.dependency_overrides[get_db]())
    updated_event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert updated_event.available_seats == 10

    db.close()


def test_booking_rejected_with_zero_quantity(booking_client, user_headers):
    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": 1, "quantity": 0}
    )

    assert response.status_code == 422


def test_booking_rejected_with_negative_quantity(booking_client, user_headers):
    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": 1, "quantity": -2}
    )

    assert response.status_code == 422


def test_booking_rejected_with_missing_quantity(booking_client, user_headers):
    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": 1}
    )

    assert response.status_code == 422


def test_booking_rejected_with_invalid_quantity_type(booking_client, user_headers):
    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": 1, "quantity": "invalid"}
    )

    assert response.status_code == 422

def test_available_seats_never_become_negative(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        title="Seat Limit Event",
        description="Testing seat limits",
        venue="Bengaluru",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=5,
        available_seats=5
    )

    db.add(event)
    db.commit()
    db.refresh(event)
    event_id = event.id
    db.close()

    response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 6}
    )

    assert response.status_code == 409

    db = next(app.dependency_overrides[get_db]())

    updated_event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert updated_event.available_seats == 5
    assert updated_event.available_seats >= 0

    db.close()
