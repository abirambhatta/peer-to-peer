# HostSwap

Share one game world with your friends. Whoever starts first hosts. When they're done, the world is uploaded, so anyone can host it next time.

Version 0.1.0 · Windows

## How it works

1. You click **Host**.
2. HostSwap downloads the newest world from your group's cloud storage.
3. It starts the game or server and shows the join address.
4. When you close it, the world is uploaded for the next person.

Only one person can host at a time. If someone else is already hosting, HostSwap shows their join address instead.

## Games

- Minecraft (Java server)
- Palworld (Dedicated Server)
- Valheim
- Any other game: add it in the app

## Quick start

1. One friend creates a free Cloudflare R2 bucket and enters it in **Settings**.
2. They share the **invite code** privately with the group.
3. Everyone runs `hostswap.exe` and pastes the invite code.

Full setup steps, the optional relay server, and adding games: [docs/GUIDE.md](docs/GUIDE.md)

## Status

Tested: hosting turns between two PCs, crash recovery, rollback, storage, relay.
Not yet tested: a real R2 bucket, real routers (UPnP), and the real games.

## Build

```bash
go test ./...
scripts/build-release.sh 0.1.0
```
