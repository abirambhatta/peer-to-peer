"""World management routes — CRUD for shared worlds and membership."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from server.database import get_db
from server.models import User, World, WorldMember, HostLock, SaveVersion
from server.auth import get_current_user
from server.schemas import (
    WorldCreate, WorldUpdate, WorldResponse, WorldMemberAdd, WorldMemberResponse
)

router = APIRouter(prefix="/api/worlds", tags=["Worlds"])


def _build_world_response(db: Session, world: World) -> dict:
    """Build a WorldResponse dict with computed fields."""
    member_count = db.query(WorldMember).filter(
        WorldMember.world_id == world.id
    ).count()

    lock = db.query(HostLock).filter(HostLock.world_id == world.id).first()
    is_locked = lock is not None
    current_host = None
    if lock:
        host = db.query(User).filter(User.id == lock.user_id).first()
        current_host = host.username if host else None

    latest = db.query(SaveVersion).filter(
        SaveVersion.world_id == world.id,
        SaveVersion.is_latest == True,  # noqa: E712
    ).first()

    return {
        "id": world.id,
        "name": world.name,
        "description": world.description,
        "world_guid": world.world_guid,
        "created_by": world.created_by,
        "created_at": world.created_at,
        "member_count": member_count,
        "is_locked": is_locked,
        "current_host": current_host,
        "latest_version": latest.version if latest else None,
        "last_sync": latest.created_at if latest else None,
    }


@router.post("/", response_model=WorldResponse, status_code=status.HTTP_201_CREATED)
def create_world(
    data: WorldCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new shared world."""
    world = World(
        name=data.name,
        description=data.description,
        world_guid=data.world_guid,
        created_by=current_user.id,
    )
    db.add(world)
    db.flush()

    # Add creator as owner
    member = WorldMember(
        world_id=world.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(member)
    db.commit()
    db.refresh(world)

    return _build_world_response(db, world)


@router.get("/", response_model=list[WorldResponse])
def list_worlds(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all worlds the current user is a member of."""
    memberships = db.query(WorldMember).filter(
        WorldMember.user_id == current_user.id
    ).all()

    worlds = []
    for m in memberships:
        world = db.query(World).filter(World.id == m.world_id).first()
        if world:
            worlds.append(_build_world_response(db, world))

    return worlds


@router.get("/{world_id}", response_model=WorldResponse)
def get_world(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get details of a specific world."""
    world = db.query(World).filter(World.id == world_id).first()
    if not world:
        raise HTTPException(status_code=404, detail="World not found")

    # Verify membership
    member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="You are not a member of this world")

    return _build_world_response(db, world)


@router.patch("/{world_id}", response_model=WorldResponse)
def update_world(
    world_id: str,
    data: WorldUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update world details. Only the owner can update."""
    member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
        WorldMember.role == "owner",
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="Only the world owner can update")

    world = db.query(World).filter(World.id == world_id).first()
    if not world:
        raise HTTPException(status_code=404, detail="World not found")

    if data.name is not None:
        world.name = data.name
    if data.description is not None:
        world.description = data.description
    if data.world_guid is not None:
        world.world_guid = data.world_guid

    db.commit()
    db.refresh(world)
    return _build_world_response(db, world)


@router.post("/{world_id}/members", response_model=WorldMemberResponse)
def add_member(
    world_id: str,
    data: WorldMemberAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Add a member to a world. Only the owner can add members."""
    # Verify owner
    owner_member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
        WorldMember.role == "owner",
    ).first()
    if not owner_member:
        raise HTTPException(status_code=403, detail="Only the world owner can add members")

    # Find target user
    target_user = db.query(User).filter(User.username == data.username).first()
    if not target_user:
        raise HTTPException(status_code=404, detail=f"User '{data.username}' not found")

    # Check if already a member
    existing = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == target_user.id,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="User is already a member")

    member = WorldMember(
        world_id=world_id,
        user_id=target_user.id,
        role="member",
    )
    db.add(member)
    db.commit()
    db.refresh(member)

    return {
        "id": member.id,
        "user_id": target_user.id,
        "username": target_user.username,
        "role": member.role,
        "joined_at": member.joined_at,
    }


@router.get("/{world_id}/members", response_model=list[WorldMemberResponse])
def list_members(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all members of a world."""
    # Verify membership
    member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=403, detail="You are not a member of this world")

    members = db.query(WorldMember).filter(
        WorldMember.world_id == world_id
    ).all()

    result = []
    for m in members:
        user = db.query(User).filter(User.id == m.user_id).first()
        result.append({
            "id": m.id,
            "user_id": m.user_id,
            "username": user.username if user else "Unknown",
            "role": m.role,
            "joined_at": m.joined_at,
        })

    return result


@router.delete("/{world_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    world_id: str,
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove a member from a world. Owner can remove anyone; members can remove themselves."""
    is_owner = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
        WorldMember.role == "owner",
    ).first()

    is_self = current_user.id == user_id

    if not is_owner and not is_self:
        raise HTTPException(status_code=403, detail="Only the owner can remove other members")

    member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == user_id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    if member.role == "owner":
        raise HTTPException(status_code=400, detail="Cannot remove the world owner")

    db.delete(member)
    db.commit()


@router.delete("/{world_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_world(
    world_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a world completely. Only the owner can delete."""
    member = db.query(WorldMember).filter(
        WorldMember.world_id == world_id,
        WorldMember.user_id == current_user.id,
        WorldMember.role == "owner",
    ).first()
    
    if not member:
        raise HTTPException(status_code=403, detail="Only the world owner can delete the world")

    world = db.query(World).filter(World.id == world_id).first()
    if not world:
        raise HTTPException(status_code=404, detail="World not found")

    db.delete(world)
    db.commit()
