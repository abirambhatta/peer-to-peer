"""Main Dashboard Frame."""

import os
import threading
from datetime import datetime
from typing import Optional

import customtkinter as ctk

from client.api_client import APIClient
from client.config import ClientConfig
from client.game_monitor import GameMonitor
from client.save_manager import SaveManager
from client.ui.theme import Colors, Fonts, Spacing, create_card
from client.ui.components.status_card import StatusCard
from client.ui.components.player_list import PlayerList
from client.ui.components.action_button import ActionButton


class DashboardFrame(ctk.CTkFrame):
    """The main dashboard showing world status, players, and host controls."""

    def __init__(
        self,
        parent,
        config: ClientConfig,
        api: APIClient,
        toast_manager,
        ws_client,  # Will be implemented in app.py
        game_monitor: GameMonitor,
        save_manager: SaveManager,
    ):
        super().__init__(parent, fg_color="transparent")

        self.config = config
        self.api = api
        self.toast = toast_manager
        self.ws_client = ws_client
        self.game_monitor = game_monitor
        self.save_manager = save_manager

        self._world_data = None
        self._lock_data = None
        self._members_data = []

        self._build_ui()

        # Connect game monitor callbacks
        self.game_monitor.on_game_launched = self._on_game_launched
        self.game_monitor.on_game_closed = self._on_game_closed
        self.game_monitor.on_saves_stable = self._on_saves_stable

    def _build_ui(self):
        """Build the dashboard UI."""
        # Top row: World info & Status
        top_row = ctk.CTkFrame(self, fg_color="transparent")
        top_row.pack(fill="x", pady=(0, Spacing.LG))

        # World Card
        world_card = create_card(top_row, width=300)
        world_card.pack(side="left", fill="both", expand=True, padx=(0, Spacing.SM))
        world_card.pack_propagate(False)
        
        inner_w = ctk.CTkFrame(world_card, fg_color="transparent")
        inner_w.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
        
        self.world_name_lbl = ctk.CTkLabel(
            inner_w, text="No World Selected", font=Fonts.subheading(), anchor="w"
        )
        self.world_name_lbl.pack(fill="x")
        
        self.world_desc_lbl = ctk.CTkLabel(
            inner_w, text="Select a world from the Worlds tab to begin.", 
            font=Fonts.body(), text_color=Colors.TEXT_MUTED, anchor="w", justify="left",
            wraplength=250
        )
        self.world_desc_lbl.pack(fill="x", pady=(Spacing.XS, 0))

        # Status Cards Container
        status_container = ctk.CTkFrame(top_row, fg_color="transparent")
        status_container.pack(side="right", fill="y")

        self.host_card = StatusCard(
            status_container,
            label="HOST STATUS",
            value="Unknown",
            icon="🎮",
            width=200,
        )
        self.host_card.pack(side="left", fill="y", padx=(0, Spacing.SM))

        self.sync_card = StatusCard(
            status_container,
            label="LAST SYNC",
            value="Unknown",
            icon="☁",
            width=200,
        )
        self.sync_card.pack(side="left", fill="y")

        # Middle row: Main content area
        mid_row = ctk.CTkFrame(self, fg_color="transparent")
        mid_row.pack(fill="both", expand=True)

        # Left col: Actions & Logs
        left_col = ctk.CTkFrame(mid_row, fg_color="transparent")
        left_col.pack(side="left", fill="both", expand=True, padx=(0, Spacing.LG))

        # Action Buttons
        actions_card = create_card(left_col)
        actions_card.pack(fill="x", pady=(0, Spacing.LG))
        
        a_inner = ctk.CTkFrame(actions_card, fg_color="transparent")
        a_inner.pack(fill="x", padx=Spacing.LG, pady=Spacing.LG)
        
        self.host_btn = ActionButton(
            a_inner, text="Host World", icon="▶", command=self._on_host_click
        )
        self.host_btn.pack(side="left", fill="x", expand=True, padx=(0, Spacing.SM))
        
        self.sync_btn = ActionButton(
            a_inner, text="Manual Sync", icon="⟳", variant="secondary", command=self._on_sync_click
        )
        self.sync_btn.pack(side="left", fill="x", expand=True)

        self.add_friend_btn = ActionButton(
            a_inner, text="Add Friend", icon="+", variant="secondary", command=self._show_add_friend_dialog
        )
        self.add_friend_btn.pack(side="left", fill="x", expand=True, padx=(Spacing.SM, 0))

        # Activity Log
        log_card = create_card(left_col)
        log_card.pack(fill="both", expand=True)
        
        l_inner = ctk.CTkFrame(log_card, fg_color="transparent")
        l_inner.pack(fill="both", expand=True, padx=Spacing.SM, pady=Spacing.SM)
        
        ctk.CTkLabel(
            l_inner, text="ACTIVITY LOG", font=Fonts.tiny(), text_color=Colors.TEXT_MUTED, anchor="w"
        ).pack(fill="x", padx=Spacing.SM, pady=(0, Spacing.XS))
        
        self.log_textbox = ctk.CTkTextbox(
            l_inner, fg_color=Colors.BG_INPUT, text_color=Colors.TEXT_PRIMARY, font=Fonts.mono(),
            border_width=1, border_color=Colors.BORDER
        )
        self.log_textbox.pack(fill="both", expand=True)
        self.log_textbox.configure(state="disabled")

        # Right col: Players list
        self.player_list = PlayerList(mid_row, width=250)
        self.player_list.pack(side="right", fill="y")
        self.player_list.pack_propagate(False)

    def log(self, message: str):
        """Add a message to the activity log."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_textbox.configure(state="normal")
        self.log_textbox.insert("end", f"[{timestamp}] {message}\n")
        self.log_textbox.see("end")
        self.log_textbox.configure(state="disabled")

    def refresh(self):
        """Refresh all data from the server."""
        if not self.config.selected_world_id:
            self._set_empty_state()
            return

        wid = self.config.selected_world_id
        
        # Run API calls in background
        threading.Thread(target=self._fetch_data, args=(wid,), daemon=True).start()

    def _fetch_data(self, world_id: str):
        """Fetch world, lock, member, and sync data in background."""
        # 1. Get world details
        w_res = self.api.get_world(world_id)
        if w_res.get("error"):
            self.after(0, lambda: self.toast.show(w_res.get("message"), type="error"))
            return
            
        self._world_data = w_res
        
        # 2. Get lock status
        l_res = self.api.get_lock_status(world_id)
        if not l_res.get("error"):
            self._lock_data = l_res
            
        # 3. Get members
        m_res = self.api.list_members(world_id)
        if not isinstance(m_res, dict) or not m_res.get("error"):
            self._members_data = m_res

        # 4. Get latest save version (for Last Sync)
        latest = self.api.get_latest_version(world_id)
        if not latest.get("error"):
            self._latest_version = latest
        else:
            self._latest_version = None

        # Update UI on main thread
        self.after(0, self._update_ui_from_data)

    def _set_empty_state(self):
        """Reset UI when no world is selected."""
        self.world_name_lbl.configure(text="No World Selected")
        self.host_card.set_value("—")
        self.host_card.set_status_color("")
        self.sync_card.set_value("—")
        self.host_btn.configure(state="disabled")
        self.sync_btn.configure(state="disabled")
        self.add_friend_btn.configure(state="disabled")
        self.player_list.clear()

    def _update_ui_from_data(self):
        """Update UI elements based on fetched data."""
        if not self._world_data:
            return

        # World Card
        self.world_name_lbl.configure(text=self._world_data.get("name", "Unknown"))
        self.world_desc_lbl.configure(text=self._world_data.get("description", ""))

        # Lock Status
        if self._lock_data and self._lock_data.get("is_locked"):
            host_name = self._lock_data.get("host_username", "Unknown")
            is_me = self._lock_data.get("host_user_id") == self.config.user_id
            
            if is_me:
                self.host_card.set_value("You")
                self.host_card.set_status_color(Colors.STATUS_HOSTING)
                self.host_card.set_value_color(Colors.STATUS_HOSTING)
                self.host_btn.configure(text="Stop Hosting", variant="danger", icon="■")
                self.host_btn.configure(state="normal")
            else:
                self.host_card.set_value(host_name)
                self.host_card.set_status_color(Colors.STATUS_LOCKED)
                self.host_card.set_value_color(Colors.TEXT_PRIMARY)
                self.host_btn.configure(text="Hosted by " + host_name, variant="secondary", icon="🔒")
                self.host_btn.configure(state="disabled")
        else:
            self.host_card.set_value("Available")
            self.host_card.set_status_color(Colors.STATUS_AVAILABLE)
            self.host_card.set_value_color(Colors.TEXT_PRIMARY)
            self.host_btn.configure(text="Host World", variant="primary", icon="▶")
            self.host_btn.configure(state="normal")
            
        is_owner = self._world_data.get("created_by") == self.config.user_id
        if is_owner:
            self.add_friend_btn.configure(state="normal")
        else:
            self.add_friend_btn.configure(state="disabled")

        # Sync Status
        if self._latest_version:
            last_sync = self._latest_version.get("created_at")
            uploader = self._latest_version.get("uploaded_by_username", "")
            version = self._latest_version.get("version", "?")
            try:
                if isinstance(last_sync, str):
                    dt = datetime.fromisoformat(last_sync.replace('Z', '+00:00'))
                else:
                    dt = last_sync
                self.sync_card.set_value(f"v{version} • {dt.strftime('%b %d, %H:%M')}")
            except (ValueError, AttributeError):
                self.sync_card.set_value(f"v{version}")
        else:
            self.sync_card.set_value("No saves yet")

        # Players
        if isinstance(self._members_data, list):
            # For now, mark everyone online if they are in members (will be updated via WS)
            # Actually, let WS handle online status. We just show members.
            host_id = self._lock_data.get("host_user_id") if self._lock_data else ""
            self.player_list.set_players(self._members_data, host_user_id=host_id)

    # ── Host Flow ──

    def _on_host_click(self):
        """Handle clicking the Host/Stop Hosting button."""
        if not self.config.selected_world_id:
            return

        is_hosting = self._lock_data and self._lock_data.get("is_locked") and \
                     self._lock_data.get("host_user_id") == self.config.user_id

        if is_hosting:
            self._stop_hosting()
        else:
            self._start_hosting()

    def _start_hosting(self):
        """Acquire lock, download latest save, and prepare to launch."""
        self.host_btn.set_loading(True, "Acquiring Lock...")
        threading.Thread(target=self._start_hosting_task, daemon=True).start()

    def _start_hosting_task(self):
        wid = self.config.selected_world_id
        
        # 1. Acquire Lock
        self.log("Attempting to acquire host lock...")
        res = self.api.acquire_lock(wid)
        
        if res.get("error") or not res.get("success"):
            self.after(0, lambda: self.host_btn.set_loading(False))
            self.after(0, lambda: self.toast.show(res.get("message", "Failed to acquire lock"), "error"))
            self.after(0, lambda: self.log("Failed to acquire lock: " + res.get("message", "")))
            self.after(0, self.refresh)
            return
            
        self.after(0, lambda: self.log("Lock acquired successfully."))
        
        # 2. Start heartbeat thread (managed by a separate system or app.py later, 
        # but for simplicity we'll just let the backend handle it or implement a simple loop here)
        # Actually, let's start a dedicated heartbeat thread.
        self._start_heartbeat(wid)
        
        # 3. Auto-sync (Download latest save)
        if self.config.auto_sync:
            self.after(0, lambda: self.host_btn.set_loading(True, "Downloading Save..."))
            self.after(0, lambda: self.log("Downloading latest save file..."))
            
            # Need world GUID to know where to extract
            world_guid = self._world_data.get("world_guid") if self._world_data else self.config.world_guid
            
            if not world_guid:
                self.after(0, lambda: self.toast.show("World GUID not set. Cannot sync.", "warning"))
                self.after(0, lambda: self.log("Skipped download: World GUID not configured."))
            else:
                # Zip path
                zip_path = os.path.join(self.config.palworld_save_dir, "temp_download.zip")
                
                # Download
                d_res = self.api.download_save(wid, zip_path)
                
                if d_res.get("error"):
                    self.after(0, lambda: self.log(f"Download error: {d_res.get('message')}"))
                else:
                    self.after(0, lambda: self.log("Download complete. Extracting..."))
                    # Extract
                    success = self.save_manager.unzip_world(zip_path, world_guid)
                    if success:
                        self.after(0, lambda: self.log("Save file extracted successfully."))
                        self.after(0, lambda: self.toast.show("Save synced successfully", "success"))
                    else:
                        self.after(0, lambda: self.log("Failed to extract save file."))
                        self.after(0, lambda: self.toast.show("Extraction failed", "error"))
                    
                    # Cleanup zip
                    if os.path.exists(zip_path):
                        os.remove(zip_path)

        self.after(0, lambda: self.host_btn.set_loading(False))
        self.after(0, lambda: self.log("Ready to play. Launch Palworld now!"))
        
        # Start game monitor
        save_dir = self.save_manager.get_world_path(self.config.world_guid)
        self.game_monitor.start(save_dir=save_dir)
        
        self.after(0, self.refresh)

    def _stop_hosting(self):
        """Release lock manually."""
        self.host_btn.set_loading(True, "Releasing...")
        threading.Thread(target=self._stop_hosting_task, daemon=True).start()

    def _stop_hosting_task(self):
        wid = self.config.selected_world_id
        
        self._stop_heartbeat()
        self.game_monitor.stop()
        
        # Upload save BEFORE releasing lock
        world_guid = self._world_data.get("world_guid") if self._world_data else self.config.world_guid
        if world_guid and self.config.auto_upload:
            self.after(0, lambda: self.host_btn.set_loading(True, "Uploading Save..."))
            self.after(0, lambda: self.log("Zipping save directory..."))
            
            zip_path = self.save_manager.zip_world(world_guid)
            if zip_path:
                self.after(0, lambda: self.log("Uploading to server..."))
                res = self.api.upload_save(wid, zip_path)
                
                # Cleanup zip
                if os.path.exists(zip_path):
                    os.remove(zip_path)
                    
                if res.get("error") or not res.get("success"):
                    msg = res.get("message", "Upload failed")
                    self.after(0, lambda: self.log(f"Upload error: {msg}"))
                    self.after(0, lambda: self.toast.show(msg, "error"))
                else:
                    v = res.get("version")
                    self.after(0, lambda: self.log(f"Upload complete! (Version {v})"))
                    self.after(0, lambda: self.toast.show(f"Save uploaded (v{v})", "success"))
            else:
                self.after(0, lambda: self.log("No save directory found to upload."))
        
        # Now release the lock
        self.after(0, lambda: self.host_btn.set_loading(True, "Releasing..."))
        self.after(0, lambda: self.log("Releasing host lock..."))
        res = self.api.release_lock(wid)
        
        self.after(0, lambda: self.host_btn.set_loading(False))
        
        if res.get("error") or not res.get("success"):
            self.after(0, lambda: self.toast.show(res.get("message", "Failed to release"), "error"))
        else:
            self.after(0, lambda: self.log("Lock released."))
            self.after(0, lambda: self.toast.show("Stopped hosting", "info"))
            
        self.after(0, self.refresh)

    # ── Manual Sync ──

    def _on_sync_click(self):
        pass # Will implement later if needed, mostly handled by auto-sync

    def _show_add_friend_dialog(self):
        if not self.config.selected_world_id:
            return
            
        dialog = ctk.CTkToplevel(self)
        dialog.title("Add Friend to World")
        dialog.geometry("400x200")
        dialog.attributes("-topmost", True)
        
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() // 2) - 200
        y = self.winfo_rooty() + (self.winfo_height() // 2) - 100
        dialog.geometry(f"+{x}+{y}")
        dialog.grab_set()
        
        frame = ctk.CTkFrame(dialog, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.LG)
        
        ctk.CTkLabel(frame, text="Friend's Username").pack(anchor="w")
        name_entry = ctk.CTkEntry(frame, width=300)
        name_entry.pack(fill="x", pady=(0, Spacing.XL))
        
        def submit():
            username = name_entry.get().strip()
            if not username:
                return
            res = self.api.add_member(self.config.selected_world_id, username)
            if res.get("error"):
                self.toast.show(res.get("message"), "error")
            else:
                self.toast.show(f"Added {username}!", "success")
                dialog.destroy()
                self.refresh()
                
        ActionButton(frame, text="Add Friend", command=submit).pack(fill="x")

    # ── Game Monitor Callbacks ──

    def _on_game_launched(self):
        self.after(0, lambda: self.log("Game launch detected! Monitoring process..."))
        self.after(0, lambda: self.toast.show("Palworld started", "info"))

    def _on_game_closed(self):
        self.after(0, lambda: self.log("Game exited. Waiting for save files to finish writing..."))

    def _on_saves_stable(self):
        self.after(0, lambda: self.log("Save files are stable."))
        if self.config.auto_upload:
            threading.Thread(target=self._upload_save_task, daemon=True).start()
        else:
            self._stop_hosting_task()

    def _upload_save_task(self):
        wid = self.config.selected_world_id
        world_guid = self._world_data.get("world_guid") if self._world_data else self.config.world_guid
        
        if not world_guid:
            self.after(0, lambda: self.log("Error: No World GUID set for upload."))
            self._stop_hosting_task()
            return
            
        self.after(0, lambda: self.log("Zipping save directory..."))
        zip_path = self.save_manager.zip_world(world_guid)
        
        if not zip_path:
            self.after(0, lambda: self.log("Failed to zip save directory."))
            self._stop_hosting_task()
            return
            
        self.after(0, lambda: self.log("Uploading to server..."))
        res = self.api.upload_save(wid, zip_path)
        
        # Cleanup
        if os.path.exists(zip_path):
            os.remove(zip_path)
            
        if res.get("error") or not res.get("success"):
            msg = res.get("message", "Upload failed")
            self.after(0, lambda: self.log(f"Upload error: {msg}"))
            self.after(0, lambda: self.toast.show(msg, "error"))
        else:
            v = res.get("version")
            self.after(0, lambda: self.log(f"Upload complete! (Version {v})"))
            self.after(0, lambda: self.toast.show(f"Save uploaded (v{v})", "success"))
            
        # Automatically release lock after upload
        self._stop_hosting_task()

    # ── Heartbeat ──
    
    def _start_heartbeat(self, world_id: str):
        self._hb_running = True
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, args=(world_id,), daemon=True)
        self._hb_thread.start()
        
    def _stop_heartbeat(self):
        self._hb_running = False
        
    def _heartbeat_loop(self, world_id: str):
        import time
        from shared.constants import HEARTBEAT_INTERVAL_SECONDS
        
        while self._hb_running:
            self.api.heartbeat(world_id)
            time.sleep(HEARTBEAT_INTERVAL_SECONDS)
