# HostSwap

**One shared game world for your group. Whoever starts first hosts.** When they finish, the world is uploaded, so tomorrow anyone else can host it. Nobody has to wait for "the host friend" again.

Version 0.1.0 · 2026-11-23 · Windows

---

## How it works

```
 Shared cloud storage (your group's R2 bucket)
 ├─ lock.json      who is hosting right now + the address to join
 ├─ latest.json    which world version is newest
 └─ versions/      the last 10 world versions (zip), for rollback

 You click Host ─► lock is free? ─► take it (atomic: two people can't both win)
                    │                 ─► download newest world (your old copy is backed up, never deleted)
                    │                 ─► open router ports (UPnP) and/or connect to the relay
                    │                 ─► start the server / game, publish join address
                    │                 ─► every 15 min: mid-session backup
                    │                 ─► game closed ─► upload world ─► free the lock
                    └─ someone else is hosting ─► shows "Rahul is hosting, join at 1.2.3.4:25565 [Copy]"
```

- **Crash-safe:** the host's app sends a heartbeat every 30 s. If the PC dies, the lock goes stale after 3 minutes and someone else can **Take over**. When the crashed PC starts HostSwap again, it offers to upload what it had. If someone already took over, that upload is stored as a *conflict copy* instead of overwriting their world.
- **Nothing is deleted locally:** before downloading the shared world, HostSwap moves your existing copy to `%APPDATA%\HostSwap\local-backups\`.
- **Any game:** all game knowledge lives in *game profiles* (save folder, program, ports). Three are built in, and you can add any game from the app. Profiles are shared with the whole group.

## Built-in games

| Game | How it's hosted | Notes |
|---|---|---|
| Minecraft (Java server) | `server.jar` started by HostSwap | Clean stop via the console `stop` command; backups use `save-off`/`save-all`. Everyone needs the same server .jar version. |
| Palworld (Dedicated Server) | `PalServer.exe` started by HostSwap | Uses the free dedicated server, **not** in-game co-op (co-op ties the host's character to a special ID that breaks when the host changes). Test one hand-off with a backup first; some guides report players being asked to make a new character after a world moves. |
| Valheim | Host from the game menu; friends join through Steam | World must be a *Local* save, not Steam Cloud. Characters stay on each player's PC. |

Anything else: **+ Add any game** (see below).

---

## Setup (one friend, once): about 15 minutes

### 1. Shared storage: Cloudflare R2
1. Create a Cloudflare account → **R2 Object Storage** → **Create bucket** (e.g. `our-worlds`). Cloudflare may ask for a payment method to enable R2. R2 has a free tier; check Cloudflare's current R2 pricing page for limits.
2. R2 → **Manage API tokens** → **Create API token** → permission **Object Read & Write**, limited to **that bucket only**.
3. Copy: **Access Key ID**, **Secret Access Key**, and the **S3 endpoint** `https://<account-id>.r2.cloudflarestorage.com`.
4. Open HostSwap → **Settings** → fill in the storage fields → **Save & test storage**. The test also checks the "safe lock" feature the app depends on.

### 2. Invite your friends
Settings → **Show invite code** → send it **privately** (DM, not a public server). It contains the storage key and relay token, so anyone holding it can read and write your worlds.
Friends: run `hostswap.exe` → **I have an invite code** → paste it.

### 3. Each friend, per game: "Set up on this PC"
Paths differ per PC (e.g. where your Minecraft server folder is), so each game card has a short setup form.

### 4. (Recommended) The relay, so friends can always connect
Many home internet connections can't accept incoming connections (UPnP off, double router, or carrier-grade NAT). The relay fixes that, and the join address **never changes**, whoever hosts.

You need one small always-on Linux server with a public IP (any cheap VPS works):

```bash
# on the server (example for x86_64 Linux)
FRP=0.72.0
curl -fsSLO https://github.com/fatedier/frp/releases/download/v$FRP/frp_${FRP}_linux_amd64.tar.gz
tar xzf frp_${FRP}_linux_amd64.tar.gz
sudo install frp_${FRP}_linux_amd64/frps /usr/local/bin/frps
sudo useradd -r -s /usr/sbin/nologin frps
sudo mkdir -p /etc/frp && sudo cp relay/frps.toml /etc/frp/frps.toml   # from this folder
sudo sed -i "s/CHANGE-ME-TO-A-LONG-RANDOM-TOKEN/$(openssl rand -hex 24)/" /etc/frp/frps.toml
sudo chown frps:frps /etc/frp/frps.toml && sudo chmod 600 /etc/frp/frps.toml
sudo cp relay/frps.service /etc/systemd/system/ && sudo systemctl enable --now frps
sudo grep auth.token /etc/frp/frps.toml        # put this token in HostSwap Settings
```

