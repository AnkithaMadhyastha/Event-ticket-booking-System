import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import send_ticket_email

from app.main import app
from app.database import Base, get_db
from app import models
from app.security import hash_password, create_access_token
from datetime import datetime, timedelta
from unittest.mock import patch
from fastapi import HTTPException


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

@pytest.fixture
def admin_headers(booking_client):
    db = next(app.dependency_overrides[get_db]())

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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
    assert response.json()["status"] == "pending"
    assert response.json()["payment"]["status"] == "pending"
    assert response.json()["payment"]["amount"] == 0.0
def test_booking_rejected_when_seats_insufficient(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
    assert response.json()[0]["status"] == "pending"

def test_user_cannot_view_other_users_bookings(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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

    updated_payment = db.query(models.Payment).filter(
        models.Payment.booking_id == booking_id
    ).first()
    assert updated_payment.status == "cancelled"
    assert updated_event.available_seats == 100
    assert updated_booking.status == "cancelled"

    db.close()

def test_user_cannot_cancel_other_users_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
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

def create_test_event(db, price=500.0, seats=100):
    event = models.Event(
        event_code=f"TEST{int(datetime.now().timestamp() * 1000000)}",
        title="Payment Test Event",
        description="Testing payments",
        venue="Bengaluru",
        category="conference",
        event_date=datetime.now() + timedelta(days=10),
        total_seats=seats,
        available_seats=seats,
        ticket_price=price
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event.id

def test_payment_success_confirms_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    assert booking_response.status_code == 201
    data = booking_response.json()
    payment_id = data["payment"]["id"]

    assert data["payment"]["amount"] == 1000.0

    response = booking_client.post(
        f"/api/payments/{payment_id}/success",
        headers=user_headers
    )

    assert response.status_code == 200
    assert response.json()["payment_status"] == "success"
    assert response.json()["booking_status"] == "confirmed"


def test_payment_failure_marks_booking_failed(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    payment_id = booking_response.json()["payment"]["id"]

    response = booking_client.post(
        f"/api/payments/{payment_id}/failure",
        headers=user_headers
    )

    assert response.status_code == 200
    assert response.json()["payment_status"] == "failed"
    assert response.json()["booking_status"] == "failed"


def test_payment_failure_restores_seats(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, seats=10)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 3}
    )

    payment_id = booking_response.json()["payment"]["id"]

    booking_client.post(
        f"/api/payments/{payment_id}/failure",
        headers=user_headers
    )

    db = next(app.dependency_overrides[get_db]())
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert event.available_seats == 10
    db.close()


def test_user_cannot_access_another_users_payment(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)

    booking = models.Booking(
        user_id=1,
        event_id=event_id,
        quantity=1,
        status="pending"
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)

    payment = models.Payment(
        booking_id=booking.id,
        amount=500.0,
        status="pending"
    )
    db.add(payment)
    db.commit()
    payment_id = payment.id

    other_user = models.User(
        email="other@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )
    db.add(other_user)
    db.commit()
    db.refresh(other_user)

    other_token = create_access_token({"sub": str(other_user.id)})
    db.close()

    response = booking_client.post(
        f"/api/payments/{payment_id}/success",
        headers={"Authorization": f"Bearer {other_token}"}
    )

    assert response.status_code == 404


def test_repeated_payment_success_is_rejected(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 1}
    )

    payment_id = booking_response.json()["payment"]["id"]

    first_response = booking_client.post(
        f"/api/payments/{payment_id}/success",
        headers=user_headers
    )

    second_response = booking_client.post(
        f"/api/payments/{payment_id}/success",
        headers=user_headers
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 409


def test_razorpay_payment_verification_success(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, price=500.0)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 2},
        headers=user_headers
    )
    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_test_123"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_test_123",
                "razorpay_payment_id": "pay_test_123",
                "razorpay_signature": "valid_test_signature"
            },
            headers=user_headers
        )

    assert response.status_code == 200
    assert response.json()["payment_status"] == "success"
    assert response.json()["booking_status"] == "confirmed"


def test_razorpay_invalid_signature_rejected(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, price=500.0)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 1},
        headers=user_headers
    )
    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_invalid_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.side_effect = Exception(
            "Invalid signature"
        )

        response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_invalid_test",
                "razorpay_payment_id": "pay_invalid_test",
                "razorpay_signature": "invalid_signature"
            },
            headers=user_headers
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid payment signature"
def test_razorpay_verification_rejects_blank_fields(
    booking_client, user_headers
):
    response = booking_client.post(
        "/api/payments/verify",
        json={
            "razorpay_order_id": "   ",
            "razorpay_payment_id": "pay_test",
            "razorpay_signature": "signature_test"
        },
        headers=user_headers
    )

    assert response.status_code == 422
