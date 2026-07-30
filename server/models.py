"""SQLAlchemy database models."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column, String, Integer, DateTime, ForeignKey, Text, Boolean, BigInteger
)
from sqlalchemy.orm import relationship

from server.database import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """A registered player."""
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=generate_uuid)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(128), nullable=False)
    created_at = Column(DateTime, default=utcnow)

    # Relationships
    memberships = relationship("WorldMember", back_populates="user", cascade="all, delete-orphan")
    locks = relationship("HostLock", back_populates="user", cascade="all, delete-orphan")
    uploads = relationship("SaveVersion", back_populates="uploaded_by_user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User(id={self.id}, username={self.username})>"


class World(Base):
    """A shared Palworld world."""
    __tablename__ = "worlds"

    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String(100), nullable=False)
    description = Column(Text, default="")
    world_guid = Column(String(100), default="")  # Palworld world folder name
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=utcnow)

    # Relationships
    members = relationship("WorldMember", back_populates="world", cascade="all, delete-orphan")
    lock = relationship("HostLock", back_populates="world", uselist=False, cascade="all, delete-orphan")
    save_versions = relationship(
        "SaveVersion", back_populates="world",
        cascade="all, delete-orphan", order_by="SaveVersion.version.desc()"
    )

    def __repr__(self):
        return f"<World(id={self.id}, name={self.name})>"


class WorldMember(Base):
    """Association between a user and a world."""
    __tablename__ = "world_members"

    id = Column(String, primary_key=True, default=generate_uuid)
    world_id = Column(String, ForeignKey("worlds.id"), nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    role = Column(String(20), default="member")  # "owner" or "member"
    joined_at = Column(DateTime, default=utcnow)

    # Relationships
    world = relationship("World", back_populates="members")
    user = relationship("User", back_populates="memberships")

    def __repr__(self):
        return f"<WorldMember(world={self.world_id}, user={self.user_id}, role={self.role})>"


class HostLock(Base):
    """Active host lock for a world. Only one can exist per world."""
    __tablename__ = "host_locks"

    id = Column(String, primary_key=True, default=generate_uuid)
    world_id = Column(String, ForeignKey("worlds.id"), unique=True, nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    acquired_at = Column(DateTime, default=utcnow)
    heartbeat_at = Column(DateTime, default=utcnow)

    # Relationships
    world = relationship("World", back_populates="lock")
    user = relationship("User", back_populates="locks")

    def __repr__(self):
        return f"<HostLock(world={self.world_id}, user={self.user_id})>"


class SaveVersion(Base):
    """A versioned save file upload."""
    __tablename__ = "save_versions"

    id = Column(String, primary_key=True, default=generate_uuid)
    world_id = Column(String, ForeignKey("worlds.id"), nullable=False)
    uploaded_by = Column(String, ForeignKey("users.id"), nullable=False)
    version = Column(Integer, nullable=False)
    file_path = Column(String(500), nullable=False)
    file_hash = Column(String(64), nullable=False)  # SHA-256
    size_bytes = Column(BigInteger, default=0)
    is_latest = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    # Relationships
    world = relationship("World", back_populates="save_versions")
    uploaded_by_user = relationship("User", back_populates="uploads")

    def __repr__(self):
        return f"<SaveVersion(world={self.world_id}, v={self.version})>"
