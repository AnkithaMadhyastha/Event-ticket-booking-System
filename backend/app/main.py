
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session
import os
from dotenv import load_dotenv
load_dotenv()
from datetime import datetime, timezone
from pydantic import Field
from app.dependencies import get_current_admin
from app.models import Booking
import razorpay
import qrcode
import io
import base64
import uuid
import smtplib

from email.message import EmailMessage
from fastapi import BackgroundTasks
from app.database import engine, Base, get_db
from app import models
from app.models import Event
from app.dependencies import get_current_user
from app.security import (
    hash_password,
    verify_password,
    create_access_token
)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https://.*-5173\.app\.github\.dev",
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_razorpay_client():
    key_id = os.getenv("RAZORPAY_KEY_ID")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET")

    if not key_id or not key_secret:
        raise HTTPException(
            status_code=503,
            detail="Razorpay credentials are not configured"
        )

    return razorpay.Client(auth=(key_id, key_secret))

Base.metadata.create_all(bind=engine)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class EventCreate(BaseModel):
    event_code: str = Field(min_length=3)
    title: str = Field(min_length=3)
    description: str | None = None
    venue: str = Field(min_length=2)
    category: str = Field(min_length=2)
    event_date: datetime
    total_seats: int = Field(gt=0)
    ticket_price: float = Field(default=0.0, ge=0)


class EventUpdate(BaseModel):
    event_code: str | None = Field(default=None, min_length=3)
    title: str | None = Field(default=None, min_length=3)
    description: str | None = None
    venue: str | None = Field(default=None, min_length=2)
    category: str | None = Field(default=None, min_length=2)
    event_date: datetime | None = None
    total_seats: int | None = Field(default=None, gt=0)
    ticket_price: float | None = Field(default=None, ge=0)

class PaymentVerification(BaseModel):
    razorpay_order_id: str = Field(min_length=1)
    razorpay_payment_id: str = Field(min_length=1)
    razorpay_signature: str = Field(min_length=1)

    @field_validator(
        "razorpay_order_id",
        "razorpay_payment_id",
        "razorpay_signature"
    )
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Payment fields cannot be blank")
        return value

class AddSeatsRequest(BaseModel):
    seats: int = Field(gt=0)

@app.post("/api/auth/register", status_code=201)
def register(request: RegisterRequest, db: Session = Depends(get_db)):

    existing_user = db.query(models.User).filter(
        models.User.email == request.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    new_user = models.User(
        email=request.email,
        hashed_password=hash_password(request.password)
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "id": new_user.id,
        "email": new_user.email,
        "is_admin": new_user.is_admin
    }
@app.post("/api/auth/login")
def login(request: LoginRequest, db: Session = Depends(get_db)):

    user = db.query(models.User).filter(
        models.User.email == request.email
    ).first()

    if not user or not verify_password(
        request.password, user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    access_token = create_access_token(
        {"sub": str(user.id), "is_admin": user.is_admin}
    )

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }
@app.get("/api/auth/me")
def get_my_profile(
    current_user: models.User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "is_admin": current_user.is_admin
    }

@app.get("/api/events")
def get_events(
    include_past: bool = False,
    db: Session = Depends(get_db)
):
    query = db.query(models.Event)

    if not include_past:
        query = query.filter(models.Event.event_date >= datetime.now())

    events = query.order_by(models.Event.event_date.asc()).all()

    return [
        {
            "id": event.id,
            "event_code": event.event_code,
            "title": event.title,
            "description": event.description,
            "venue": event.venue,
            "category": event.category,
            "event_date": event.event_date,
            "total_seats": event.total_seats,
            "available_seats": event.available_seats,
            "ticket_price": event.ticket_price
        }
        for event in events
    ]
@app.get("/api/events/search")
def search_events(
    name: str | None = None,
    venue: str | None = None,
    category: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    db: Session = Depends(get_db)
):
    query = db.query(models.Event)

    if name:
        query = query.filter(
            models.Event.title.ilike(f"%{name}%")
        )

    if venue:
        query = query.filter(
            models.Event.venue.ilike(f"%{venue}%")
        )

    if category:
        query = query.filter(
            models.Event.category.ilike(f"%{category}%")
        )

    if min_price is not None:
        query = query.filter(
            models.Event.ticket_price >= min_price
        )

    if max_price is not None:
        query = query.filter(
            models.Event.ticket_price <= max_price
        )

    if start_date:
        query = query.filter(
            models.Event.event_date >= start_date
        )

    if end_date:
        query = query.filter(
            models.Event.event_date <= end_date
        )

    events = query.all()

    return [
        {
            "id": event.id,
            "event_code": event.event_code,
            "title": event.title,
            "description": event.description,
            "venue": event.venue,
            "category": event.category,
            "event_date": event.event_date,
            "total_seats": event.total_seats,
            "available_seats": event.available_seats,
            "ticket_price": event.ticket_price
        }
        for event in events
    ]
@app.get("/api/events/upcoming")
def get_upcoming_events(db: Session = Depends(get_db)):
    events = db.query(models.Event).filter(
        models.Event.event_date >= datetime.now()
    ).order_by(models.Event.event_date.asc()).all()

    return [
        {
            "id": event.id,
            "event_code": event.event_code,
            "title": event.title,
            "description": event.description,
            "venue": event.venue,
            "category": event.category,
            "event_date": event.event_date,
            "total_seats": event.total_seats,
            "available_seats": event.available_seats,
            "ticket_price": event.ticket_price
        }
        for event in events
    ]

@app.get("/api/events/{event_id}")
def get_event(
    event_id: int,
    db: Session = Depends(get_db)
):
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )

    return {
        "id": event.id,
        "event_code": event.event_code,
        "title": event.title,
        "description": event.description,
        "venue": event.venue,
        "category": event.category,
        "event_date": event.event_date,
        "total_seats": event.total_seats,
        "available_seats": event.available_seats,
        "ticket_price": event.ticket_price
    }

