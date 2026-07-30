"""Login and Registration Frame."""

import customtkinter as ctk

from client.api_client import APIClient
from client.config import ClientConfig
from client.ui.theme import Colors, Fonts, Spacing, create_card
from client.ui.components.action_button import ActionButton


class LoginFrame(ctk.CTkFrame):
    """Handles user authentication and server connection."""

    def __init__(self, parent, config: ClientConfig, api: APIClient, toast_manager, on_login_success):
        super().__init__(parent, fg_color="transparent")
        
        self.config = config
        self.api = api
        self.toast = toast_manager
        self.on_login_success = on_login_success
        
        self.pack_propagate(False)
        self._build_ui()
        
        # Try to auto-login if token exists
        if self.config.is_authenticated():
            self.after(50, self._check_token)

    def _build_ui(self):
        """Build the login UI."""
        # Centered container
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.place(relx=0.5, rely=0.5, anchor="center")
        
        # Logo/Title
        ctk.CTkLabel(
            container, 
            text="PalShare", 
            font=Fonts.logo(),
            text_color=Colors.ACCENT_PRIMARY
        ).pack(pady=(0, Spacing.XS))
        
        ctk.CTkLabel(
            container, 
            text="Shared World Manager", 
            font=Fonts.body(),
            text_color=Colors.TEXT_MUTED
        ).pack(pady=(0, Spacing.XL))
        
        # Login Card
        card = create_card(container, width=400)
        card.pack(fill="both", expand=True)
        
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=Spacing.XL, pady=Spacing.XL)
        
        # Server URL
        ctk.CTkLabel(inner, text="SERVER URL", font=Fonts.tiny(), text_color=Colors.TEXT_MUTED).pack(anchor="w")
        self.server_entry = ctk.CTkEntry(
            inner, 
            height=40, 
            fg_color=Colors.BG_INPUT, 
            border_color=Colors.BORDER,
            text_color=Colors.TEXT_PRIMARY
        )
        self.server_entry.insert(0, self.config.server_url)
        self.server_entry.pack(fill="x", pady=(Spacing.XS, Spacing.MD))
        
        # Username
        ctk.CTkLabel(inner, text="USERNAME", font=Fonts.tiny(), text_color=Colors.TEXT_MUTED).pack(anchor="w")
        self.username_entry = ctk.CTkEntry(
            inner, 
            height=40, 
            fg_color=Colors.BG_INPUT, 
            border_color=Colors.BORDER,
            text_color=Colors.TEXT_PRIMARY
        )
        self.username_entry.pack(fill="x", pady=(Spacing.XS, Spacing.MD))
        
        # Password
        ctk.CTkLabel(inner, text="PASSWORD", font=Fonts.tiny(), text_color=Colors.TEXT_MUTED).pack(anchor="w")
        self.password_entry = ctk.CTkEntry(
            inner, 
            height=40, 
            show="*",
            fg_color=Colors.BG_INPUT, 
            border_color=Colors.BORDER,
            text_color=Colors.TEXT_PRIMARY
        )
        self.password_entry.pack(fill="x", pady=(Spacing.XS, Spacing.XL))
        
        # Buttons
        btn_frame = ctk.CTkFrame(inner, fg_color="transparent")
        btn_frame.pack(fill="x")
        
        self.login_btn = ActionButton(
            btn_frame, 
            text="Login", 
            command=self._on_login,
        )
        self.login_btn.pack(side="left", fill="x", expand=True, padx=(0, Spacing.SM))
        
        self.register_btn = ActionButton(
            btn_frame, 
            text="Register", 
            variant="secondary",
            command=self._on_register,
        )
        self.register_btn.pack(side="left", fill="x", expand=True)

    def _check_token(self):
        """Verify existing token."""
        self.api.set_base_url(self.config.server_url)
        self.api.set_token(self.config.access_token)
        
        self.login_btn.set_loading(True, "Connecting...")
        
        res = self.api.get_me()
        
        self.login_btn.set_loading(False)
        
        if not res.get("error"):
            # Token valid
            self.on_login_success()
        else:
            # Token invalid
            self.config.clear_auth()
            self.api.set_token("")

    def _get_inputs(self):
        url = self.server_entry.get().strip()
        username = self.username_entry.get().strip()
        password = self.password_entry.get()
        return url, username, password

    def _on_login(self):
        url, username, password = self._get_inputs()
        if not url or not username or not password:
            self.toast.show("Please fill all fields", type="warning")
            return
            
        self.api.set_base_url(url)
        self.login_btn.set_loading(True)
        
        res = self.api.login(username, password)
        
        self.login_btn.set_loading(False)
        
        if res.get("error"):
            self.toast.show(res.get("message", "Login failed"), type="error")
        else:
            self._handle_auth_success(url, res)

    def _on_register(self):
        url, username, password = self._get_inputs()
        if not url or not username or not password:
            self.toast.show("Please fill all fields", type="warning")
            return
            
        if len(password) < 4:
            self.toast.show("Password must be at least 4 characters", type="warning")
            return
            
        self.api.set_base_url(url)
        self.register_btn.set_loading(True)
        
        res = self.api.register(username, password)
        
        self.register_btn.set_loading(False)
        
        if res.get("error"):
            self.toast.show(res.get("message", "Registration failed"), type="error")
        else:
            self.toast.show("Registration successful!", type="success")
            self._handle_auth_success(url, res)

    def _handle_auth_success(self, url: str, res: dict):
        self.config.server_url = url
        self.config.access_token = res["access_token"]
        self.config.user_id = res["user_id"]
        self.config.username = res["username"]
        self.config.save()
        
        self.api.set_token(res["access_token"])
        self.on_login_success()
