"""Worlds Frame — for listing, selecting, and creating worlds."""

import threading
import customtkinter as ctk

from client.api_client import APIClient
from client.config import ClientConfig
from client.ui.theme import Colors, Fonts, Spacing, create_card
from client.ui.components.action_button import ActionButton


class WorldsFrame(ctk.CTkFrame):
    """Manage and select shared worlds."""

    def __init__(self, parent, config: ClientConfig, api: APIClient, toast_manager, on_world_selected):
        super().__init__(parent, fg_color="transparent")
        
        self.config = config
        self.api = api
        self.toast = toast_manager
        self.on_world_selected = on_world_selected
        
        self._worlds = []
        self._build_ui()

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, Spacing.LG))
        
        ctk.CTkLabel(
            header, text="Your Worlds", font=Fonts.heading()
        ).pack(side="left")
        
        ActionButton(
            header, text="Create New World", icon="+", command=self._show_create_dialog
        ).pack(side="right")
        
        # World List
        self.list_container = ctk.CTkScrollableFrame(
            self, fg_color="transparent"
        )
        self.list_container.pack(fill="both", expand=True)
        
        self.refresh()

    def refresh(self):
        """Fetch and display worlds."""
        # Clear existing
        for widget in self.list_container.winfo_children():
            widget.destroy()
            
        ctk.CTkLabel(
            self.list_container, text="Loading worlds...", font=Fonts.body(), text_color=Colors.TEXT_MUTED
        ).pack(pady=Spacing.XL)
        
        threading.Thread(target=self._fetch_worlds_task, daemon=True).start()

    def _fetch_worlds_task(self):
        worlds = self.api.list_worlds()
        self.after(0, self._render_worlds, worlds)

    def _render_worlds(self, worlds):
        for widget in self.list_container.winfo_children():
            widget.destroy()
            
        self._worlds = worlds
        
        if not worlds:
            ctk.CTkLabel(
                self.list_container, 
                text="You are not a member of any worlds yet.\nCreate one or ask a friend to add you.", 
                font=Fonts.body(), text_color=Colors.TEXT_MUTED
            ).pack(pady=Spacing.XL)
            return
            
        for w in worlds:
            card = create_card(self.list_container)
            card.pack(fill="x", pady=(0, Spacing.MD))
            
            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
            
            # Left side: Info
            info_frame = ctk.CTkFrame(inner, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True)
            
            ctk.CTkLabel(
                info_frame, text=w["name"], font=Fonts.subheading(), anchor="w"
            ).pack(fill="x")
            
            desc = w.get("description", "No description")
            ctk.CTkLabel(
                info_frame, text=desc, font=Fonts.small(), text_color=Colors.TEXT_MUTED, anchor="w"
            ).pack(fill="x")
            
            # Right side: Status and Button
            right_frame = ctk.CTkFrame(inner, fg_color="transparent")
            right_frame.pack(side="right")
            
            if w["is_locked"]:
                ctk.CTkLabel(
                    right_frame, text="Currently Hosted", font=Fonts.tiny(), text_color=Colors.STATUS_LOCKED
                ).pack(side="left", padx=Spacing.MD)
            else:
                ctk.CTkLabel(
                    right_frame, text="Available", font=Fonts.tiny(), text_color=Colors.STATUS_AVAILABLE
                ).pack(side="left", padx=Spacing.MD)
            
            is_selected = w["id"] == self.config.selected_world_id
            btn_text = "Selected" if is_selected else "Select"
            variant = "success" if is_selected else "primary"
            
            btn = ActionButton(
                right_frame, text=btn_text, variant=variant, 
                command=lambda wid=w["id"]: self._select_world(wid)
            )
            btn.pack(side="right")
            if is_selected:
                btn.configure(state="disabled")
                
            # If owner, show Edit and Delete buttons
            is_owner = w.get("created_by") == self.config.user_id
            if is_owner:
                edit_btn = ActionButton(
                    right_frame, text="Edit", variant="secondary", 
                    command=lambda c_w=w: self._show_edit_dialog(c_w)
                )
                edit_btn.pack(side="right", padx=(0, Spacing.SM))
                
                del_btn = ActionButton(
                    right_frame, text="Delete", variant="danger", 
                    command=lambda wid=w["id"]: self._delete_world(wid)
                )
                del_btn.pack(side="right", padx=(0, Spacing.SM))

    def _delete_world(self, world_id: str):
        # Confirmation dialog could be added here, but for simplicity we'll just delete
        if self.config.selected_world_id == world_id:
            self.config.selected_world_id = ""
            self.config.world_guid = ""
            self.config.save()
            
        res = self.api.delete_world(world_id)
        if res.get("error"):
            self.toast.show(res.get("message", "Failed to delete world"), "error")
        else:
            self.toast.show("World deleted", "success")
            self.refresh()

    def _show_edit_dialog(self, world: dict):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Edit World")
        dialog.geometry("400x350")
        dialog.attributes("-topmost", True)
        
        # Center dialog
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() // 2) - 200
        y = self.winfo_rooty() + (self.winfo_height() // 2) - 175
        dialog.geometry(f"+{x}+{y}")
        
        dialog.grab_set()
        
        frame = ctk.CTkFrame(dialog, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.LG)
        
        ctk.CTkLabel(frame, text="Name").pack(anchor="w")
        name_entry = ctk.CTkEntry(frame, width=300)
        name_entry.insert(0, world.get("name", ""))
        name_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        ctk.CTkLabel(frame, text="Description").pack(anchor="w")
        desc_entry = ctk.CTkEntry(frame, width=300)
        desc_entry.insert(0, world.get("description", ""))
        desc_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        ctk.CTkLabel(frame, text="Palworld GUID").pack(anchor="w")
        guid_entry = ctk.CTkEntry(frame, width=300)
        guid_entry.insert(0, world.get("world_guid", ""))
        guid_entry.pack(fill="x", pady=(0, Spacing.XL))
        
        def submit():
            name = name_entry.get().strip()
            desc = desc_entry.get().strip()
            guid = guid_entry.get().strip()
            
            res = self.api.update_world(world["id"], name=name, description=desc, world_guid=guid)
            if res.get("error"):
                self.toast.show(res.get("message"), "error")
            else:
                self.toast.show("World updated", "success")
                dialog.destroy()
                self.refresh()
                
        ActionButton(frame, text="Save Changes", command=submit).pack(fill="x")

    def _select_world(self, world_id: str):
        """Set as active world."""
        self.config.selected_world_id = world_id
        
        # We also need to set the GUID if we know it
        world = next((w for w in self._worlds if w["id"] == world_id), None)
        if world and world.get("world_guid"):
            self.config.world_guid = world.get("world_guid")
            
        self.config.save()
        self.toast.show("World selected")
        self.on_world_selected()
        self.refresh()

    def _show_create_dialog(self):
        """Simple dialog to create a new world."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Create New World")
        dialog.geometry("400x350")
        dialog.attributes("-topmost", True)
        
        # Center dialog
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() // 2) - 200
        y = self.winfo_rooty() + (self.winfo_height() // 2) - 175
        dialog.geometry(f"+{x}+{y}")
        
        dialog.grab_set()
        
        frame = ctk.CTkFrame(dialog, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.LG)
        
        ctk.CTkLabel(frame, text="Name").pack(anchor="w")
        name_entry = ctk.CTkEntry(frame, width=300)
        name_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        ctk.CTkLabel(frame, text="Description").pack(anchor="w")
        desc_entry = ctk.CTkEntry(frame, width=300)
        desc_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        ctk.CTkLabel(frame, text="Palworld GUID (Optional)").pack(anchor="w")
        guid_entry = ctk.CTkEntry(frame, width=300)
        guid_entry.pack(fill="x", pady=(0, Spacing.XL))
        
        def submit():
            name = name_entry.get().strip()
            desc = desc_entry.get().strip()
            guid = guid_entry.get().strip()
            
            if not name:
                self.toast.show("Name is required", "warning")
                return
                
            res = self.api.create_world(name, desc, guid)
            if res.get("error"):
                self.toast.show(res.get("message"), "error")
            else:
                self.toast.show("World created successfully", "success")
                dialog.destroy()
                self.refresh()
                
        ActionButton(frame, text="Create", command=submit).pack(fill="x")