@app.put("/api/events/{event_id}")
def update_event(
    event_id: int,
    event_data: EventUpdate,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )

    update_data = event_data.model_dump(exclude_unset=True)

    # Check whether the new event code belongs to another event.
    if "event_code" in update_data:
        existing_event = db.query(models.Event).filter(
            models.Event.event_code == update_data["event_code"],
            models.Event.id != event_id
        ).first()

        if existing_event:
            raise HTTPException(
                status_code=409,
                detail="Event code already exists"
            )

    # Preserve the number of seats already booked.
    if "total_seats" in update_data:
        booked_seats = event.total_seats - event.available_seats

        if update_data["total_seats"] < booked_seats:
            raise HTTPException(
                status_code=400,
                detail="Total seats cannot be less than already booked seats"
            )

        event.available_seats = update_data["total_seats"] - booked_seats

    for field, value in update_data.items():
        if field != "total_seats":
            setattr(event, field, value)

    db.commit()
    db.refresh(event)

    return {
        "id": event.id,
        "event_code": event.event_code,
        "title": event.title,
        "description": event.description,
        "venue": event.venue,
        "category": event.category,
        "event_date": event.event_date,
        "total_seats": event.total_seats,
        "available_seats": event.available_seats,
        "ticket_price": event.ticket_price
    }

@app.post("/api/events/{event_id}/add-seats")
def add_event_seats(
    event_id: int,
    request: AddSeatsRequest,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )

    event.total_seats += request.seats
    event.available_seats += request.seats

    db.commit()
    db.refresh(event)

    return {
        "message": "Seats added successfully",
        "event_id": event.id,
        "total_seats": event.total_seats,
        "available_seats": event.available_seats
    }

@app.delete("/api/events/{event_id}")
def delete_event(
    event_id: int,
    db: Session = Depends(get_db),
    current_admin=Depends(get_current_admin)
):
    event = db.query(models.Event).filter(
        models.Event.id == event_id
    ).first()

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )

    db.delete(event)
    db.commit()

    return {
        "message": "Event deleted successfully"
    }

@app.post("/api/events", status_code=201)
def create_event(
    request: EventCreate,
    db: Session = Depends(get_db),
    current_admin: models.User = Depends(get_current_admin)
):
    # Check whether the event code already exists.
    existing_event = db.query(models.Event).filter(
        models.Event.event_code == request.event_code
    ).first()

    if existing_event:
        raise HTTPException(
            status_code=409,
            detail="Event code already exists"
        )

    new_event = models.Event(
        event_code=request.event_code,
        title=request.title,
        description=request.description,
        venue=request.venue,
        category=request.category,
        event_date=request.event_date,
        total_seats=request.total_seats,
        available_seats=request.total_seats,
        ticket_price=request.ticket_price
    )

    db.add(new_event)
    db.commit()
    db.refresh(new_event)

    return {
        "id": new_event.id,
        "event_code": new_event.event_code,
        "title": new_event.title,
        "description": new_event.description,
        "venue": new_event.venue,
        "category": new_event.category,
        "event_date": new_event.event_date,
        "total_seats": new_event.total_seats,
        "available_seats": new_event.available_seats,
        "ticket_price": new_event.ticket_price
    }

