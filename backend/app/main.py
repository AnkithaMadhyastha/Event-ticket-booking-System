
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from datetime import datetime
from pydantic import Field
from app.dependencies import get_current_admin
from app.models import Booking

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

Base.metadata.create_all(bind=engine)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class EventCreate(BaseModel):
    title: str = Field(min_length=3)
    description: str | None = None
    venue: str = Field(min_length=2)
    event_date: datetime
    total_seats: int = Field(gt=0)
    ticket_price: float = Field(default=0.0, ge=0)

class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3)
    description: str | None = None
    venue: str | None = Field(default=None, min_length=2)
    event_date: datetime | None = None
    total_seats: int | None = Field(default=None, gt=0)
    ticket_price: float | None = Field(default=None, ge=0)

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
def get_events(db: Session = Depends(get_db)):
    events = db.query(models.Event).all()

    return [
        {
            "id": event.id,
            "title": event.title,
            "description": event.description,
            "venue": event.venue,
            "event_date": event.event_date,
            "total_seats": event.total_seats,
            "available_seats": event.available_seats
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
        "title": event.title,
        "description": event.description,
        "venue": event.venue,
        "event_date": event.event_date,
        "total_seats": event.total_seats,
        "available_seats": event.available_seats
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
        "title": event.title,
        "description": event.description,
        "venue": event.venue,
        "event_date": event.event_date,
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
    new_event = models.Event(
        title=request.title,
        description=request.description,
        venue=request.venue,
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
        "title": new_event.title,
        "description": new_event.description,
        "venue": new_event.venue,
        "event_date": new_event.event_date,
        "total_seats": new_event.total_seats,
        "available_seats": new_event.available_seats
    }

class BookingCreate(BaseModel):
    event_id: int
    quantity: int = Field(gt=0)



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

    # Prevent duplicate active bookings.
    existing_booking = db.query(models.Booking).filter(
        models.Booking.user_id == current_user.id,
        models.Booking.event_id == booking_data.event_id,
        models.Booking.status == "confirmed"
    ).first()

    if existing_booking:
        raise HTTPException(
            status_code=409,
            detail="You already have an active booking for this event"
        )

    if not event:
        raise HTTPException(
            status_code=404,
            detail="Event not found"
        )

    # Atomically reserve seats only if enough are available.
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

    # Create the booking.
    booking = models.Booking(
        user_id=current_user.id,
        event_id=booking_data.event_id,
        quantity=booking_data.quantity,
        status="confirmed"
    )

    try:
        db.add(booking)
        db.commit()
        db.refresh(booking)
    except Exception:
        db.rollback()
        raise

    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "event_id": booking.event_id,
        "quantity": booking.quantity,
        "status": booking.status,
        "created_at": booking.created_at
    }

@app.get("/api/bookings/my")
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
            "created_at": booking.created_at
        }
        for booking in bookings
    ]


@app.delete("/api/bookings/{booking_id}")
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

    if booking.status == "cancelled":
        raise HTTPException(
            status_code=409,
            detail="Booking is already cancelled"
        )

    try:
        booking.status = "cancelled"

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
