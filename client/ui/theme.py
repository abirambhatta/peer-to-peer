"""Premium dark theme configuration for the PalShare client."""

import customtkinter as ctk


# ── Color Palette ──

class Colors:
    """Premium dark theme color palette."""

    # Backgrounds
    BG_DARKEST = "#08080c"       # Window background
    BG_DARK = "#0f0f17"          # Main area
    BG_CARD = "#161622"          # Card background
    BG_CARD_HOVER = "#1c1c2e"    # Card hover
    BG_INPUT = "#1a1a28"         # Input fields
    BG_SIDEBAR = "#0c0c14"       # Sidebar

    # Borders
    BORDER = "#252538"
    BORDER_LIGHT = "#2e2e45"
    BORDER_ACCENT = "#6c5ce7"

    # Accent colors
    ACCENT_PRIMARY = "#6c5ce7"     # Purple
    ACCENT_PRIMARY_HOVER = "#7d6ff0"
    ACCENT_SECONDARY = "#00cec9"   # Teal
    ACCENT_SECONDARY_HOVER = "#1ae0db"

    # Status colors
    STATUS_ONLINE = "#00b894"      # Green
    STATUS_OFFLINE = "#636e72"     # Gray
    STATUS_HOSTING = "#e17055"     # Orange-red
    STATUS_SYNCING = "#fdcb6e"     # Amber
    STATUS_AVAILABLE = "#00b894"   # Green
    STATUS_LOCKED = "#d63031"      # Red

    # Text
    TEXT_PRIMARY = "#e8e8f0"       # Bright white
    TEXT_SECONDARY = "#8b8ba0"     # Muted
    TEXT_MUTED = "#5a5a72"         # Very muted
    TEXT_ACCENT = "#a29bfe"        # Light purple

    # Buttons
    BTN_PRIMARY_BG = "#6c5ce7"
    BTN_PRIMARY_HOVER = "#7d6ff0"
    BTN_DANGER_BG = "#d63031"
    BTN_DANGER_HOVER = "#e84142"
    BTN_SUCCESS_BG = "#00b894"
    BTN_SUCCESS_HOVER = "#00d2a8"
    BTN_SECONDARY_BG = "#252538"
    BTN_SECONDARY_HOVER = "#2e2e45"

    # Gradient simulation (for labels/text)
    GRADIENT_START = "#6c5ce7"
    GRADIENT_END = "#00cec9"


# ── Fonts ──

class Fonts:
    """Font configurations."""

    @staticmethod
    def heading():
        return ("Segoe UI", 22, "bold")

    @staticmethod
    def subheading():
        return ("Segoe UI", 16, "bold")

    @staticmethod
    def body():
        return ("Segoe UI", 13)

    @staticmethod
    def body_bold():
        return ("Segoe UI", 13, "bold")

    @staticmethod
    def small():
        return ("Segoe UI", 11)

    @staticmethod
    def small_bold():
        return ("Segoe UI", 11, "bold")

    @staticmethod
    def tiny():
        return ("Segoe UI", 10)

    @staticmethod
    def logo():
        return ("Segoe UI", 26, "bold")

    @staticmethod
    def mono():
        return ("Consolas", 12)


# ── Theme Setup ──

def apply_theme():
    """Apply the PalShare dark theme globally."""
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")


# ── Spacing ──

class Spacing:
    """Consistent spacing values."""
    XS = 4
    SM = 8
    MD = 12
    LG = 16
    XL = 24
    XXL = 32


# ── Helpers ──

def create_card(parent, **kwargs) -> ctk.CTkFrame:
    """Create a styled card frame."""
    card = ctk.CTkFrame(
        parent,
        fg_color=Colors.BG_CARD,
        border_color=Colors.BORDER,
        border_width=1,
        corner_radius=12,
        **kwargs,
    )
    return card


def create_divider(parent) -> ctk.CTkFrame:
    """Create a horizontal divider line."""
    div = ctk.CTkFrame(
        parent, height=1, fg_color=Colors.BORDER, corner_radius=0
    )
    return div
