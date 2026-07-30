"""Settings Frame."""

import customtkinter as ctk

from client.config import ClientConfig
from client.ui.theme import Colors, Fonts, Spacing, create_card
from client.ui.components.action_button import ActionButton


class SettingsFrame(ctk.CTkFrame):
    """Client settings and configuration."""

    def __init__(self, parent, config: ClientConfig, toast_manager, on_logout):
        super().__init__(parent, fg_color="transparent")
        
        self.config = config
        self.toast = toast_manager
        self.on_logout = on_logout
        
        self._build_ui()

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", pady=(0, Spacing.LG))
        
        ctk.CTkLabel(
            header, text="Settings", font=Fonts.heading()
        ).pack(side="left")
        
        # Container
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        
        # Palworld Save Directory
        path_card = create_card(scroll)
        path_card.pack(fill="x", pady=(0, Spacing.LG))
        
        p_inner = ctk.CTkFrame(path_card, fg_color="transparent")
        p_inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
        
        ctk.CTkLabel(p_inner, text="Palworld Save Directory", font=Fonts.subheading()).pack(anchor="w")
        ctk.CTkLabel(
            p_inner, text="The folder containing your Palworld co-op saves.", 
            font=Fonts.small(), text_color=Colors.TEXT_MUTED
        ).pack(anchor="w", pady=(0, Spacing.SM))
        
        self.path_entry = ctk.CTkEntry(p_inner, width=500, fg_color=Colors.BG_INPUT)
        self.path_entry.insert(0, self.config.palworld_save_dir)
        self.path_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        ActionButton(p_inner, text="Detect Automatically", variant="secondary", command=self._detect_path).pack(anchor="w")
        
        # World GUID Override
        guid_card = create_card(scroll)
        guid_card.pack(fill="x", pady=(0, Spacing.LG))
        
        g_inner = ctk.CTkFrame(guid_card, fg_color="transparent")
        g_inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
        
        ctk.CTkLabel(g_inner, text="Current World GUID", font=Fonts.subheading()).pack(anchor="w")
        ctk.CTkLabel(
            g_inner, text="The specific folder name for this world's save files.", 
            font=Fonts.small(), text_color=Colors.TEXT_MUTED
        ).pack(anchor="w", pady=(0, Spacing.SM))
        
        self.guid_entry = ctk.CTkEntry(g_inner, width=500, fg_color=Colors.BG_INPUT)
        self.guid_entry.insert(0, self.config.world_guid)
        self.guid_entry.pack(fill="x", pady=(0, Spacing.MD))
        
        # Account
        acc_card = create_card(scroll)
        acc_card.pack(fill="x", pady=(0, Spacing.LG))
        
        a_inner = ctk.CTkFrame(acc_card, fg_color="transparent")
        a_inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)
        
        ctk.CTkLabel(a_inner, text="Account", font=Fonts.subheading()).pack(anchor="w")
        ctk.CTkLabel(
            a_inner, text=f"Logged in as: {self.config.username}", 
            font=Fonts.body()
        ).pack(anchor="w", pady=(Spacing.SM, Spacing.MD))
        
        ActionButton(a_inner, text="Logout", variant="danger", command=self._logout).pack(anchor="w")
        
        # Save Button at bottom
        save_frame = ctk.CTkFrame(self, fg_color="transparent")
        save_frame.pack(fill="x", pady=Spacing.LG)
        ActionButton(save_frame, text="Save Settings", command=self._save_settings).pack(side="right")

    def _detect_path(self):
        import os
        # 1. Try Steam path
        steam_path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Pal", "Saved", "SaveGames")
        
        # 2. Try Xbox/Game Pass path
        xbox_packages_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages")
        xbox_path = ""
        try:
            if os.path.exists(xbox_packages_dir):
                for folder in os.listdir(xbox_packages_dir):
                    if "PocketpairInc.Palworld" in folder:
                        potential_path = os.path.join(xbox_packages_dir, folder, "SystemAppData")
                        if os.path.exists(os.path.join(potential_path, "wgs")):
                            xbox_path = potential_path
                            break
        except OSError:
            pass

        if os.path.exists(steam_path):
            self.path_entry.delete(0, "end")
            self.path_entry.insert(0, steam_path)
            self.toast.show("Detected Steam save path", "success")
        elif xbox_path:
            self.path_entry.delete(0, "end")
            self.path_entry.insert(0, xbox_path)
            self.toast.show("Detected Xbox/Game Pass save path", "success")
        else:
            self.toast.show("Could not detect Palworld installation", "error")

    def _save_settings(self):
        self.config.palworld_save_dir = self.path_entry.get().strip()
        self.config.world_guid = self.guid_entry.get().strip()
        self.config.save()
        self.toast.show("Settings saved successfully", "success")

    def _logout(self):
        self.config.clear_auth()
        self.on_logout()
