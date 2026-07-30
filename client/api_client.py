"""HTTP API client for communicating with the PalShare server."""

import httpx
from typing import Optional


class APIClient:
    """Handles all HTTP communication with the PalShare backend."""

    def __init__(self, base_url: str, token: str = ""):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._client = httpx.Client(timeout=30.0)

    def set_token(self, token: str):
        """Update the auth token."""
        self.token = token

    def set_base_url(self, url: str):
        """Update the server URL."""
        self.base_url = url.rstrip("/")

    def _headers(self) -> dict:
        """Build request headers."""
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _url(self, path: str) -> str:
        """Build full URL."""
        return f"{self.base_url}{path}"

    def _handle_response(self, response: httpx.Response) -> dict:
        """Process response and raise on errors."""
        if response.status_code == 401:
            return {"error": True, "message": "Authentication failed. Please log in again."}
        if response.status_code == 403:
            return {"error": True, "message": "Permission denied."}
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "Request failed")
            except Exception:
                detail = response.text or "Request failed"
            return {"error": True, "message": str(detail)}
        try:
            return response.json()
        except Exception:
            return {"error": True, "message": "Invalid response from server"}

    # ── Health ──

    def check_connection(self) -> dict:
        """Test server connectivity."""
        try:
            resp = self._client.get(self._url("/api/health"), timeout=5.0)
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": f"Cannot connect to server: {e}"}

    # ── Auth ──

    def register(self, username: str, password: str) -> dict:
        """Register a new user."""
        try:
            resp = self._client.post(
                self._url("/api/auth/register"),
                json={"username": username, "password": password},
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def login(self, username: str, password: str) -> dict:
        """Login with credentials."""
        try:
            resp = self._client.post(
                self._url("/api/auth/login"),
                json={"username": username, "password": password},
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def get_me(self) -> dict:
        """Get current user info."""
        try:
            resp = self._client.get(
                self._url("/api/auth/me"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def list_users(self) -> list:
        """List all registered users."""
        try:
            resp = self._client.get(
                self._url("/api/auth/users"),
                headers=self._headers(),
            )
            if resp.status_code < 400:
                return resp.json()
            return []
        except Exception:
            return []

    # ── Worlds ──

    def create_world(self, name: str, description: str = "", world_guid: str = "") -> dict:
        """Create a new shared world."""
        try:
            resp = self._client.post(
                self._url("/api/worlds/"),
                json={"name": name, "description": description, "world_guid": world_guid},
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def list_worlds(self) -> list:
        """List all worlds the user is a member of."""
        try:
            resp = self._client.get(
                self._url("/api/worlds/"),
                headers=self._headers(),
            )
            if resp.status_code < 400:
                return resp.json()
            return []
        except Exception:
            return []

    def get_world(self, world_id: str) -> dict:
        """Get world details."""
        try:
            resp = self._client.get(
                self._url(f"/api/worlds/{world_id}"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def update_world(self, world_id: str, name: str = None, description: str = None, world_guid: str = None) -> dict:
        """Update world details."""
        data = {}
        if name is not None: data["name"] = name
        if description is not None: data["description"] = description
        if world_guid is not None: data["world_guid"] = world_guid
            
        try:
            resp = self._client.patch(
                self._url(f"/api/worlds/{world_id}"),
                json=data,
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def delete_world(self, world_id: str) -> dict:
        """Delete a world completely."""
        try:
            resp = self._client.delete(
                self._url(f"/api/worlds/{world_id}"),
                headers=self._headers(),
            )
            # 204 No Content doesn't return JSON
            if resp.status_code == 204:
                return {"success": True}
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def add_member(self, world_id: str, username: str) -> dict:
        """Add a member to a world."""
        try:
            resp = self._client.post(
                self._url(f"/api/worlds/{world_id}/members"),
                json={"username": username},
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def remove_member(self, world_id: str, user_id: str) -> dict:
        """Remove a member from a world."""
        try:
            resp = self._client.delete(
                self._url(f"/api/worlds/{world_id}/members/{user_id}"),
                headers=self._headers(),
            )
            if resp.status_code == 204:
                return {"success": True}
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def list_members(self, world_id: str) -> list:
        """List world members."""
        try:
            resp = self._client.get(
                self._url(f"/api/worlds/{world_id}/members"),
                headers=self._headers(),
            )
            if resp.status_code < 400:
                return resp.json()
            return []
        except Exception:
            return []

    # ── Host Lock ──

    def get_lock_status(self, world_id: str) -> dict:
        """Get lock status for a world."""
        try:
            resp = self._client.get(
                self._url(f"/api/lock/{world_id}"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def acquire_lock(self, world_id: str) -> dict:
        """Attempt to acquire the host lock."""
        try:
            resp = self._client.post(
                self._url(f"/api/lock/{world_id}/acquire"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def release_lock(self, world_id: str) -> dict:
        """Release the host lock."""
        try:
            resp = self._client.post(
                self._url(f"/api/lock/{world_id}/release"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def heartbeat(self, world_id: str) -> dict:
        """Send lock heartbeat."""
        try:
            resp = self._client.post(
                self._url(f"/api/lock/{world_id}/heartbeat"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def force_release(self, world_id: str) -> dict:
        """Force release the lock (owner only)."""
        try:
            resp = self._client.post(
                self._url(f"/api/lock/{world_id}/force-release"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    # ── Sync ──

    def upload_save(self, world_id: str, file_path: str) -> dict:
        """Upload a save file."""
        try:
            with open(file_path, "rb") as f:
                files = {"file": ("save.zip", f, "application/zip")}
                headers = {}
                if self.token:
                    headers["Authorization"] = f"Bearer {self.token}"
                resp = self._client.post(
                    self._url(f"/api/sync/{world_id}/upload"),
                    files=files,
                    headers=headers,
                    timeout=120.0,  # Longer timeout for uploads
                )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    def download_save(self, world_id: str, save_path: str, version: Optional[int] = None) -> dict:
        """Download a save file to disk."""
        try:
            url = self._url(f"/api/sync/{world_id}/download")
            if version:
                url += f"?version={version}"

            headers = {}
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"

            with self._client.stream("GET", url, headers=headers, timeout=120.0, follow_redirects=True) as resp:
                if resp.status_code >= 400:
                    return {"error": True, "message": "Failed to download save"}

                with open(save_path, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=8192):
                        f.write(chunk)

            return {"success": True, "message": "Save downloaded successfully"}
        except Exception as e:
            return {"error": True, "message": str(e)}

    def get_latest_version(self, world_id: str) -> dict:
        """Get metadata of latest save version."""
        try:
            resp = self._client.get(
                self._url(f"/api/sync/{world_id}/latest"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}

    # ── Backups ──

    def list_backups(self, world_id: str) -> list:
        """List all backups for a world."""
        try:
            resp = self._client.get(
                self._url(f"/api/backups/{world_id}"),
                headers=self._headers(),
            )
            if resp.status_code < 400:
                return resp.json()
            return []
        except Exception:
            return []

    def restore_backup(self, world_id: str, version: int) -> dict:
        """Restore a specific backup version."""
        try:
            resp = self._client.post(
                self._url(f"/api/backups/{world_id}/restore/{version}"),
                headers=self._headers(),
            )
            return self._handle_response(resp)
        except Exception as e:
            return {"error": True, "message": str(e)}