def test_razorpay_verification_rejects_blank_payment_id_and_signature(
    booking_client, user_headers
):
    payloads = [
        {
            "razorpay_order_id": "order_test",
            "razorpay_payment_id": "   ",
            "razorpay_signature": "signature_test"
        },
        {
            "razorpay_order_id": "order_test",
            "razorpay_payment_id": "pay_test",
            "razorpay_signature": "   "
        }
    ]

    for payload in payloads:
        response = booking_client.post(
            "/api/payments/verify",
            json=payload,
            headers=user_headers
        )

        assert response.status_code == 422

def test_razorpay_order_creation(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, price=500.0)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 2},
        headers=user_headers
    )
    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.order.create.return_value = {
            "id": "order_test_123",
            "amount": 100000,
            "currency": "INR"
        }

        with patch.dict("os.environ", {"RAZORPAY_KEY_ID": "rzp_test_fake"}):
            response = booking_client.post(
                f"/api/payments/{payment_id}/create-order",
                headers=user_headers
            )

    assert response.status_code == 200
    assert response.json()["order_id"] == "order_test_123"
    assert response.json()["amount"] == 100000

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    assert payment.razorpay_order_id == "order_test_123"
    db.close()


def test_razorpay_order_is_reused(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 1},
        headers=user_headers
    )
    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_existing_123"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        with patch.dict("os.environ", {"RAZORPAY_KEY_ID": "rzp_test_fake"}):
            response = booking_client.post(
                f"/api/payments/{payment_id}/create-order",
                headers=user_headers
            )

    assert response.status_code == 200
    assert response.json()["order_id"] == "order_existing_123"
    mock_client.assert_not_called()

def test_user_cannot_create_order_for_another_users_payment(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 1},
        headers=user_headers
    )
    payment_id = booking.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    other_user = models.User(
        email="other@example.com",
        hashed_password=hash_password("password123")
    )
    db.add(other_user)
    db.commit()
    db.refresh(other_user)
    other_token = create_access_token({"sub": str(other_user.id)})
    db.close()

    response = booking_client.post(
        f"/api/payments/{payment_id}/create-order",
        headers={"Authorization": f"Bearer {other_token}"}
    )

    assert response.status_code == 404


def test_order_creation_rejects_missing_payment(
    booking_client, user_headers
):
    response = booking_client.post(
        "/api/payments/9999/create-order",
        headers=user_headers
    )

    assert response.status_code == 404

def test_tickets_generated_after_payment(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, price=500.0)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 3},
        headers=user_headers
    )
    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_ticket_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_ticket_test",
                "razorpay_payment_id": "pay_ticket_test",
                "razorpay_signature": "valid_signature"
            },
            headers=user_headers
        )

    assert response.status_code == 200

    db = next(app.dependency_overrides[get_db]())
    tickets = db.query(models.Ticket).filter(
        models.Ticket.booking_id == booking_response.json()["id"]
    ).all()

    assert len(tickets) == 3
    assert all(ticket.is_used is False for ticket in tickets)
    assert all(ticket.qr_code_data for ticket in tickets)
    assert len(set(ticket.ticket_code for ticket in tickets)) == 3
    db.close()
def test_user_can_view_generated_tickets(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 2},
        headers=user_headers
    )
    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_view_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        verify_response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_view_test",
                "razorpay_payment_id": "pay_view_test",
                "razorpay_signature": "valid_signature"
            },
            headers=user_headers
        )

    assert verify_response.status_code == 200

    response = booking_client.get(
        "/api/tickets/my",
        headers=user_headers
    )

    assert response.status_code == 200
    assert len(response.json()) == 2
    assert all(ticket["is_used"] is False for ticket in response.json())

def test_admin_can_verify_ticket(
    booking_client, user_headers, admin_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 1},
        headers=user_headers
    )

    payment_id = booking.json()["payment"]["id"]
    booking_id = booking.json()["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_admin_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_admin_test",
                "razorpay_payment_id": "pay_admin_test",
                "razorpay_signature": "valid_signature"
            },
            headers=user_headers
        )

    assert response.status_code == 200

    db = next(app.dependency_overrides[get_db]())
    ticket = db.query(models.Ticket).filter(
        models.Ticket.booking_id == booking_id
    ).first()
    ticket_code = ticket.ticket_code
    db.close()

    response = booking_client.post(
        "/api/tickets/verify",
        json={"ticket_code": ticket_code},
        headers=admin_headers
    )

    assert response.status_code == 200
    assert response.json()["is_used"] is True


