"""FastAPI application entry point for the PalShare server."""

import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware

from server.config import config
from server.database import init_db
from server.auth import decode_token
from server.websocket_manager import ws_manager
from server.routes.auth_routes import router as auth_router
from server.routes.world_routes import router as world_router
from server.routes.lock_routes import router as lock_router
from server.routes.sync_routes import router as sync_router
from server.routes.backup_routes import router as backup_router
from shared.constants import (
    APP_NAME, APP_VERSION,
    WS_EVENT_PLAYER_ONLINE, WS_EVENT_PLAYER_OFFLINE,
)


app = FastAPI(
    title=f"{APP_NAME} Server",
    description="Backend API for the Palworld Shared Host Launcher",
    version=APP_VERSION,
)

# CORS — allow all origins (friends connect from their PCs)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register route modules
app.include_router(auth_router)
app.include_router(world_router)
app.include_router(lock_router)
app.include_router(sync_router)
app.include_router(backup_router)


@app.on_event("startup")
def startup():
    """Initialize database and storage on startup."""
    # Ensure JWT secret exists
    config.ensure_jwt_secret()

    # Create database tables
    init_db()

    # Create storage directories
    os.makedirs(config.STORAGE_DIR, exist_ok=True)

    print(f"\n{'='*50}")
    print(f"  {APP_NAME} Server v{APP_VERSION}")
    print(f"  Running on http://{config.HOST}:{config.PORT}")
    print(f"  API docs: http://localhost:{config.PORT}/docs")
    print(f"  Database: {config.DATABASE_URL}")
    print(f"  Storage: {config.STORAGE_DIR}")
    print(f"{'='*50}\n")


@app.get("/")
def root():
    """Health check endpoint."""
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "status": "running",
    }


@app.get("/api/health")
def health():
    """Detailed health check."""
    return {
        "status": "healthy",
        "version": APP_VERSION,
        "websocket_worlds": len(ws_manager.active_connections),
    }


@app.websocket("/ws/{world_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    world_id: str,
    token: str = Query(...),
):
    """
    WebSocket endpoint for real-time updates.
    Connect with: ws://host/ws/{world_id}?token=<jwt_token>
    """
    # Authenticate
    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
        username = payload.get("username", "Unknown")
    except Exception:
        await websocket.close(code=4001, reason="Invalid token")
        return

    # Connect
    await ws_manager.connect(websocket, world_id, user_id)

    # Broadcast player online
    await ws_manager.broadcast_to_world(world_id, WS_EVENT_PLAYER_ONLINE, {
        "user_id": user_id,
        "username": username,
        "online_count": ws_manager.get_connection_count(world_id),
    })

    try:
        while True:
            # Keep connection alive, receive pings/messages
            data = await websocket.receive_text()
            # Could handle client messages here if needed
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, world_id, user_id)
        await ws_manager.broadcast_to_world(world_id, WS_EVENT_PLAYER_OFFLINE, {
            "user_id": user_id,
            "username": username,
            "online_count": ws_manager.get_connection_count(world_id),
        })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "server.main:app",
        host=config.HOST,
        port=config.PORT,
        reload=True,
    )
