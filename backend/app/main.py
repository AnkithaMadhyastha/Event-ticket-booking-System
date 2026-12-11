from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class RegisterRequest(BaseModel):
    email: str
    password: str


@app.post("/api/auth/register", status_code=201)
def register(request: RegisterRequest):
    return {"email": request.email}