def test_duplicate_ticket_verification_rejected(
    booking_client, user_headers, admin_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 1},
        headers=user_headers
    )

    payment_id = booking.json()["payment"]["id"]
    booking_id = booking.json()["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()
    payment.razorpay_order_id = "order_duplicate_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_duplicate_test",
                "razorpay_payment_id": "pay_duplicate_test",
                "razorpay_signature": "valid_signature"
            },
            headers=user_headers
        )

    db = next(app.dependency_overrides[get_db]())
    ticket = db.query(models.Ticket).filter(
        models.Ticket.booking_id == booking_id
    ).first()
    ticket_code = ticket.ticket_code
    db.close()

    first = booking_client.post(
        "/api/tickets/verify",
        json={"ticket_code": ticket_code},
        headers=admin_headers
    )

    second = booking_client.post(
        "/api/tickets/verify",
        json={"ticket_code": ticket_code},
        headers=admin_headers
    )

    assert first.status_code == 200
    assert second.status_code == 409


def test_normal_user_cannot_verify_ticket(
    booking_client, user_headers
):
    response = booking_client.post(
        "/api/tickets/verify",
        json={"ticket_code": "fake_ticket_code"},
        headers=user_headers
    )

    assert response.status_code == 403

def test_user_cannot_cancel_paid_booking(booking_client, user_headers):
    db = next(app.dependency_overrides[get_db]())

    event = models.Event(
        event_code=f"TEST-{uuid.uuid4().hex[:8].upper()}",
        category="conference",
        title="Paid Conference",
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

    booking_response = booking_client.post(
        "/api/bookings",
        headers=user_headers,
        json={"event_id": event_id, "quantity": 2}
    )

    assert booking_response.status_code == 201
    booking_id = booking_response.json()["id"]

    db = next(app.dependency_overrides[get_db]())

    payment = db.query(models.Payment).filter(
        models.Payment.booking_id == booking_id
    ).first()

    payment.status = "success"
    db.commit()
    db.close()

    response = booking_client.delete(
        f"/api/bookings/{booking_id}",
        headers=user_headers
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Booking is already paid. Refund processing is required."
    )



def test_user_cannot_view_another_users_tickets(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())

    event_id = create_test_event(db)

    second_user = models.User(
        email="second_ticket_user@example.com",
        hashed_password=hash_password("password123"),
        is_admin=False
    )

    db.add(second_user)
    db.commit()
    db.refresh(second_user)

    second_token = create_access_token(
        {"sub": str(second_user.id)}
    )
    second_headers = {
        "Authorization": f"Bearer {second_token}"
    }

    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 2},
        headers=user_headers
    )

    assert booking_response.status_code == 201

    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())

    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()

    payment.razorpay_order_id = "order_security_test"
    db.commit()
    db.close()

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        verify_response = booking_client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_security_test",
                "razorpay_payment_id": "pay_security_test",
                "razorpay_signature": "valid_signature"
            },
            headers=user_headers
        )

    assert verify_response.status_code == 200

    response = booking_client.get(
        "/api/tickets/my",
        headers=second_headers
    )

    assert response.status_code == 200
    assert response.json() == []

def test_ticket_email_pending_without_smtp_credentials(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)

    result = send_ticket_email(
        "test@example.com",
        1,
        [{"ticket_code": "TEST123", "qr_code_data": ""}]
    )

    assert result == "pending"


