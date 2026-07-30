"""WebSocket manager for real-time status broadcasts."""

import json
from typing import Dict, Set

from fastapi import WebSocket


class ConnectionManager:
    """Manages WebSocket connections organized by world."""

    def __init__(self):
        # world_id -> set of WebSocket connections
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        # user_id -> set of world_ids they're connected to
        self.user_worlds: Dict[str, Set[str]] = {}

    async def connect(self, websocket: WebSocket, world_id: str, user_id: str):
        """Accept a new WebSocket connection for a world."""
        await websocket.accept()

        if world_id not in self.active_connections:
            self.active_connections[world_id] = set()
        self.active_connections[world_id].add(websocket)

        if user_id not in self.user_worlds:
            self.user_worlds[user_id] = set()
        self.user_worlds[user_id].add(world_id)

    def disconnect(self, websocket: WebSocket, world_id: str, user_id: str):
        """Remove a WebSocket connection."""
        if world_id in self.active_connections:
            self.active_connections[world_id].discard(websocket)
            if not self.active_connections[world_id]:
                del self.active_connections[world_id]

        if user_id in self.user_worlds:
            self.user_worlds[user_id].discard(world_id)
            if not self.user_worlds[user_id]:
                del self.user_worlds[user_id]

    async def broadcast_to_world(self, world_id: str, event: str, data: dict):
        """Broadcast a message to all connections in a world."""
        if world_id not in self.active_connections:
            return

        message = json.dumps({
            "event": event,
            "world_id": world_id,
            "data": data,
        })

        disconnected = set()
        for connection in self.active_connections[world_id]:
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.add(connection)

        # Clean up disconnected
        for conn in disconnected:
            self.active_connections[world_id].discard(conn)

    def get_online_users(self, world_id: str) -> list[str]:
        """Get list of user IDs connected to a world."""
        result = []
        for user_id, worlds in self.user_worlds.items():
            if world_id in worlds:
                result.append(user_id)
        return result

    def get_connection_count(self, world_id: str) -> int:
        """Get number of active connections for a world."""
        return len(self.active_connections.get(world_id, set()))


# Singleton instance
ws_manager = ConnectionManager()
