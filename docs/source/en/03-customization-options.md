[← 2. A Tour of the Program's User Interface](02-interface-tour.md) | [Table of Contents](documentation.md#table-of-contents) | [4. Tools →](04-tools.md)

---

# 3. Customization and Options

## 3.1. Shortcuts

You can change PlayForm's keyboard shortcuts in **Options > Manage Hotkeys…** (F4). They are grouped under **Global**, **Main interface**, **Explorer**, **Player**, **Multi Device Capture**, and **Speech Converter**.

> **Note:** The Multi Device Capture and Speech Converter shortcuts are dialog-scoped: they only work while that tool's window has focus, unlike the Global shortcuts.

### Managing Shortcuts

Open the Hotkeys dialog via **Options > Manage Hotkeys** or press F4. Use the **Search hotkeys** box at the top to filter the tree down to matching actions.

The tree lists the six categories with their actions underneath, each showing its current key in the **Shortcut** column. The checkbox on an action row enables or disables that shortcut. To change a shortcut:

1. Click its Shortcut cell (double-clicking, or selecting the row and pressing Enter, works too) — an editing panel opens below the tree.
2. Type the combination you want (for example `Ctrl+Shift+P`), or click **Capture key** and press the keys; press Esc while capturing to cancel. Clearing the field unbinds the shortcut.
3. Press Enter or click elsewhere to accept.

You can also right-click an action for **Disable**/**Enable**, **Unbind shortcut**, and **Reset hotkey**.

The buttons along the bottom behave as follows:

| Button | Effect |
|---|---|
| **Reset to Default** | Restores every shortcut to its factory default, after a confirmation. |
| **Apply** | Saves your changes and activates them immediately, without closing the dialog. |
| **OK** | Saves your changes and closes the dialog. |
| **Cancel** | Discards changes made since the last Apply and closes the dialog. |

Shortcut settings are saved to `key_config.cfg` in the [settings folder](#where-playform-stores-files). If this file is missing or corrupted, PlayForm automatically restores the factory defaults.

---

### Default Shortcut Reference

#### Global Shortcuts

These shortcuts are registered with the operating system, so they work even when PlayForm is not the active window.

| Action | Default Key |
|---|---|
| Play/Pause | Ctrl+Win+P |
| Mute/Unmute | Ctrl+Win+M |
| Volume Down | Ctrl+Win+F7 |
| Volume Up | Ctrl+Win+F8 |
| Previous | Ctrl+Win+F9 |
| Next | Ctrl+Win+F10 |

#### Main Interface Shortcuts

These shortcuts control the main window, menus, and panel visibility.

| Action | Default Key |
|---|---|
| Open file | Ctrl+O |
| Open folder | Ctrl+Shift+O |
| Open URL | Ctrl+U |
| Close Currently playing Media | Ctrl+W |
| Show/Hide explorer | Ctrl+E |
| Show/Hide player controls | Ctrl+H |
| Show/Hide playlists | Ctrl+L |
| Toggle playlists | Ctrl+1 |
| Toggle podcasts | Ctrl+2 |
| Toggle radio | Ctrl+3 |
| Toggle recents/favorites | Ctrl+4 |
| Focus playlists | Alt+1 |
| Focus podcasts | Alt+2 |
| Focus radio | Alt+3 |
| Focus recents/favorites | Alt+4 |
| Hide window | Alt+H |
| Exit | Alt+X |
| Focus explorer | Alt+E |
| Focus player | Alt+P |
| Documentation | F1 |
| Hotkeys dialog | F4 |
| Configure Touch Gestures | F7 |
| Check for Updates | F8 |
| Preferences dialog | Ctrl+P |
| Restart application | Ctrl+Shift+R |

#### Explorer Shortcuts

These shortcuts are active when the Explorer panel has focus.

| Action | Default Key |
|---|---|
| Play/Pause | Space |
| Backward | Left |
| Forward | Right |
| Stop | Ctrl+Space |
| Volume up | Ctrl+Up |
| Volume down | Ctrl+Down |
| Search files/folders | F3 |

#### Player Shortcuts

These shortcuts are active when the Player panel has focus.

| Action | Default Key |
|---|---|
| Play/Pause | Space |
| Backward (seek) | Left |
| Forward (seek) | Right |
| Stop | Ctrl+Space |
| Mute/Unmute | M |
| Previous track | Page Up |
| Next track | Page Down |
| Jump to beginning | Home |
| Jump to the end | End |
| Jump to 10% / 30% / 50% / 70% / 90% | 1 / 2 / 3 / 4 / 5 |
| Show playlist dialog | Ctrl+Shift+P |
| Show queue dialog | Ctrl+Shift+L |
| Toggle repeat mode | Ctrl+R |
| Volume up | Up |
| Volume down | Down |
| Fullscreen | F11 |
| Exit fullscreen | Esc |
| Take snapshot | Ctrl+S |
| Bookmarks list | Ctrl+B |
| Go to time | Ctrl+G |
| New mark at current position | K |
| Repeat loop start | [ |
| Repeat loop end | ] |
| Clear repeat loop | Backspace |
| Previous repeat loop | Ctrl+[ |
| Next repeat loop | Ctrl+] |
| Delete current bookmark | Delete |
| Previous bookmark | Ctrl+Left |
| Next bookmark | Ctrl+Right |
| Mark 1–10 position | Ctrl+1 … Ctrl+9, Ctrl+0 (mark 10) |
| Pan up / down / left / right | Shift+Up / Shift+Down / Shift+Left / Shift+Right |
| Rotate video | T |
| Flip horizontal | H |
| Flip vertical | V |
| Speed up | F |
| Speed down | D |
| Reverse playback | R |
| Previous subtitle line | Alt+Left |
| Next subtitle line | Alt+Right |

#### Multi Device Capture Shortcuts

These shortcuts only work while the Multi Device Capture window has focus. See [Section 4.6](04-tools.md#46-multi-device-capture).

| Action | Default Key |
|---|---|
| Start capture | Ctrl+Alt+R |
| Pause/Resume capture | Ctrl+Alt+P |
| Stop capture | Ctrl+Alt+S |

#### Speech Converter Shortcuts

These shortcuts only work while the Speech Converter window has focus. See [Section 4.5](04-tools.md#45-speech-converter).

| Action | Default Key |
|---|---|
| Speak / Pause | F7 |
| Stop speaking | F8 |
| Open text file | Ctrl+O |
| Save as audio | Ctrl+S |
| Voice settings (listed as Parameters in Manage Hotkeys) | Ctrl+F |

---

## 3.2. Preferences

Open **Options > Manage Preferences…** (Ctrl+P) to change how PlayForm behaves. Settings are grouped into seven tabs: **General**, **Media**, **Subtitles**, **Accessibility**, **Advanced**, **Database**, and **Downloads**.

Choose **Apply** to save changes and keep Preferences open, or **OK** to save and close. **Cancel** discards changes made since the last Apply. Language, MPV logging, extra MPV options, and debug-level changes require a restart; PlayForm prompts you when one is needed.

Preferences are stored in `prefs.json` in the [settings folder](#where-playform-stores-files). If the file is missing or unreadable, PlayForm uses the defaults.

### General Tab

- **Language** — the user interface language (English, French, Arabic, Spanish). Requires a restart.
- **Screenshot Format** — JPG, PNG, or TIFF (PNG by default) for screenshots taken with Ctrl+S.
- **Theme** — System, Light, or Dark. Changes apply immediately, without a restart.
- **Auto Check for Updates** — automatically checks for newer versions of PlayForm at startup (on by default).
- **Minimize to tray when closing the window** — keeps PlayForm running when you use the window's close button or Alt+F4. Use **File > Exit** or the tray icon's **Exit** to quit.
- **Start minimized to tray** — starts PlayForm with the main window hidden when the system tray is available. Opening a file or link from outside PlayForm brings the window forward.
- **Save URLs** — keeps URLs you enter across sessions for quick re-access (off by default).

### Media Tab

- **Volume Offset** — how much the volume changes per step when adjusted via shortcuts or the menu (1–20, default 5).
- **Seek Offset** — how far seeking forward/backward jumps per step, in seconds (1–60, default 5).
- **Audio Device** — the output audio device, populated with all available devices on your system.
- **Load last played media on startup** — opens the saved track, playlist, and playback queue when PlayForm starts. Playback starts paused at the saved position if the media supports seeking. This is off by default.

### Subtitles Tab

**Source:**
- **Preferred Language** — the subtitle language to prefer for online (yt-dlp) sources.

**On-Video Rendering:**
- **Draw subtitles on the video** — master switch for rendering subtitles over the video. The Subtitles section of the player's side panel shows its text list either way. Every other setting in this group is only enabled while this is on.
- **Font** (any installed font; generic families such as `sans-serif` are accepted), **Font Size** (8–200, default 38), **Bold**, and **Scale** (a multiplier applied on top of the font size).
- **Text Colour**, **Background Colour**, and **Outline Colour**.
- **Outline Thickness** and **Shadow Offset**, both 0–20.
- **Vertical Position** — 0 is the top of the video, 100 (the default) the bottom.
- **ASS/SSA Styling** — whether the settings above override the styling embedded in ASS/SSA subtitle files (they usually carry their own styling).

### Accessibility Tab

- **Enable speech accessibility feedback** — master toggle for spoken announcements (off by default). Status-bar messages that carry an announcement category are also read aloud when their category is enabled; the status-bar text itself always shows regardless of this setting.
- **Interrupt previous speech** — when on (default), a new announcement stops the one currently being spoken instead of queueing behind it.
- **Spoken Events: Announcements…** — opens a dialog with a checkable list of event categories (Playback, File Explorer, Playlists, Tools, Dialogs & Windows, Downloads, Database & Cataloging, Podcasts & Radio, Subtitles, Multi Device Capture, General), plus **Enable All** and **Disable All** buttons.
- On macOS and Linux, **Configure Voice: Voice Settings…** opens a dialog for choosing the **Voice** and adjusting its **Volume** and **Rate**. This row isn't shown on Windows.

### Advanced Tab

**MPV Settings:**
- **MPV Logging** — enables debug logging from the media engine (on by default). While it's on, a **Debug Level** field (0–2, where 2 is the most verbose) appears.
- **Extra MPV Options** — custom command-line options passed to the media backend; the syntax is checked when you leave the field.

**yt-dlp Settings:**
- **YouTube Cookies File** — enter the path or browse for a `cookies.txt` file exported from your browser. PlayForm uses a copy of the file for authenticated content.
- **yt-dlp Logging** — enables debug output from yt-dlp. While it's on, a **Verbose Output** checkbox appears for full detail.

Use **Utility Paths…** to set the locations of FFmpeg, Deno, yt-dlp, MediaCap, and **Audio Transcription (whisper-cli)**. Select a utility, then type a path or use **Browse**. For whisper-cli, you can select the executable or its folder; leave it empty for automatic discovery. Choose **OK** to return to Preferences, then **Apply** or **OK** to save.

Choose the transcription **Models folder** in [Audio Transcription > Settings](04-tools.md#choose-where-models-are-stored), separately from the runtime's location.

### Database Tab

- **Catalog audio files** / **Catalog video files** — which file types are indexed when a folder is cataloged for search (both on by default).
- **Remember Explorer search history** — keeps a history of Explorer search terms across sessions (on by default).
- **Clear Search History** — clears the stored Explorer search history immediately.

### Downloads Tab

**Transfers:**
- **Max Parallel Downloads** — how many downloads run at once (1–10, default 2).
- **Speed Limit** — a cap in KB/s, where 0 shows "Unlimited" (the default).
- **Retry Count** (0–20, default 3) and **Retry Delay** (250–60000 ms, default 2000) — how many times a failed download is retried, and how long to wait between attempts.

**Notifications:**
- **Notify when a download finishes** — shows a system tray notification when a download completes or fails (on by default).

**Locations:**
- **Default Download Folder** — where new downloads are saved. Leave empty to use the application's own downloads folder.
- **Podcasts Folder** — where podcast episodes are saved, each feed in its own subfolder. Leave empty to use the application's own podcasts folder.

**Network:**
- **Proxy Settings…** — opens the network proxy dialog; the current proxy is summarized next to the button ("No proxy" while disabled).

### Where PlayForm stores files

PlayForm keeps writable files in your user account unless you use a portable copy.

| How you run PlayForm | Writable home for utilities, models, downloads, and screenshots | Settings folder |
|---|---|---|
| Installed app on Windows | `~/.playform` | `%APPDATA%\joybytes\playform` |
| Packaged app on macOS or Linux | `~/.playform` | `~/.playform` |
| Portable app, with a `data` folder beside the executable | The executable's folder | The `data` folder beside it |
| From source | The checkout folder | `data` inside the checkout |

Here, `~` means your user home folder, such as `C:\Users\Alex` on Windows. Installing the program somewhere under that folder does not make it portable; the `data` folder beside the packaged executable selects portable mode.

Transcription models default to `bin/models` under the writable home. The transcription model and runtime paths follow that home when saved inside it. A custom path outside it stays tied to that location. To move a portable copy with its settings and models, move the whole folder.

---

## 3.3. Manage Database

The Manage Database dialog (**Options > Manage Database…**) lists every folder cataloged for Explorer search, with its file count and last-scanned time. Folders are added here or via Explorer's **Add Current Folder to Database** action.

| Action | Description |
|---|---|
| **Add Folder…** | Browse for a folder and catalog it. |
| **Rescan Selected** | Re-scans the selected folder(s) for changes. |
| **Remove Selected…** | Removes the selected folder(s) and their indexed entries (confirmation required; files on disk are untouched). |
| **Clear & Rebuild Catalog…** | Wipes the entire index and re-scans every cataloged folder (confirmation required). |

**Index Statistics** shows the total number of indexed files and how many had errors during cataloging.

A cataloging scan runs in the background; progress is shown in a dialog on top of Manage Database, where it can be paused or the whole scan canceled. Minimizing either dialog leaves a restore button in the menu-bar corner (see [Section 2.1.1](02-interface-tour.md#211-menubar)).

---

## 3.4. Touch Gestures

Open **Options > Configure Touch Gestures…**, immediately below **Manage Hotkeys**, to configure touchscreen controls. Gestures apply to the video display area, including its audio-only placeholder. Playlist scrolling, sliders, and other panels keep their usual controls.

### Default Gestures

| Gesture | Default action |
|---|---|
| Single tap | Show/hide controls. In fullscreen, this opens a compact playback bar with Back, Play/Pause, Forward, More, and Exit fullscreen. |
| Double tap in the left third | Seek backward 10 seconds. |
| Double tap in the centre third | Play/Pause. |
| Double tap in the right third | Seek forward 10 seconds. |
| Long press | Open the playback menu. |
| One-finger horizontal swipe | Preview a playback position; release to seek there. |
| One-finger vertical swipe in the left half | Adjust video brightness. |
| One-finger vertical swipe in the right half | Adjust volume, up to 150% by default. |
| Pinch with two fingers | Zoom the video, from 0.25× to 5×. |
| Drag with two fingers | Move the video within its display area. |

Single taps wait briefly for a possible double tap, so a double tap does not also trigger the single-tap action. During a horizontal swipe, moving your finger vertically reduces seek sensitivity for finer positioning. Seeking is unavailable for streams that cannot seek or have no known duration. Brightness adjusts the video picture; it does not change the device's screen brightness.

### Configuring Gestures

1. Choose **Video (default)**, **Audiobooks / Podcasts**, or keep your **Custom** mappings. The audio preset uses a 30-second forward skip, assigns long press to Add bookmark, and disables brightness, zoom, and pan.
2. In **Mappings**, select a gesture and choose its action in the field below the list. Choose **Disabled** to turn off an individual gesture. Taps and holds can be assigned to playback, fullscreen, bookmarks, repeat-loop markers, subtitles, screenshots, playlist, or queue actions. Continuous gestures offer actions suitable for their movement.
3. In **Behavior**, adjust skip distances, swipe sensitivity, maximum volume, tap and hold timing, and the movement required before a swipe starts. You can limit gestures to fullscreen or disable visual feedback.
4. Choose **Apply** to save without closing, or **OK** to save and close. **Cancel** discards changes made since the last Apply. **Reset to Default** changes the draft; it is saved only when you choose Apply or OK.

The optional long-press action **Temporary fast playback while held** uses the speed selected in Behavior, then restores the previous speed when you release or the touch is canceled. Interrupting a swipe cancels its pending seek and restores any volume, brightness, zoom, or pan adjustment made during that gesture.

Settings are remembered between sessions. Uncheck **Enable touchscreen gestures on the video area** to disable all of them. These controls use touchscreen input; touchpad gestures remain governed by the operating system and existing mouse controls.

---

**Previous:** [← 2. A Tour of the Program's User Interface](02-interface-tour.md) | **Next:** [4. Tools →](04-tools.md)
