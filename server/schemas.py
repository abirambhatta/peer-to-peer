"""Pydantic schemas for request/response validation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Authentication ──

class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=4, max_length=128)


class UserLogin(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str


class UserResponse(BaseModel):
    id: str
    username: str
    created_at: datetime

    class Config:
        from_attributes = True


# ── Worlds ──

class WorldCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    world_guid: str = Field(default="", max_length=100)


class WorldUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    world_guid: Optional[str] = Field(None, max_length=100)


class WorldMemberAdd(BaseModel):
    username: str


class WorldMemberResponse(BaseModel):
    id: str
    user_id: str
    username: str
    role: str
    joined_at: datetime

    class Config:
        from_attributes = True


class WorldResponse(BaseModel):
    id: str
    name: str
    description: str
    world_guid: str
    created_by: str
    created_at: datetime
    member_count: int = 0
    is_locked: bool = False
    current_host: Optional[str] = None
    latest_version: Optional[int] = None
    last_sync: Optional[datetime] = None

    class Config:
        from_attributes = True


# ── Host Lock ──

class LockStatusResponse(BaseModel):
    is_locked: bool
    world_id: str
    host_user_id: Optional[str] = None
    host_username: Optional[str] = None
    acquired_at: Optional[datetime] = None
    heartbeat_at: Optional[datetime] = None


class LockAcquireResponse(BaseModel):
    success: bool
    message: str
    lock: Optional[LockStatusResponse] = None


# ── Save Versions ──

class SaveVersionResponse(BaseModel):
    id: str
    world_id: str
    uploaded_by: str
    uploaded_by_username: str
    version: int
    file_hash: str
    size_bytes: int
    is_latest: bool
    created_at: datetime

    class Config:
        from_attributes = True


class UploadResponse(BaseModel):
    success: bool
    message: str
    version: Optional[int] = None
    file_hash: Optional[str] = None


# ── WebSocket ──

class WSMessage(BaseModel):
    event: str
    world_id: str
    data: dict = {}
