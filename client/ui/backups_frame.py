"""Backups Frame — view and restore server-side backups."""

import threading
from datetime import datetime
import customtkinter as ctk

from client.api_client import APIClient
from client.config import ClientConfig
from client.ui.theme import Colors, Fonts, Spacing, create_card
from client.ui.components.action_button import ActionButton


class BackupsFrame(ctk.CTkFrame):
    """View and restore save backups."""

    def __init__(self, parent, config: ClientConfig, api: APIClient, toast_manager):
        super().__init__(parent, fg_color="transparent")
        
        self.config = config
        self.api = api
        self.toast = toast_manager
        
        self._build_ui()

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, Spacing.LG))
        
        ctk.CTkLabel(
            header, text="Cloud Backups", font=Fonts.heading()
        ).pack(side="left")
        
        ActionButton(
            header, text="Refresh", icon="⟳", variant="secondary", command=self.refresh
        ).pack(side="right")
        
        # List
        self.list_container = ctk.CTkScrollableFrame(
            self, fg_color="transparent"
        )
        self.list_container.pack(fill="both", expand=True)

    def refresh(self):
        if not self.config.selected_world_id:
            for widget in self.list_container.winfo_children():
                widget.destroy()
            ctk.CTkLabel(
                self.list_container, text="No world selected. Go to Dashboard first.", 
                font=Fonts.body(), text_color=Colors.TEXT_MUTED
            ).pack(pady=Spacing.XL)
            return
            
        for widget in self.list_container.winfo_children():
            widget.destroy()
            
        ctk.CTkLabel(
            self.list_container, text="Loading backups...", 
            font=Fonts.body(), text_color=Colors.TEXT_MUTED
        ).pack(pady=Spacing.XL)
        
        threading.Thread(target=self._fetch_backups_task, daemon=True).start()

    def _fetch_backups_task(self):
        backups = self.api.list_backups(self.config.selected_world_id)
        self.after(0, self._render_backups, backups)

    def _render_backups(self, backups):
        for widget in self.list_container.winfo_children():
            widget.destroy()
            
        if not backups:
            ctk.CTkLabel(
                self.list_container, text="No backups found for this world.", 
                font=Fonts.body(), text_color=Colors.TEXT_MUTED
            ).pack(pady=Spacing.XL)
            return
            
        for b in backups:
            card = create_card(self.list_container)
            card.pack(fill="x", pady=(0, Spacing.MD))
            
            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
            
            # Left: Details
            info = ctk.CTkFrame(inner, fg_color="transparent")
            info.pack(side="left")
            
            try:
                dt = datetime.fromisoformat(b["created_at"].replace('Z', '+00:00'))
                time_str = dt.strftime("%B %d, %Y at %I:%M %p")
            except Exception:
                time_str = str(b["created_at"])
                
            ctk.CTkLabel(
                info, text=f"Version {b['version']}", font=Fonts.subheading()
            ).pack(anchor="w")
            
            ctk.CTkLabel(
                info, text=f"{time_str} • Uploaded by {b['uploaded_by_username']}", 
                font=Fonts.small(), text_color=Colors.TEXT_MUTED
            ).pack(anchor="w")
            
            size_mb = b.get("size_bytes", 0) / (1024*1024)
            ctk.CTkLabel(
                info, text=f"Size: {size_mb:.1f} MB", 
                font=Fonts.small(), text_color=Colors.TEXT_MUTED
            ).pack(anchor="w")
            
            # Right: Action
            if b["is_latest"]:
                ctk.CTkLabel(
                    inner, text="CURRENT LATEST", font=Fonts.tiny(), 
                    text_color=Colors.STATUS_ONLINE
                ).pack(side="right", padx=Spacing.MD)
            else:
                ActionButton(
                    inner, text="Restore", variant="danger", icon="↺",
                    command=lambda v=b["version"]: self._restore_backup(v)
                ).pack(side="right")

    def _restore_backup(self, version: int):
        # In a real app, you'd add a confirmation dialog here
        wid = self.config.selected_world_id
        res = self.api.restore_backup(wid, version)
        
        if res.get("error"):
            self.toast.show(res.get("message"), "error")
        else:
            self.toast.show(f"Version {version} restored successfully", "success")
            self.refresh()
