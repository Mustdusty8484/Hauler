# Hauler

Move Roblox assets you own to a new account or group, using official **Open Cloud API keys**. No `.ROBLOSECURITY` cookies, ever.

> **Only use this on assets you own or have permission to move.** Reuploading other people's work violates Roblox's Terms of Service.

Hauler has three parts:

| Part | What it does |
|------|--------------|
| `plugin/Hauler.plugin.lua` | Studio panel: scans your place for asset IDs, then swaps old IDs for new ones |
| `gui.py` | Desktop app: downloads and reuploads assets under the new owner |
| `hauler.py` | Same thing as a command-line tool |

## Download (Windows)

Get **HaulerSetup.exe** from the [latest release](https://github.com/Mustdusty8484/Hauler/releases/latest), run it, and tick "Install the Roblox Studio plugin". No Python needed. (`Hauler.exe` alone and `Hauler.plugin.lua` are there too.) The installer is unsigned, so Windows SmartScreen may warn you on first run; you can always build from source. The app tells you when a newer release is out.

## Usage

1. **Setup page.** Paste your Open Cloud API key, choose the user/group to move assets to, and copy the connection token.
2. **Studio.** Restart Studio, open the **Hauler** panel from the Plugins tab, paste the token, and click **Scan place & send to Hauler**. Allow the HTTP request when Studio asks.
3. **Monitor page.** Watch each asset upload. When the job finishes, the plugin swaps in the new IDs automatically (Ctrl+Z undoes it).

### Sections

The **dashboard** splits your assets into **Images, Audio, and Models**. Flip a section off to leave it out, click **run only this** to do one section at a time, or **Run enabled sections** for everything. The plugin has matching tick-boxes, so you can choose what to send from Studio. Finished assets are remembered, so you can run the other sections later and the plugin can apply results again.

**Animations** show up on the dashboard but can't be moved: Open Cloud doesn't accept them.

No Studio? Use the **batch** page: paste asset IDs and click *add & start*. The new IDs land in `mapping.json`.

Create the API key at <https://create.roblox.com/dashboard/credentials> with **Assets API** (read + write) and **Asset Delivery API** (read).

### From source

```
git clone https://github.com/Mustdusty8484/Hauler.git
cd Hauler
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python gui.py
```

CLI: `python hauler.py --ids ids.txt --group 1234567` (add `--dry-run` to only check downloads). Build the exe with `build.bat`.

## Supported assets

| Type | Status |
|------|--------|
| Images (PNG/JPEG/BMP) | Supported. Use the **Image** asset ID, not the Decal wrapper ID |
| Audio (MP3/OGG) | Supported (subject to Roblox audio privacy and moderation rules) |
| Models (FBX/glTF) | Only if the downloaded file is in one of those formats |
| Animations, Roblox-format meshes | Not supported through Open Cloud; they fail with a clear message |

Open Cloud capabilities change, so check the [official docs](https://create.roblox.com/docs/cloud) if something stops working.

## Safety

- `.env`, `mapping.json`, and `ids.json` are git-ignored. Never commit your API key; if you do, revoke it immediately.
- The GUI never saves your key. Uploads go through Roblox moderation and can be rejected.

## License

MIT
