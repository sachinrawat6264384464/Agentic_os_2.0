"""Authentication & RBAC endpoints (Argon2id + JWT)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user_claims,
    hash_password,
    verify_password,
)
from app.db.models import User
from app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=8)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


@router.get("/status")
def auth_status(db: Session = Depends(get_db)) -> dict[str, bool]:
    """Return whether initial Owner account has been created in PostgreSQL."""
    return {"owner_registered": db.query(User).count() > 0}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: AuthRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    """Single-owner registration (first account gets 'owner' role; subsequent require admin)."""
    if db.query(User).filter_by(email=body.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    is_first = db.query(User).count() == 0
    if not is_first:
        raise HTTPException(status_code=403, detail="Public signup disabled after owner setup")
    user = User(email=body.email, password_hash=hash_password(body.password), role="owner")
    db.add(user)
    db.commit()
    return {"id": str(user.id), "email": user.email, "role": user.role}


@router.post("/login")
def login(body: AuthRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    user = db.query(User).filter_by(email=body.email, is_active=True).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {
        "access_token": create_access_token(user.id, user.role),
        "refresh_token": create_refresh_token(user.id, user.role),
        "token_type": "bearer",
        "role": user.role,
    }


@router.post("/refresh")
def refresh_token(body: RefreshRequest) -> dict[str, str]:
    claims = decode_token(body.refresh_token)
    if claims.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Refresh token required")
    from uuid import UUID

    uid = UUID(str(claims["sub"]))
    role = str(claims["role"])
    return {"access_token": create_access_token(uid, role), "token_type": "bearer", "role": role}


@router.get("/me")
def me(claims: dict[str, object] = Depends(get_current_user_claims)) -> dict[str, object]:
    return {"user_id": claims["sub"], "role": claims["role"]}