def test_ticket_email_sent_successfully(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "test@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "test-password")

    with patch("app.main.smtplib.SMTP") as mock_smtp:
        mock_server = mock_smtp.return_value.__enter__

        result = send_ticket_email(
            "customer@example.com",
            1,
            [{"ticket_code": "TEST123", "qr_code_data": ""}]
        )

    assert result == "sent"
    mock_server.return_value.send_message.assert_called_once()


def test_ticket_email_failed_on_smtp_error(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "test@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "test-password")

    with patch("app.main.smtplib.SMTP") as mock_smtp:
        mock_smtp.side_effect = Exception("SMTP connection failed")

        result = send_ticket_email(
            "customer@example.com",
            1,
            [{"ticket_code": "TEST123", "qr_code_data": ""}]
        )

    assert result == "failed"

def test_payment_success_simulation_blocked_in_production(
    booking_client, user_headers, monkeypatch
):
    monkeypatch.setenv("APP_ENV", "production")

    response = booking_client.post(
        "/api/payments/999/success",
        headers=user_headers
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Payment simulation is disabled in production"
    )


def test_payment_failure_simulation_blocked_in_production(
    booking_client, user_headers, monkeypatch
):
    monkeypatch.setenv("APP_ENV", "production")

    response = booking_client.post(
        "/api/payments/999/failure",
        headers=user_headers
    )

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Payment simulation is disabled in production"
    )

def test_duplicate_payment_verification_does_not_generate_tickets(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db)
    db.close()

    booking_response = booking_client.post(
        "/api/bookings",
        json={"event_id": event_id, "quantity": 2},
        headers=user_headers
    )

    assert booking_response.status_code == 201

    booking_id = booking_response.json()["id"]
    payment_id = booking_response.json()["payment"]["id"]

    db = next(app.dependency_overrides[get_db]())
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()

    payment.razorpay_order_id = "order_double_verify"
    db.commit()
    db.close()

    payload = {
        "razorpay_order_id": "order_double_verify",
        "razorpay_payment_id": "pay_double_verify",
        "razorpay_signature": "valid_signature"
    }

    with patch("app.main.get_razorpay_client") as mock_client:
        mock_client.return_value.utility.verify_payment_signature.return_value = None

        first_response = booking_client.post(
            "/api/payments/verify",
            json=payload,
            headers=user_headers
        )

        second_response = booking_client.post(
            "/api/payments/verify",
            json=payload,
            headers=user_headers
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 409

    db = next(app.dependency_overrides[get_db]())
    tickets = db.query(models.Ticket).filter(
        models.Ticket.booking_id == booking_id
    ).all()

    assert len(tickets) == 2
    db.close()

def test_upcoming_events_excludes_past_events(booking_client):
    db = next(app.dependency_overrides[get_db]())

    future_id = create_test_event(db)

    past_event = models.Event(
        event_code=f"PAST-{uuid.uuid4().hex[:8].upper()}",
        title="Past Conference",
        description="Already completed",
        venue="Mangalore",
        category="conference",
        event_date=datetime.now() - timedelta(days=5),
        total_seats=50,
        available_seats=50,
        ticket_price=300
    )
    db.add(past_event)
    db.commit()
    past_id = past_event.id
    db.close()

    response = booking_client.get("/api/events/upcoming")

    assert response.status_code == 200
    event_ids = [event["id"] for event in response.json()]
    assert future_id in event_ids
    assert past_id not in event_ids


def test_assignment_booking_route_and_booking_history(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, price=250, seats=10)
    db.close()

    response = booking_client.post(
        f"/api/events/{event_id}/book",
        headers=user_headers,
        json={"tickets": 2}
    )

    assert response.status_code == 201
    assert response.json()["quantity"] == 2
    assert response.json()["total_price"] == 500

    history = booking_client.get(
        "/api/bookings/me",
        headers=user_headers
    )

    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["total_price"] == 500


def test_assignment_cancel_route_restores_seats(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, seats=10)
    db.close()

    booking = booking_client.post(
        f"/api/events/{event_id}/book",
        headers=user_headers,
        json={"tickets": 2}
    )
    assert booking.status_code == 201

    booking_id = booking.json()["id"]

    response = booking_client.post(
        f"/api/bookings/{booking_id}/cancel",
        headers=user_headers
    )

    assert response.status_code == 200

    db = next(app.dependency_overrides[get_db]())
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert event.available_seats == 10
    db.close()


def test_cannot_book_past_event_and_seats_remain_unchanged(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, seats=10)

    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()
    event.event_date = datetime.now() - timedelta(days=1)
    db.commit()
    db.close()

    response = booking_client.post(
        f"/api/events/{event_id}/book",
        headers=user_headers,
        json={"tickets": 2}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Cannot book tickets for past events"

    db = next(app.dependency_overrides[get_db]())
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    assert event.available_seats == 10
    db.close()


def test_cannot_cancel_booking_after_event_starts(
    booking_client, user_headers
):
    db = next(app.dependency_overrides[get_db]())
    event_id = create_test_event(db, seats=10)
    db.close()

    booking_response = booking_client.post(
        f"/api/events/{event_id}/book",
        headers=user_headers,
        json={"tickets": 2}
    )

    assert booking_response.status_code == 201
    booking_id = booking_response.json()["id"]

    db = next(app.dependency_overrides[get_db]())
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()
    event.event_date = datetime.now() - timedelta(hours=1)
    db.commit()
    db.close()

    response = booking_client.post(
        f"/api/bookings/{booking_id}/cancel",
        headers=user_headers
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Cannot cancel booking after the event has started"
    )

    db = next(app.dependency_overrides[get_db]())
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()
    booking = db.query(models.Booking).filter(
        models.Booking.id == booking_id
    ).first()

    assert event.available_seats == 8
    assert booking.status == "pending"
    db.close()
