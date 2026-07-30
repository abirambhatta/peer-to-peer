"""Entry point for the PalShare Desktop Client."""

from client.app import PalShareApp

if __name__ == "__main__":
    app = PalShareApp()
    app.mainloop()
