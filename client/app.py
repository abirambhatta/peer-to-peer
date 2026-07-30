"""Main application window for PalShare Client."""

import asyncio
import json
import threading
from typing import Optional

import customtkinter as ctk
import websockets

from client.api_client import APIClient
from client.config import ClientConfig
from client.game_monitor import GameMonitor
from client.save_manager import SaveManager
from client.ui.theme import Colors, Fonts, Spacing, apply_theme
from client.ui.components.toast import ToastManager

from client.ui.login_frame import LoginFrame
from client.ui.dashboard_frame import DashboardFrame
from client.ui.worlds_frame import WorldsFrame
from client.ui.backups_frame import BackupsFrame
from client.ui.settings_frame import SettingsFrame
from shared.constants import (
    WS_EVENT_LOCK_ACQUIRED, WS_EVENT_LOCK_RELEASED, 
    WS_EVENT_SAVE_UPLOADED, WS_EVENT_BACKUP_RESTORED,
    WS_EVENT_PLAYER_ONLINE, WS_EVENT_PLAYER_OFFLINE
)


class PalShareApp(ctk.CTk):
    """Main application window."""

    def __init__(self):
        super().__init__()
        
        # Setup Window
        self.title("PalShare")
        self.geometry("1100x750")
        self.minsize(900, 600)
        apply_theme()
        
        # Core Systems
        self.config = ClientConfig()
        self.api = APIClient(self.config.server_url, self.config.access_token)
        self.toast = ToastManager(self)
        self.save_manager = SaveManager(self.config.palworld_save_dir, self.config.steam_id)
        self.game_monitor = GameMonitor()
        
        # WebSocket
        self.ws_connected = False
        self.ws_thread = None
        self.ws_loop = None
        
        # Layout
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        
        # Main Containers
        self.sidebar = None
        self.main_content = None
        self.frames = {}
        
        # Start at login
        self.show_login()

    def show_login(self):
        """Show the login screen and hide everything else."""
        # Clear existing
        for widget in self.winfo_children():
            if not isinstance(widget, ToastManager): # Keep toasts
                widget.destroy()
                
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        
        self.login_frame = LoginFrame(
            self, 
            config=self.config, 
            api=self.api, 
            toast_manager=self.toast,
            on_login_success=self._on_login_success
        )
        self.login_frame.grid(row=0, column=0, columnspan=2, sticky="nsew")

    def _on_login_success(self):
        """Transition from login to main app."""
        self.login_frame.destroy()
        self._build_main_ui()
        
        # Setup auto-detection
        if not self.config.steam_id:
            self.config.detect_steam_id()
            self.config.save()
            self.save_manager.steam_id = self.config.steam_id
            
        # Connect WebSocket if world selected
        if self.config.selected_world_id:
            self.connect_websocket()
            
        self.show_frame("dashboard")

    def _on_logout(self):
        """Handle user logout."""
        self.disconnect_websocket()
        self.game_monitor.stop()
        self.show_login()

    def _build_main_ui(self):
        """Build sidebar and main content area."""
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        
        # Sidebar
        self.sidebar = ctk.CTkFrame(self, fg_color=Colors.BG_SIDEBAR, width=220, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        
        # Logo
        ctk.CTkLabel(
            self.sidebar, text="PalShare", font=Fonts.logo(), text_color=Colors.ACCENT_PRIMARY
        ).pack(pady=(Spacing.XL, Spacing.XXL))
        
        # Nav Buttons
        self.nav_btns = {}
        nav_items = [
            ("dashboard", "Dashboard", "🏠"),
            ("worlds", "Worlds", "🌍"),
            ("backups", "Backups", "☁"),
            ("settings", "Settings", "⚙"),
        ]
        
        for frame_id, text, icon in nav_items:
            btn = ctk.CTkButton(
                self.sidebar,
                text=f"{icon}  {text}",
                font=Fonts.body_bold(),
                fg_color="transparent",
                text_color=Colors.TEXT_MUTED,
                hover_color=Colors.BG_CARD_HOVER,
                anchor="w",
                height=40,
                command=lambda f=frame_id: self.show_frame(f)
            )
            btn.pack(fill="x", padx=Spacing.MD, pady=2)
            self.nav_btns[frame_id] = btn

        # Main Content Area
        self.main_content = ctk.CTkFrame(self, fg_color=Colors.BG_DARK, corner_radius=0)
        self.main_content.grid(row=0, column=1, sticky="nsew")
        
        # Initialize Frames
        self.frames = {
            "dashboard": DashboardFrame(
                self.main_content, self.config, self.api, self.toast, self, self.game_monitor, self.save_manager
            ),
            "worlds": WorldsFrame(
                self.main_content, self.config, self.api, self.toast, self._on_world_selected
            ),
            "backups": BackupsFrame(
                self.main_content, self.config, self.api, self.toast
            ),
            "settings": SettingsFrame(
                self.main_content, self.config, self.toast, self._on_logout
            ),
        }

    def show_frame(self, frame_id: str):
        """Switch to a specific frame."""
        # Update Nav UI
        for fid, btn in self.nav_btns.items():
            if fid == frame_id:
                btn.configure(fg_color=Colors.BG_CARD, text_color=Colors.TEXT_PRIMARY)
            else:
                btn.configure(fg_color="transparent", text_color=Colors.TEXT_MUTED)
                
        # Hide all frames
        for frame in self.frames.values():
            frame.pack_forget()
            
        # Show requested frame
        frame = self.frames[frame_id]
        frame.pack(fill="both", expand=True, padx=Spacing.XXL, pady=Spacing.XL)
        
        # Trigger refresh if applicable
        if hasattr(frame, "refresh"):
            frame.refresh()

    def _on_world_selected(self):
        """Called when a world is selected in WorldsFrame."""
        self.disconnect_websocket()
        self.connect_websocket()
        self.show_frame("dashboard")

    # ── WebSocket ──

    def connect_websocket(self):
        """Connect to real-time events for the current world."""
        if not self.config.selected_world_id or not self.config.access_token:
            return
            
        self.ws_thread = threading.Thread(target=self._ws_run, daemon=True)
        self.ws_thread.start()

    def disconnect_websocket(self):
        """Disconnect WebSocket."""
        self.ws_connected = False
        if self.ws_loop:
            self.ws_loop.call_soon_threadsafe(self.ws_loop.stop)
            self.ws_loop = None

    def _ws_run(self):
        """Background thread for WebSocket."""
        self.ws_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.ws_loop)
        self.ws_loop.run_until_complete(self._ws_connect_async())

    async def _ws_connect_async(self):
        wid = self.config.selected_world_id
        token = self.config.access_token
        
        # Convert http:// to ws://
        ws_url = self.config.server_url.replace("http://", "ws://").replace("https://", "wss://")
        url = f"{ws_url}/ws/{wid}?token={token}"
        
        self.ws_connected = True
        while self.ws_connected:
            try:
                async with websockets.connect(url) as ws:
                    print("WebSocket connected")
                    while self.ws_connected:
                        msg = await ws.recv()
                        self._handle_ws_message(msg)
            except websockets.ConnectionClosed:
                print("WebSocket closed, reconnecting...")
                await asyncio.sleep(3)
            except Exception as e:
                print(f"WebSocket error: {e}")
                await asyncio.sleep(5)

    def _handle_ws_message(self, raw_msg: str):
        """Handle incoming WebSocket message on main thread."""
        try:
            msg = json.loads(raw_msg)
            event = msg.get("event")
            data = msg.get("data", {})
            
            # Dispatch to main thread
            self.after(0, self._dispatch_ws_event, event, data)
        except json.JSONDecodeError:
            pass

    def _dispatch_ws_event(self, event: str, data: dict):
        """Dispatch WebSocket event to UI."""
        dashboard: DashboardFrame = self.frames.get("dashboard")
        
        if event == WS_EVENT_LOCK_ACQUIRED:
            user = data.get("username", "Someone")
            self.toast.show(f"{user} is now hosting the world", "info")
            if dashboard: dashboard.refresh()
            
        elif event == WS_EVENT_LOCK_RELEASED:
            user = data.get("username", "Someone")
            self.toast.show(f"{user} stopped hosting. World is available.", "success")
            if dashboard: dashboard.refresh()
            
        elif event == WS_EVENT_SAVE_UPLOADED:
            v = data.get("version")
            self.toast.show(f"New save (v{v}) uploaded", "info")
            if dashboard: dashboard.refresh()
            
        elif event == WS_EVENT_BACKUP_RESTORED:
            v = data.get("version")
            self.toast.show(f"Save version {v} was restored", "warning")
            if dashboard: dashboard.refresh()
            
        elif event in (WS_EVENT_PLAYER_ONLINE, WS_EVENT_PLAYER_OFFLINE):
            # Just refresh dashboard to update player list
            if dashboard: dashboard.refresh()
