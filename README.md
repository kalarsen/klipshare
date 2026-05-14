# Klipshare

One-way clipboard sync from a **Linux machine** to a **macOS laptop** via a shared SMB folder.

Copy text, images, or files on Linux — they appear on the Mac clipboard automatically.

## How it works

- **Linux (sender):** tray app that polls the clipboard and writes the content to a configured output folder (your SMB-mounted Mac share).
- **macOS (receiver):** tray app that watches the configured folder for changes and writes the content to the Mac clipboard.

Files are written atomically (`klip.<ext>.tmp` → rename) so the receiver never reads partial data.

---

## Setup

### 1 — macOS: Enable File Sharing

1. Open **System Settings → General → Sharing**.
2. Turn on **File Sharing**.
3. Click the **ⓘ** next to File Sharing and add a shared folder (e.g. `~/klipshare`).
4. Note the SMB address shown (e.g. `smb://192.168.x.x`).

### 2 — Linux: Mount the Mac share

Install `cifs-utils` if not already installed:

```bash
sudo apt install cifs-utils
```

#### Option A — Manual mount (test it first)

```bash
sudo mkdir -p /mnt/klipshare
sudo mount -t cifs //192.168.x.x/klipshare /mnt/klipshare \
    -o username=YOUR_MAC_USER,password=YOUR_MAC_PASSWORD,uid=$(id -u),gid=$(id -g)
```

#### Option B — Persistent mount via `/etc/fstab`

Add a line like this to `/etc/fstab`:

```
//192.168.x.x/klipshare  /mnt/klipshare  cifs  username=YOUR_MAC_USER,password=YOUR_MAC_PASSWORD,uid=1000,gid=1000,iocharset=utf8,_netdev  0  0
```

Then run `sudo mount -a` to apply.

> **Tip:** Store credentials in a separate file (e.g. `/etc/klipshare.creds`) and reference it with `credentials=/etc/klipshare.creds` instead of inlining the password.

---

## Installation

### Requirements

- Python 3.11+
- Linux (sender) or macOS (receiver)

### Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Run

**Linux (sender):**

```bash
source .venv/bin/activate
python main.py
```

**macOS (receiver):**

```bash
source .venv/bin/activate
python main.py
```

On first launch, a Settings dialog will open automatically. Set the folder path and click OK.

- **Linux:** point to your SMB mount point (e.g. `/mnt/klipshare`)
- **macOS:** point to the shared folder (e.g. `~/klipshare`)

---

## Usage

Both apps live in the system tray.

- **Right-click the tray icon** → **Settings…** to change the folder or toggle notifications.
- **Right-click → Quit** to exit.

Copy anything on Linux — text, images, or files — and it will appear on the Mac clipboard within one poll interval (default 500 ms).

---

---

## Building Standalone Executables

### Linux — Executable + .deb package

> Must be run on Linux.

```bash
# Build the standalone executable (dist/klipshare/klipshare)
./build_linux.sh

# Optionally package as a .deb (run after build_linux.sh)
./build_deb.sh              # produces dist/klipshare_0.1.0_amd64.deb
./build_deb.sh 0.2.0        # optional: pass a custom version number
```

Install / uninstall the .deb:

```bash
sudo apt install ./dist/klipshare_0.1.0_amd64.deb
sudo apt remove klipshare
```

The package installs:
- `/usr/lib/klipshare/` — self-contained app bundle
- `/usr/bin/klipshare` — launcher on `$PATH`
- `/usr/share/applications/klipshare.desktop` — application menu entry

### macOS — .app bundle

> Must be run on macOS. PyInstaller does not cross-compile.

```bash
# Build dist/Klipshare.app
./build_app.sh

# Run
open dist/Klipshare.app

# Install system-wide
cp -R dist/Klipshare.app /Applications/
```

**First-launch Gatekeeper note** (unsigned app): if macOS blocks it, run once:

```bash
xattr -cr dist/Klipshare.app
```

---

## Tech Stack

| Layer | Library |
|---|---|
| GUI | PySide6 (Qt) |
| File watching | watchdog |
| Image handling | Pillow |
| Config | platformdirs + JSON |

## Architecture

```
main.py               # Entry point — platform detection
app_linux.py          # Sender: clipboard watcher → folder writer
app_mac.py            # Receiver: folder watcher → clipboard writer
config/store.py       # JSON config via platformdirs
clipboard/watcher.py  # Linux: QTimer-based QClipboard poller
clipboard/writer.py   # macOS: QClipboard writer
folder/writer.py      # Linux: atomic write to shared folder
folder/watcher.py     # macOS: watchdog-based folder watcher
ui/tray.py            # System tray icon (shared)
ui/settings_dialog.py # Folder picker settings dialog (shared)
```

### Shared-folder file protocol

```
<shared_folder>/
  klip.txt     ← text content
  klip.png     ← image content          (or)
  klip.<ext>   ← other file (original extension)
  klip.meta    ← JSON sidecar: {"type": "text"|"image"|"file", "file": "klip.txt", ...}
```
