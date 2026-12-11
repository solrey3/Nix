# Hyprland keybindings

Hyprland is available from SDDM on `bravo`, `oscar`, `papa`, and `quebec`. The shared configuration uses the Super key as its primary modifier.

## Windows and workspaces

| Key | Action |
| --- | --- |
| `Super + H/J/K/L` | Focus left/down/up/right |
| `Super + Shift + H/J/K/L` | Move the focused window left/down/up/right |
| `Super + F` | Toggle fullscreen |
| `Super + Shift + Space` | Toggle floating |
| `Super + left-drag` | Move a window |
| `Super + right-drag` | Resize a window |
| `Super + Alt + left-drag` | Resize a window (touchpad-friendly) |
| `Super + Shift + Q` | Close the focused window |
| `Super + 1` … `Super + 9` | Switch to workspace 1–9 |
| `Super + Shift + 1` … `Super + Shift + 9` | Move the focused window to workspace 1–9 |
| `Super + Shift + E` | Exit Hyprland |

## Window groups

Groups are tabbed containers; their tabs appear above the grouped window.

| Key | Action |
| --- | --- |
| `Super + G` | Create or dissolve a group for the focused window |
| `Super + Tab` | Focus the next window in the group |
| `Super + Shift + Tab` | Focus the previous window in the group |
| `Super + Alt + H/J/K/L` | Move the focused window into the group left/down/up/right, creating one if needed |
| `Super + Ctrl + G` | Remove the focused window from its group |

## Applications and utilities

| Key | Action |
| --- | --- |
| `Super + Return` | Open Ghostty |
| `Super + D` | Open Fuzzel |
| `Super + Shift + B` | Open Firefox (the default browser) |
| `Super + Shift + P` | Open a Firefox private window |
| `Super + Shift + F` | Open the home directory |
| `Super + Shift + O` | Open Obsidian |
| `Super + Ctrl + S` | Open LocalSend |
| `Super + Shift + Alt + M` | Open cliamp in Ghostty |
| `Super + Ctrl + U` | Open dua in Ghostty |
| `Super + Shift + R` | Toggle Quickshell on or off |
| `Super + Shift + T` | Toggle the Tokyo Night light/dark theme |
| `Super + Ctrl + L` | Lock the session |

## Screenshots

| Key | Action |
| --- | --- |
| `Print` or `Super + Shift + S` | Select, save, and copy a region |
| `Shift + Print` | Save and copy the current output |
| `Ctrl + Print` | Select a region and open it in Tensaku |

Screenshots are saved in `Screenshots` under your XDG Pictures directory (normally `~/Pictures/Screenshots`). Press `Esc` during region selection to cancel.

Brightness, volume, microphone-mute, and media keys use their standard hardware keys. Quickshell provides the panel, application tray, and notification center. The panel shows workspaces, date and time, CPU, memory, disk, volume, battery, and notifications. Its application tray hosts Proton VPN, NetworkManager, Blueman, 1Password, and other StatusNotifier/AppIndicator applications.

Click a workspace number or swipe horizontally with three fingers to switch workspaces. Left-click the notification bell to open the notification center; right-click it to toggle do-not-disturb. Scroll over volume to adjust it, middle-click to mute, or left-click to open `pavucontrol`. Quebec uses its native `2880x1920@120Hz` panel mode at 1.5× scale.


## Config location

The generated Hyprland config is managed in:

```text
modules/home/budchris/hyprland.nix
modules/home/budchris/quickshell.nix
modules/home/budchris/quickshell/
```

Use that module as the source of truth when changing bindings, then update this quick reference in the same change.
