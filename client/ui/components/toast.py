"""Toast notification system."""

import customtkinter as ctk
from client.ui.theme import Colors, Fonts, Spacing


class ToastNotification(ctk.CTkFrame):
    """A transient toast notification that appears and fades out."""

    def __init__(self, parent, message: str, type: str = "info", duration_ms: int = 3000):
        # Determine colors
        if type == "success":
            border_color = Colors.STATUS_ONLINE
            icon = "✓"
        elif type == "error":
            border_color = Colors.STATUS_LOCKED
            icon = "✕"
        elif type == "warning":
            border_color = Colors.STATUS_SYNCING
            icon = "!"
        else:
            border_color = Colors.ACCENT_PRIMARY
            icon = "i"

        super().__init__(
            parent,
            fg_color=Colors.BG_CARD,
            border_color=border_color,
            border_width=2,
            corner_radius=8,
        )

        self._parent = parent
        self._duration_ms = duration_ms

        # Content
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=Spacing.LG, pady=Spacing.SM)

        # Icon
        ctk.CTkLabel(
            inner,
            text=icon,
            font=Fonts.body_bold(),
            text_color=border_color,
        ).pack(side="left", padx=(0, Spacing.MD))

        # Message
        ctk.CTkLabel(
            inner,
            text=message,
            font=Fonts.body(),
            text_color=Colors.TEXT_PRIMARY,
        ).pack(side="left")

        # Placement will be handled by ToastManager

    def start_timer(self, callback):
        """Start the auto-dismiss timer."""
        self.after(self._duration_ms, callback)


class ToastManager:
    """Manages displaying toast notifications on a root window."""

    def __init__(self, root: ctk.CTk):
        self.root = root
        self._current_toast = None

    def show(self, message: str, type: str = "info", duration_ms: int = 3000):
        """Show a toast notification."""
        # Dismiss existing
        if self._current_toast:
            self._current_toast.destroy()
            self._current_toast = None

        # Create new
        self._current_toast = ToastNotification(self.root, message, type, duration_ms)
        
        # Position at top right
        self._current_toast.place(relx=1.0, rely=0.0, x=-20, y=20, anchor="ne")
        
        # Bring to front
        self._current_toast.lift()

        # Start dismiss timer
        self._current_toast.start_timer(self._dismiss)

    def _dismiss(self):
        """Dismiss current toast."""
        if self._current_toast:
            self._current_toast.destroy()
            self._current_toast = None