class BookingCreate(BaseModel):
    event_id: int
    quantity: int = Field(gt=0)

class EventBookingCreate(BaseModel):
    tickets: int = Field(gt=0)

@app.post("/api/events/{event_id}/book", status_code=201)
def book_event(
    event_id: int,
    booking_data: EventBookingCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return create_booking(
        BookingCreate(
            event_id=event_id,
            quantity=booking_data.tickets
        ),
        current_user,
        db
    )

@app.post("/api/bookings", status_code=201)
def create_booking(
    booking_data: BookingCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Check whether the event exists.
    event = db.query(models.Event).filter(
        models.Event.id == booking_data.event_id
    ).first()

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )
    if event.event_date <= datetime.now():
        raise HTTPException(
            status_code=400,
            detail="Cannot book tickets for past events"
        )

    # Prevent duplicate pending or confirmed bookings.
    existing_booking = db.query(models.Booking).filter(
        models.Booking.user_id == current_user.id,
        models.Booking.event_id == booking_data.event_id,
        models.Booking.status.in_(["pending", "confirmed"])
    ).first()

    if existing_booking:
        raise HTTPException(
            status_code=409,
            detail="You already have an active booking for this event"
        )

    # Reserve seats.
    updated = db.query(models.Event).filter(
        models.Event.id == booking_data.event_id,
        models.Event.available_seats >= booking_data.quantity
    ).update(
        {
            models.Event.available_seats:
                models.Event.available_seats - booking_data.quantity
        },
        synchronize_session=False
    )

    if updated == 0:
        raise HTTPException(
            status_code=409,
            detail="Not enough seats available"
        )

    # Calculate total payment amount.
    amount = round(event.ticket_price * booking_data.quantity, 2)

    # Create pending booking.
    booking = models.Booking(
        user_id=current_user.id,
        event_id=booking_data.event_id,
        quantity=booking_data.quantity,
        total_price=amount,
        status="pending"
    )

    try:
        db.add(booking)
        db.flush()

        # Create pending payment linked to the booking.
        payment = models.Payment(
            booking_id=booking.id,
            amount=amount,
            status="pending"
        )

        db.add(payment)
        db.commit()

        db.refresh(booking)
        db.refresh(payment)

    except Exception:
        db.rollback()
        raise

    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "event_id": booking.event_id,
        "quantity": booking.quantity,
        "status": booking.status,

        "created_at": booking.created_at,
        "total_price": booking.total_price,
        "payment": {
            "id": payment.id,
            "amount": payment.amount,
            "status": payment.status
        }
    }

@app.get("/api/bookings/my")
@app.get("/api/bookings/me")
def get_my_bookings(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    bookings = db.query(models.Booking).filter(
        models.Booking.user_id == current_user.id
    ).all()

    return [
        {
            "id": booking.id,
            "user_id": booking.user_id,
            "event_id": booking.event_id,
            "quantity": booking.quantity,
            "status": booking.status,
            "created_at": booking.created_at,
            "total_price": booking.total_price,
            "payment_id": (
                db.query(models.Payment.id)
                .filter(models.Payment.booking_id == booking.id)
                .scalar()
            ),
            "payment_status": (
                db.query(models.Payment.status)
                .filter(models.Payment.booking_id == booking.id)
                .scalar()
            )
        }
        for booking in bookings
    ]



@app.delete("/api/bookings/{booking_id}")
@app.post("/api/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    booking = db.query(models.Booking).filter(
        models.Booking.id == booking_id,
        models.Booking.user_id == current_user.id
    ).first()

    if not booking:
        raise HTTPException(
            status_code=404,
            detail="Booking not found"
        )
    event = db.query(models.Event).filter(
        models.Event.id == booking.event_id
    ).first()

    if event and event.event_date <= datetime.now():
        raise HTTPException(
            status_code=409,
            detail="Cannot cancel booking after the event has started"
        )
    if booking.status == "cancelled":
        raise HTTPException(
            status_code=409,
            detail="Booking is already cancelled"
        )

    payment = db.query(models.Payment).filter(
        models.Payment.booking_id == booking.id
    ).first()

    # Do not cancel a paid booking until a refund workflow exists.
    if payment and payment.status == "success":
        raise HTTPException(
            status_code=409,
            detail="Booking is already paid. Refund processing is required."
        )

    try:
        booking.status = "cancelled"

        if payment:
            payment.status = "cancelled"

        db.query(models.Event).filter(
            models.Event.id == booking.event_id
        ).update(
            {
                models.Event.available_seats:
                    models.Event.available_seats + booking.quantity
            },
            synchronize_session=False
        )

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {"message": "Booking cancelled successfully"}

@app.post("/api/payments/{payment_id}/success")
def payment_success(
    payment_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if os.getenv("APP_ENV", "development") == "production":
        raise HTTPException(
            status_code=403,
            detail="Payment simulation is disabled in production"
        )
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    booking = db.query(models.Booking).filter(
        models.Booking.id == payment.booking_id,
        models.Booking.user_id == current_user.id
    ).first()



    if not booking:
        raise HTTPException(
            status_code=404,
            detail="Booking not found"
        )

    if payment.status != "pending" or booking.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Payment is not pending"
        )

    try:
        payment.status = "success"
        payment.payment_method = "simulation"
        booking.status = "confirmed"

        db.commit()
        db.refresh(payment)
        db.refresh(booking)

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Payment successful",
        "payment_id": payment.id,
        "payment_status": payment.status,
        "booking_id": booking.id,
        "booking_status": booking.status
    }