Open in the server's firewall / cloud security group: **7000/tcp** (HostSwap ↔ relay) and each game port (Minecraft **25565/tcp**, Palworld **8211/udp**). To add a game, add its port to `allowPorts` in `frps.toml` and restart: `sudo systemctl restart frps`.

In HostSwap Settings: tick **Use the group's relay**, set the server address, port `7000` and the token, then share a fresh invite code.

---

## Adding any game

**+ Add any game** and fill in:

| Field | Example (dedicated server) | Example (host from game menu) |
|---|---|---|
| Save folder | `{server_dir}` | `{USERPROFILE}/AppData/LocalLow/Studio/Game/Saves` |
| Files/folders to share | `world` | `MyWorld.sav` |
| Program to start | `{server_dir}/Server.exe` | `steam://rungameid/<APPID>` |
| Process names to watch | *(not needed)* | `Game.exe` |
| Ports | `27015/udp` | *(none: friends join via Steam)* |

Anything in `{curly_braces}` that isn't built in (`{USERPROFILE}`, `{APPDATA}`, `{LOCALAPPDATA}`, `{HOME}`) becomes a **"Set up on this PC"** field for each friend.

**Games that won't work well:**
- Saves tied to the host's account. Palworld co-op is the known example; use the game's dedicated server instead.
- Saves that are encrypted or locked to one PC or account.
- Online-only games whose world lives on the publisher's servers.
- Steam Cloud saves, which can fight with HostSwap. Switch the world to a local save.

---

## Things to know

- **Windows SmartScreen** will warn about an unrecognized app (the .exe is unsigned): *More info → Run anyway*. Some antivirus tools flag `frpc.exe`, because the same tunneling tool is also misused by attackers. It's the official frp release, checked against its published checksums at build time.
- HostSwap runs **in your browser** at `http://127.0.0.1:47615`. It has no console window. Run `hostswap.exe` again to reopen the page, and use **Quit** in the page to exit.
- **Don't play the shared world outside HostSwap.** If you do, HostSwap notices and backs up your local copy before replacing it, but those changes won't reach your friends.
- Single uploads are limited to 5 GB per world version.
- Game terms of service: running your own server for friends is normal for these games, but check each game's rules.

## Files on your PC

`%APPDATA%\HostSwap\`: `config.json` (settings, including storage keys, readable only by you), `local-backups\`, `logs\` (server output per session), `hostswap.log`.

---

## For developers

```bash
go test ./...                       # unit + end-to-end (two simulated friends taking turns)
go test -race ./...
scripts/build-release.sh 0.1.0      # → dist/HostSwap-0.1.0-windows-amd64.zip

# against a real bucket (R2 or MinIO); writes under a unique prefix and cleans up
HOSTSWAP_S3_ENDPOINT=https://<acct>.r2.cloudflarestorage.com HOSTSWAP_S3_BUCKET=... \
HOSTSWAP_S3_ACCESS_KEY=... HOSTSWAP_S3_SECRET_KEY=... go test ./internal/store ./internal/app -run S3 -v

# relay with real frp binaries
HOSTSWAP_FRP_DIR=/path/to/frp_0.72.0_linux_amd64 go test ./internal/netw -run Relay -v
```

| Package | Job |
|---|---|
| `internal/store` | S3/R2 + local-folder storage with conditional (compare-and-swap) writes |
| `internal/lock` | Who hosts: CAS lock with heartbeat, stale detection, takeover |
| `internal/saves` | Zip/unzip saves, content fingerprint, safe restore with backup |
| `internal/profile` | Game profiles + built-ins (`builtin/*.json`) |
| `internal/netw` | UPnP port opening, frp relay |
| `internal/proc` | Start game/server, console commands, wait for exit |
| `internal/specs` | RAM / CPU / disk / upload checks |
| `internal/app` | The hosting session (lock → download → network → launch → upload → release), crash recovery, rollback |
| `internal/web` | Local UI (127.0.0.1 only, per-run token) |

See `docs/handovers/` for what has and hasn't been verified.
