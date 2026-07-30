"""Action button component — styled buttons for main actions."""

import customtkinter as ctk
from client.ui.theme import Colors, Fonts


class ActionButton(ctk.CTkButton):
    """A styled action button (primary, secondary, success, danger)."""

    def __init__(
        self,
        parent,
        text: str,
        command=None,
        variant: str = "primary",
        icon: str = "",
        **kwargs,
    ):
        # Configure colors based on variant
        if variant == "primary":
            fg_color = Colors.BTN_PRIMARY_BG
            hover_color = Colors.BTN_PRIMARY_HOVER
            text_color = Colors.TEXT_PRIMARY
        elif variant == "success":
            fg_color = Colors.BTN_SUCCESS_BG
            hover_color = Colors.BTN_SUCCESS_HOVER
            text_color = Colors.BG_DARKEST
        elif variant == "danger":
            fg_color = Colors.BTN_DANGER_BG
            hover_color = Colors.BTN_DANGER_HOVER
            text_color = Colors.TEXT_PRIMARY
        elif variant == "secondary":
            fg_color = Colors.BTN_SECONDARY_BG
            hover_color = Colors.BTN_SECONDARY_HOVER
            text_color = Colors.TEXT_PRIMARY
        else:
            fg_color = Colors.BTN_PRIMARY_BG
            hover_color = Colors.BTN_PRIMARY_HOVER
            text_color = Colors.TEXT_PRIMARY

        # Add icon to text if provided
        display_text = f"{icon}  {text}" if icon else text

        super().__init__(
            parent,
            text=display_text,
            command=command,
            fg_color=fg_color,
            hover_color=hover_color,
            text_color=text_color,
            font=Fonts.body_bold(),
            corner_radius=8,
            height=40,
            **kwargs,
        )

    def set_loading(self, is_loading: bool, loading_text: str = "Loading..."):
        """Toggle loading state (disables button)."""
        if is_loading:
            self.configure(state="disabled", text=loading_text)
        else:
            self.configure(state="normal")