@app.post("/api/payments/{payment_id}/failure")
def payment_failure(
    payment_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if os.getenv("APP_ENV", "development") == "production":
        raise HTTPException(
            status_code=403,
            detail="Payment simulation is disabled in production"
        )
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    booking = db.query(models.Booking).filter(
        models.Booking.id == payment.booking_id,
        models.Booking.user_id == current_user.id
    ).first()

    if not booking:
        raise HTTPException(
            status_code=404,
            detail="Booking not found"
        )

    if payment.status != "pending" or booking.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Payment is not pending"
        )

    try:
        payment.status = "failed"
        booking.status = "failed"

        db.query(models.Event).filter(
            models.Event.id == booking.event_id
        ).update(
            {
                models.Event.available_seats:
                    models.Event.available_seats + booking.quantity
            },
            synchronize_session=False
        )

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Payment failed",
        "payment_id": payment.id,
        "payment_status": payment.status,
        "booking_id": booking.id,
        "booking_status": booking.status
    }

@app.post("/api/payments/{payment_id}/create-order")
def create_razorpay_order(
    payment_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).first()

    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    booking = db.query(models.Booking).filter(
        models.Booking.id == payment.booking_id
    ).first()

    if not booking or booking.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Payment not found")

    if payment.status != "pending" or booking.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Payment or booking is no longer pending"
        )

    key_id = os.getenv("RAZORPAY_KEY_ID")

    # Reuse an existing order if one was already created.
    if payment.razorpay_order_id:
        return {
            "payment_id": payment.id,
            "order_id": payment.razorpay_order_id,
            "amount": int(round(payment.amount * 100)),
            "currency": "INR",
            "key_id": key_id
        }

    try:
        client = get_razorpay_client()

        order = client.order.create({
            "amount": int(round(payment.amount * 100)),
            "currency": "INR",
            "receipt": f"booking-{booking.id}-payment-{payment.id}"
        })

        payment.razorpay_order_id = order["id"]
        db.commit()

        return {
            "payment_id": payment.id,
            "order_id": order["id"],
            "amount": order["amount"],
            "currency": order["currency"],
            "key_id": key_id
        }

    except HTTPException:
        raise

    except Exception as e:
        db.rollback()
        print("RAZORPAY ORDER ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Failed to create Razorpay order"
        )
def generate_ticket_qr(ticket_code: str) -> str:
    qr = qrcode.make(ticket_code)

    buffer = io.BytesIO()
    qr.save(buffer, format="PNG")

    return base64.b64encode(buffer.getvalue()).decode("utf-8")


def send_ticket_email(
    recipient: str,
    booking_id: int,
    tickets: list
):
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")

    if not all([smtp_host, smtp_user, smtp_password]):
        print(
            f"Ticket email pending for {recipient}: "
            "SMTP settings are not configured."
        )
        return "pending"

    try:
        message = EmailMessage()
        message["Subject"] = f"Your Event Tickets - Booking #{booking_id}"
        message["From"] = smtp_user
        message["To"] = recipient

        message.set_content(
            f"""Hello!

Your payment was successful.

Booking ID: {booking_id}
Number of tickets: {len(tickets)}

Your ticket codes are:
{chr(10).join(ticket['ticket_code'] for ticket in tickets)}

Please present your QR codes at the event entrance.

Thank you for booking with us!
"""
        )

        for index, ticket in enumerate(tickets, start=1):
            qr_image = base64.b64decode(ticket["qr_code_data"])

            message.add_attachment(
                qr_image,
                maintype="image",
                subtype="png",
                filename=f"ticket_{index}.png"
            )

        with smtplib.SMTP(
            smtp_host, smtp_port, timeout=10
        ) as server:
            server.starttls()
            server.login(smtp_user, smtp_password)
            server.send_message(message)

        print(f"Ticket email sent successfully to {recipient}")
        return "sent"

    except Exception as e:
        print(f"Ticket email failed for {recipient}: {e}")
        return "failed"


