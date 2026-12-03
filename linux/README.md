# ClickBind for Linux

A native Linux port of ClickBind. It does the same job as the Windows app — global
mouse gestures and `Alt + Shift + <letter>` shortcuts that open anything — with a
GTK 3 interface and X11 hooks instead of WinForms and Win32.

The Windows app is built on WinForms, WebView2 and a Win32 low-level mouse hook, none
of which exist on Linux, so this is a separate implementation in Python. Both versions
read the same `settings.txt` format.

## Requirements

| | |
| --- | --- |
| Session | X11 (Wayland does not allow global input monitoring) |
| Python | 3.8 or newer |
| GUI | GTK 3 with PyGObject (`python3-gi`, `gir1.2-gtk-3.0`) |
| Input | `python3-xlib` |
| Helpers | `xdotool` (synthetic key presses), `xclip` or `xsel` (clipboard) |

Install on Debian/Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 python3-xlib xdotool xclip
```

Fedora:

```bash
sudo dnf install python3-gobject gtk3 python3-xlib xdotool xclip
```

Arch:

```bash
sudo pacman -S python-gobject gtk3 python-xlib xdotool xclip
```

## Install and run

From the web, one command downloads the current build and installs it for your user
(package dependencies first, see above):

```bash
curl -fsSL https://raw.githubusercontent.com/thomas-m-njuguna/ClickBind/main/linux/get-clickbind.sh | bash
clickbind
```

From a checkout or the downloaded `.tar.gz`
([download](https://github.com/thomas-m-njuguna/ClickBind/archive/refs/heads/main.tar.gz)):

```bash
cd linux
./install.sh      # copies the app to ~/.local/share/clickbind, adds a menu entry
clickbind         # or launch ClickBind from the application menu
```

`install.sh` installs for the current user only and needs no administrator password.
You can also run it straight from the checkout:

```bash
python3 linux/clickbind.py
```

Add `--hidden` to start with the window in the tray.

## What works

- **Mouse gestures:** double left/right click, left + right together, middle wheel
  click, thumb buttons 4 and 5, and press-and-hold gestures — same recognition rules
  and timing windows as the Windows version.
- **Keyboard shortcuts:** every shortcut is `Alt + Shift` plus a letter you choose,
  with `P` reserved because Windows uses `Alt + Shift + P` in Explorer. Add as many
  as you like, remove them, and point each one at an app, file or command.
- **Top screen corner** opens Task View, and is a normal, deletable binding.
- **Clipboard** page with the last 15 copied text items and a copy-again button.
- **Settings** for the double-click window, chord window, theme and start at sign-in.
- **Tray icon** with Open, Pause gestures, Screen snapshot and Exit.

Settings live in `~/.config/ClickBind/settings.txt` and use the Windows file format.

## Known differences from the Windows version

- **X11 only.** Wayland blocks global hooks and hotkey grabs, so gestures cannot work
  there. Run an X11 session.
- **Clicks are not swallowed.** XRecord is passive, so the gesture fires *and* the
  application still sees the click. In practice a double right-click copies and also
  opens the context menu unless the app ignores it; bind side buttons or chords when
  you need clean behaviour.
- **Text-only clipboard history.** Captured screenshots are not added to the list.
- **Snapshot** uses `gnome-screenshot`, `spectacle`, `flameshot` or
  `xfce4-screenshooter`, whichever is installed.
- **No installer or code signing;** `install.sh` plus a desktop entry is the equivalent.

## Files

```
linux/
├─ clickbind.py     GTK 3 window, pages and the settings/tray wiring
├─ gestures.py      X11 record hook, Alt + Shift grabs, hot corners
├─ actions.py       xdotool chords, launching targets, clipboard helpers
├─ settings.py      Settings model and settings.txt persistence
├─ clickbind        Launcher script
├─ clickbind.desktop Desktop entry
└─ install.sh       Per-user install
```
