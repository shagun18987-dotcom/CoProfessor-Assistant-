from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from coprof.db import get_db
from coprof.models import User
from coprof.schemas import Login, Register
from coprof.security import current_user, hash_password, make_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _out(u: User) -> dict:
    return {"token": make_token(u.id), "user": {"id": u.id, "email": u.email, "name": u.name}}


@router.post("/register", status_code=201)
def register(body: Register, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    u = User(email=body.email.lower(), name=body.name or body.email.split("@")[0], password_hash=hash_password(body.password))
    db.add(u)
    db.commit()
    return _out(u)


@router.post("/login")
def login(body: Login, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return _out(u)


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "name": user.name}
