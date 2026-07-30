# PalShare — Shared Host Launcher for Palworld

PalShare is a 100% free, open-source desktop application that allows a group of friends to share ownership of a Palworld co-op world without needing a dedicated server or subscription.

The application manages host locking, save synchronization, and conflict prevention. Any friend can become the host when nobody else is playing, and saves are automatically synced when they start and stop playing.

## Features

- **Host Locking**: Ensures only one person can host at a time to prevent conflicts.
- **Auto Save Sync**: Automatically downloads the latest save before hosting and uploads it after closing the game.
- **Game Detection**: Automatically detects when Palworld (Steam or Xbox/StreamRip) starts and stops, and waits for saves to finish writing before uploading.
- **Cloud Backups**: Keeps a version history of saves so you can restore a previous state if something goes wrong.
- **Premium Dark UI**: Built with CustomTkinter for a fast, modern native feel.
- **100% Free**: Uses a lightweight Python FastAPI server and SQLite. No cloud subscriptions needed.

---

## How It Works

PalShare has two parts:
1. **The Server**: Runs on ONE person's computer (the "Host"). This stores the central database and all the save file backups.
2. **The Client**: The desktop app that EVERYONE (including the Host) runs. It talks to the Server to claim the "lock" and download the save files directly into the player's local Palworld save directory. 

Because we don't use paid cloud servers, you connect to the Server using **Tailscale**—a free, secure virtual network that links your friends' computers directly to yours.

---

## Complete Setup Guide

### Phase 1: Setup Tailscale (Everyone)
1. Go to [Tailscale.com](https://tailscale.com) and create an account.
2. Download and install Tailscale on your computer.
3. Log in. Tailscale will give your computer a permanent IP address that looks like `100.X.X.X`. 
4. Invite your friends to your Tailscale network (or just share the login). Once they install it, their computers can talk to yours securely.

### Phase 2: Start the Server (Only the Host)
*(Note: You must have Python 3.12 installed)*
1. Open a terminal in the `peer-to-peer` folder.
2. Create your environment and install the required packages:
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
3. Start the server:
   ```powershell
   python scripts\start_server.py
   ```
4. Look at your Tailscale app to find your `100.X.X.X` IP address. Share this IP with your friends.

### Phase 3: Run the Client App (Everyone)
If you built the standalone `.zip` file (`PalShare_Client.zip`):
1. Send the `.zip` to your friends.
2. Everyone extracts it and double-clicks **`PalShare.exe`**.

If you are just running it from the Python scripts:
1. Everyone opens a terminal in `peer-to-peer` and installs the packages (see Phase 2, Step 2).
2. Everyone runs:
   ```powershell
   python scripts\start_client.py
   ```

### Phase 4: Play!
1. **Login**: In the PalShare app, enter `http://100.X.X.X:8000` (using the Host's Tailscale IP) into the Server URL box. Register and Login.
2. **Add World (Host only)**: Go to the Worlds tab, click "Create New World". Paste the exact folder name of your Palworld save (the long string of letters/numbers) into the GUID box. Select the world.
3. **Host**: Go to the Dashboard and click **Host World**.
4. The app will lock the server and automatically download the save file into your local Palworld AppData folder.
5. Launch Palworld and load the co-op world!
6. **Stop**: When you close Palworld, PalShare detects it, zips the save, uploads it to the Server, and unlocks the world for the next friend.
