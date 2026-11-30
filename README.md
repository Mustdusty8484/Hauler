# Hauler

Move Roblox assets you own to a new account or group, using official **Open Cloud API keys**. No `.ROBLOSECURITY` cookies, ever.

> **Only use this on assets you own or have permission to move.** Reuploading other people's work violates Roblox's Terms of Service.

## How it works

1. **Export** (Studio plugin) scans your place for asset IDs and produces a list.
2. **Haul** (`hauler.py`) downloads each asset, uploads it under the new owner, and writes `mapping.json` (old ID -> new ID).
3. **Apply** (Studio plugin) swaps every old ID in the place for the new one.

## Setup

```
git clone <this repo>
cd hauler
python -m venv .venv
.venv\Scripts\activate        # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
```

Create an API key at <https://create.roblox.com/dashboard/credentials> with:
- **Assets API**: read + write
- **Asset Delivery API** (legacy asset access): read

Add your key and the target user **or** group ID to `.env`. Check the key's IP restrictions if requests get rejected.

## Studio plugin

Save `plugin/Hauler.plugin.lua` as a local plugin (right-click it in Explorer > *Save as Local Plugin*; paste it into a Script first if needed).

1. Click **Export**. Copy the Source of `ServerStorage.HaulerExport` into `ids.json`.
2. Run the CLI (below).
3. Click **Apply**. It creates `ServerStorage.HaulerMapping` the first time; paste `mapping.json` into its Source and click **Apply** again. Ctrl+Z undoes it.

## CLI

```
python hauler.py --ids ids.json
python hauler.py --id 123456 --id 789012 --group 1234567
python hauler.py --ids ids.json --dry-run     # check downloads without uploading
```

Reruns skip IDs already in `mapping.json`. Failures are listed in `failed.json`.

## Supported assets

| Type | Status |
|------|--------|
| Images (PNG/JPEG/BMP) | Supported, use the **Image** asset ID, not the Decal wrapper ID |
| Audio (MP3/OGG) | Supported (subject to Roblox audio privacy and moderation rules) |
| Models (FBX/glTF) | Supported only if the downloaded file is in one of those formats |
| Animations, Roblox-format meshes | Not supported through Open Cloud; they fail with a clear message |

Open Cloud capabilities change, so check the [official docs](https://create.roblox.com/docs/cloud) if something stops working.

## Safety

- `.env`, `mapping.json`, and `ids.json` are git-ignored. Never commit your API key; if you do, revoke it immediately.
- Uploads go through Roblox moderation and can be rejected.

## License

MIT
