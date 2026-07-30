"""Status card component — displays a labeled status value with an indicator."""

import customtkinter as ctk
from client.ui.theme import Colors, Fonts, Spacing


class StatusCard(ctk.CTkFrame):
    """A compact status display card with label, value, and optional status dot."""

    def __init__(
        self,
        parent,
        label: str,
        value: str = "—",
        status_color: str = "",
        icon: str = "",
        **kwargs,
    ):
        super().__init__(
            parent,
            fg_color=Colors.BG_CARD,
            border_color=Colors.BORDER,
            border_width=1,
            corner_radius=10,
            **kwargs,
        )

        self._label_text = label
        self._value_text = value
        self._status_color = status_color

        # Inner padding
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.MD)

        # Header row (icon + label)
        header = ctk.CTkFrame(inner, fg_color="transparent")
        header.pack(fill="x", anchor="w")

        if icon:
            icon_label = ctk.CTkLabel(
                header,
                text=icon,
                font=("Segoe UI", 14),
                text_color=Colors.TEXT_MUTED,
            )
            icon_label.pack(side="left", padx=(0, Spacing.XS))

        self._label = ctk.CTkLabel(
            header,
            text=label.upper(),
            font=Fonts.tiny(),
            text_color=Colors.TEXT_MUTED,
            anchor="w",
        )
        self._label.pack(side="left")

        # Status dot (optional)
        if status_color:
            self._dot = ctk.CTkFrame(
                header,
                width=8,
                height=8,
                corner_radius=4,
                fg_color=status_color,
            )
            self._dot.pack(side="right")
        else:
            self._dot = None

        # Value
        self._value_label = ctk.CTkLabel(
            inner,
            text=value,
            font=Fonts.subheading(),
            text_color=Colors.TEXT_PRIMARY,
            anchor="w",
        )
        self._value_label.pack(fill="x", anchor="w", pady=(Spacing.XS, 0))

    def set_value(self, value: str):
        """Update the displayed value."""
        self._value_text = value
        self._value_label.configure(text=value)

    def set_status_color(self, color: str):
        """Update the status indicator color."""
        if self._dot:
            self._dot.configure(fg_color=color)
        self._status_color = color

    def set_value_color(self, color: str):
        """Update the value text color."""
        self._value_label.configure(text_color=color)
