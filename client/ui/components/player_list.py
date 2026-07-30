"""Player list component — displays online/offline players."""

import customtkinter as ctk
from client.ui.theme import Colors, Fonts, Spacing


class PlayerListItem(ctk.CTkFrame):
    """A single player entry in the list."""

    def __init__(self, parent, username: str, role: str = "member", is_online: bool = False, is_host: bool = False, **kwargs):
        super().__init__(parent, fg_color="transparent", height=36, **kwargs)

        self.pack_propagate(False)

        # Status dot
        dot_color = Colors.STATUS_HOSTING if is_host else (
            Colors.STATUS_ONLINE if is_online else Colors.STATUS_OFFLINE
        )
        dot = ctk.CTkFrame(self, width=8, height=8, corner_radius=4, fg_color=dot_color)
        dot.pack(side="left", padx=(Spacing.SM, Spacing.SM))

        # Username
        name_label = ctk.CTkLabel(
            self,
            text=username,
            font=Fonts.body(),
            text_color=Colors.TEXT_PRIMARY,
            anchor="w",
        )
        name_label.pack(side="left", fill="x", expand=True)

        # Role badge
        if role == "owner":
            badge = ctk.CTkLabel(
                self,
                text="OWNER",
                font=Fonts.tiny(),
                text_color=Colors.ACCENT_SECONDARY,
                fg_color=Colors.BG_INPUT,
                corner_radius=4,
                width=50,
                height=20,
            )
            badge.pack(side="right", padx=Spacing.SM)

        if is_host:
            host_badge = ctk.CTkLabel(
                self,
                text="HOST",
                font=Fonts.tiny(),
                text_color=Colors.STATUS_HOSTING,
                fg_color=Colors.BG_INPUT,
                corner_radius=4,
                width=42,
                height=20,
            )
            host_badge.pack(side="right", padx=Spacing.SM)


class PlayerList(ctk.CTkFrame):
    """A scrollable list of players."""

    def __init__(self, parent, **kwargs):
        super().__init__(
            parent,
            fg_color=Colors.BG_CARD,
            border_color=Colors.BORDER,
            border_width=1,
            corner_radius=10,
            **kwargs,
        )

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=Spacing.LG, pady=(Spacing.MD, Spacing.XS))

        ctk.CTkLabel(
            header,
            text="PLAYERS",
            font=Fonts.tiny(),
            text_color=Colors.TEXT_MUTED,
            anchor="w",
        ).pack(side="left")

        self._count_label = ctk.CTkLabel(
            header,
            text="0",
            font=Fonts.tiny(),
            text_color=Colors.TEXT_MUTED,
        )
        self._count_label.pack(side="right")

        # Scrollable content
        self._scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            scrollbar_button_color=Colors.BORDER,
            scrollbar_button_hover_color=Colors.BORDER_LIGHT,
        )
        self._scroll.pack(fill="both", expand=True, padx=Spacing.SM, pady=(0, Spacing.SM))

        self._items: list[PlayerListItem] = []

    def set_players(self, players: list[dict], host_user_id: str = ""):
        """
        Update the player list.
        Each player dict: { "user_id": str, "username": str, "role": str }
        """
        # Clear existing
        for item in self._items:
            item.destroy()
        self._items.clear()

        for p in players:
            is_host = p.get("user_id", "") == host_user_id and host_user_id != ""
            item = PlayerListItem(
                self._scroll,
                username=p.get("username", "Unknown"),
                role=p.get("role", "member"),
                is_online=p.get("is_online", False),
                is_host=is_host,
            )
            item.pack(fill="x", pady=1)
            self._items.append(item)

        self._count_label.configure(text=str(len(players)))

    def clear(self):
        """Clear all players."""
        for item in self._items:
            item.destroy()
        self._items.clear()
        self._count_label.configure(text="0")