class TicketVerification(BaseModel):
    ticket_code: str
@app.post("/api/payments/verify")
def verify_razorpay_payment(
    payment_data: PaymentVerification,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    payment = db.query(models.Payment).filter(
        models.Payment.razorpay_order_id == payment_data.razorpay_order_id
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment order not found"
        )

    booking = db.query(models.Booking).filter(
        models.Booking.id == payment.booking_id
    ).first()

    if not booking or booking.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    if payment.status != "pending" or booking.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Payment or booking is no longer pending"
        )

    try:
        client = get_razorpay_client()

        client.utility.verify_payment_signature({
            "razorpay_order_id": payment_data.razorpay_order_id,
            "razorpay_payment_id": payment_data.razorpay_payment_id,
            "razorpay_signature": payment_data.razorpay_signature
        })

    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Invalid payment signature"
        )

    payment.status = "success"
    payment.payment_method = "razorpay"
    payment.transaction_id = payment_data.razorpay_payment_id

    booking.status = "confirmed"

    # Generate one digital ticket for each booked seat
    for _ in range(booking.quantity):
        ticket_code = uuid.uuid4().hex

        ticket = models.Ticket(
            booking_id=booking.id,
            ticket_code=ticket_code,
            qr_code_data=generate_ticket_qr(ticket_code),
            is_used=False
        )

        db.add(ticket)

    db.commit()
    db.refresh(payment)
    db.refresh(booking)

    tickets = db.query(models.Ticket).filter(
        models.Ticket.booking_id == booking.id
    ).all()

    ticket_data = [
        {
            "ticket_code": ticket.ticket_code,
            "qr_code_data": ticket.qr_code_data
        }
        for ticket in tickets
    ]

    background_tasks.add_task(
        send_ticket_email,
        current_user.email,
        booking.id,
        ticket_data
    )

    return {
        "message": "Payment verified successfully",
        "payment_id": payment.id,
        "payment_status": payment.status,
        "booking_id": booking.id,
        "booking_status": booking.status
    }

@app.get("/api/tickets/my")
def get_my_tickets(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    tickets = (
        db.query(models.Ticket)
        .join(models.Booking)
        .filter(models.Booking.user_id == current_user.id)
        .all()
    )

    return [
        {
            "ticket_id": ticket.id,
            "booking_id": ticket.booking_id,
            "ticket_code": ticket.ticket_code,
            "qr_code_data": ticket.qr_code_data,
            "is_used": ticket.is_used,
            "used_at": ticket.used_at,
            "created_at": ticket.created_at
        }
        for ticket in tickets
    ]
@app.post("/api/tickets/verify")
def verify_ticket(
    ticket_data: TicketVerification,
    current_admin: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    ticket = db.query(models.Ticket).filter(
        models.Ticket.ticket_code == ticket_data.ticket_code
    ).first()

    if not ticket:
        raise HTTPException(
            status_code=404,
            detail="Ticket not found"
        )

    if ticket.is_used:
        raise HTTPException(
            status_code=409,
            detail="Ticket has already been used"
        )

    booking = db.query(models.Booking).filter(
        models.Booking.id == ticket.booking_id,
        models.Booking.status == "confirmed"
    ).first()

    if not booking:
        raise HTTPException(
            status_code=400,
            detail="Booking is not confirmed"
        )

    payment = db.query(models.Payment).filter(
        models.Payment.booking_id == booking.id,
        models.Payment.status == "success"
    ).first()

    if not payment:
        raise HTTPException(
            status_code=400,
            detail="Payment is not successful"
        )

    updated = db.query(models.Ticket).filter(
        models.Ticket.id == ticket.id,
        models.Ticket.is_used == False
    ).update({
        "is_used": True,
        "used_at": datetime.now(timezone.utc).replace(tzinfo=None)
    })

    if updated == 0:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ticket has already been used"
        )

    db.commit()

    return {
        "message": "Ticket verified successfully",
        "ticket_code": ticket.ticket_code,
        "booking_id": booking.id,
        "is_used": True
    }