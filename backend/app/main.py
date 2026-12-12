
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from datetime import datetime
from pydantic import Field
from app.dependencies import get_current_admin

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
        available_seats=request.total_seats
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