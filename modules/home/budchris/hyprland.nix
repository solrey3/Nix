{ config, lib, osConfig ? null, pkgs, ... }:

let
  enabled = osConfig != null && (osConfig.custom.desktop.environments.hyprland or false);
  policy = config.custom.desktopPolicy;
  isQuebec = osConfig != null && osConfig.networking.hostName == "quebec";
  isOscar = osConfig != null && osConfig.networking.hostName == "oscar";
  # Oscar's dock can report outputs as enabled after resume while leaving
  # them black. A DPMS cycle wakes the panel; a mode change retrains the LG.
  oscarDisplayResume = pkgs.writeShellApplication {
    name = "oscar-display-resume";
    runtimeInputs = with pkgs; [ coreutils hyprland jq util-linux ];
    text = ''
      exec 9>"$XDG_RUNTIME_DIR/oscar-display-resume.lock"
      flock -n 9 || exit 0
      hyprctl dispatch 'hl.dsp.dpms({ action = "on" })'
      sleep 2
      panel=$(hyprctl monitors all -j | jq -r 'any(.[]; .name == "eDP-1" and .disabled == false)')
      lidClosed=false
      for lid in /proc/acpi/button/lid/*/state; do
        if [ -r "$lid" ] && [[ $(< "$lid") == *closed* ]]; then
          lidClosed=true
        fi
      done
      if [ "$panel" = true ] && [ "$lidClosed" = false ]; then
        hyprctl eval 'hl.dispatch(hl.dsp.dpms("off", "eDP-1"))'
        sleep 1
        hyprctl eval 'hl.dispatch(hl.dsp.dpms("on", "eDP-1"))'
      fi
      output=$(hyprctl monitors -j | jq -r '
        .[] | select(.description == "LG Electronics LG ULTRAWIDE 0x000759BE") | .name
      ')
      if [ -n "$output" ]; then
        # Quote the detected connector as a Lua string, not executable code.
        output=$(printf '%s' "$output" | jq -Rs .)
        hyprctl eval "hl.monitor({output=$output, mode=\"1920x1080@60\", position=\"1920x0\", scale=1, disabled=false})"
        sleep 3
        hyprctl eval "hl.monitor({output=$output, mode=\"2560x1080@60\", position=\"1920x0\", scale=1, disabled=false})"
      fi
    '';
  };
  nvidia = osConfig != null && lib.elem "nvidia" (osConfig.services.xserver.videoDrivers or [ ]);
  # hyprpaper and hyprlock reliably decode raster images; retain the SVG source
  # alongside this rendered Quebec Wall-11-inspired wallpaper.
  wallpaper = ./wallpapers/quebec-wall-11-inspired.png;
  lua = lib.generators.mkLuaInline;
  exec = command: lua "hl.dsp.exec_cmd(${builtins.toJSON command})";
  screenshot = mode: pkgs.writeShellApplication {
    name = "desktop-screenshot-${mode}";
    runtimeInputs = with pkgs; [
      coreutils grim slurp wl-clipboard xdg-user-dirs libnotify
    ] ++ lib.optionals (mode == "output") [ pkgs.hyprland pkgs.jq ]
      ++ lib.optionals (mode == "annotate") [ pkgs.tensaku ];
    text = ''
      # Escape from slurp cancels without creating a file or a notification.
      ${if mode == "output" then ''
        output=$(hyprctl -j monitors | jq -er '.[] | select(.focused) | .name')
      '' else ''
        geometry=$(slurp) || exit 0
        [ -n "$geometry" ] || exit 0
      ''}
      pictures=$(xdg-user-dir PICTURES)
      directory="$pictures/Screenshots"
      mkdir -p "$directory"
      file=$(mktemp "$directory/Screenshot-$(date +%Y-%m-%d_%H-%M-%S)-XXXXXX.png")
      if ! grim ${if mode == "output" then ''-o "$output"'' else ''-g "$geometry"''} "$file"; then
        rm -f "$file"
        notify-send "Screenshot failed" "Could not capture the screen." || true
        exit 1
      fi
      ${if mode == "annotate" then ''
        exec tensaku --filename "$file" --output-filename "$file"
      '' else ''
        wl-copy --type image/png < "$file"
        notify-send "Screenshot saved and copied" "$file" || true
      ''}
    '';
  };
  # Quebec's external connector may be named DP-* even when using an HDMI adapter.
  # Check active Hyprland outputs rather than assuming a particular port name.
  quebecClamshell = pkgs.writeShellScript "quebec-hyprland-clamshell" ''
    lid=/proc/acpi/button/lid/LID0/state
    for candidate in /proc/acpi/button/lid/*/state; do
      if [ -r "$candidate" ]; then lid="$candidate"; break; fi
    done

    while :; do
      if [ -r "$lid" ]; then
        monitors=$(${pkgs.hyprland}/bin/hyprctl monitors all -j) || { ${pkgs.coreutils}/bin/sleep 2; continue; }
        internal=$(${pkgs.jq}/bin/jq -r '.[] | select(.name == "eDP-1") | .disabled' <<< "$monitors")
        external=$(${pkgs.jq}/bin/jq -r 'any(.[]; .name != "eDP-1" and .disabled == false)' <<< "$monitors")
        if ${pkgs.gnugrep}/bin/grep -q closed "$lid" && [ "$external" = true ]; then
          if [ "$internal" = false ]; then
            ${pkgs.hyprland}/bin/hyprctl eval 'hl.monitor({output="eDP-1", disabled=true})'
            # Hyprland 0.56 can leave layer surfaces (wallpaper and bar) at
            # eDP-1's former x offset. Recreating the wallpaper forces a
            # relayout of all layers on the remaining output.
            ${pkgs.procps}/bin/pkill -x hyprpaper || true
            ${pkgs.hyprpaper}/bin/hyprpaper &
          fi
        elif [ "$internal" = true ]; then
          # Restore the panel before a disconnected external leaves no output.
          ${pkgs.hyprland}/bin/hyprctl eval 'hl.monitor({output="eDP-1", mode="2880x1920@120", position="0x0", scale=1.5, disabled=false})'
          ${pkgs.procps}/bin/pkill -x hyprpaper || true
          ${pkgs.hyprpaper}/bin/hyprpaper &
        elif [ "$external" = true ] && [ "$internal" = false ]; then
          # Hotplug and older auto-position rules can move the laptop to the right.
          # Correct the layout only when it drifts, rather than every poll.
          misplaced=$(${pkgs.jq}/bin/jq -r 'any(.[]; (.name == "eDP-1" and (.x != 0 or .y != 0)) or (.description == "XYM M156F1" and (.x != 1920 or .y != 0)))' <<< "$monitors")
          if [ "$misplaced" = true ]; then
            ${pkgs.hyprland}/bin/hyprctl eval 'hl.monitor({output="eDP-1", mode="2880x1920@120", position="0x0", scale=1.5, disabled=false}); hl.monitor({output="desc:XYM M156F1", mode="1920x1080@60", position="1920x0", scale=1, disabled=false})'
          fi
        fi
      fi
      [ "''${1:-}" = --once ] && break
      ${pkgs.coreutils}/bin/sleep 2
    done
  '';
  workspaces = builtins.concatLists (builtins.genList
    (i:
      let ws = toString (i + 1); in [
        {
          _args = [
            "SUPER + ${ws}"
            (lua "hl.dsp.focus({ workspace = ${ws} })")
          ];
        }
        {
          _args = [
            "SUPER + SHIFT + ${ws}"
            (lua "hl.dsp.window.move({ workspace = ${ws} })")
          ];
        }
      ])
    9);
in
{
  config = lib.mkIf enabled {
    home.packages = with pkgs; [
      brightnessctl
      fuzzel
      grim
      hypridle
      hyprlock
      hyprpaper
      hyprpicker
      hyprsunset
      kdePackages.polkit-kde-agent-1
      libnotify
      playerctl
      slurp
      wl-clipboard
      (screenshot "region")
      (screenshot "output")
      (screenshot "annotate")
    ];

    wayland.windowManager.hyprland = {
      enable = true;
      package = null;
      portalPackage = null;
      configType = "lua";
      systemd.enable = false;

      settings = {
        config = {
          input = {
            kb_layout = "us";
            follow_mouse = 1;
            touchpad = {
              natural_scroll = false;
              tap_to_click = true;
            };
          };
          general = {
            gaps_in = 5;
            gaps_out = 10;
            border_size = 2;
            col = {
              active_border = "rgba(7aa2f7ff)";
              inactive_border = "rgba(414868aa)";
            };
            layout = "dwindle";
            allow_tearing = false;
          };
          decoration = {
            rounding = 6;
            active_opacity = 1.0;
            inactive_opacity = 0.96;
            blur = { enabled = true; size = 5; passes = 2; };
            shadow.enabled = false;
          };
          animations.enabled = true;
          group.groupbar = {
            font_size = 12;
            height = 24;
          };
          misc = {
            disable_hyprland_logo = true;
            disable_splash_rendering = true;
          };
        };

        monitor = {
          output = policy.output;
          mode = policy.mode;
          position = "auto";
          scale = policy.scale;
        };

        env = [
          { _args = [ "NIXOS_OZONE_WL" "1" ]; }
          { _args = [ "ELECTRON_OZONE_PLATFORM_HINT" "auto" ]; }
          { _args = [ "XCURSOR_SIZE" "24" ]; }
          { _args = [ "HYPRCURSOR_SIZE" "24" ]; }
          # Keep GTK applications dark even when a portal has not yet exported
          # the desktop color-scheme setting.
          { _args = [ "GTK_THEME" "Adwaita:dark" ]; }
        ] ++ lib.optionals nvidia [
          { _args = [ "LIBVA_DRIVER_NAME" "nvidia" ]; }
          { _args = [ "__GLX_VENDOR_LIBRARY_NAME" "nvidia" ]; }
          { _args = [ "NVD_BACKEND" "direct" ]; }
        ];

        on = [ {
          _args = [
            "hyprland.start"
            (lua ''
              function()
                hl.exec_cmd("${pkgs.dbus}/bin/dbus-update-activation-environment --systemd DISPLAY WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE")
                hl.exec_cmd("${pkgs.systemd}/bin/systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE")
                hl.exec_cmd("${pkgs.gnome-keyring}/bin/gnome-keyring-daemon --start --components=pkcs11,secrets")
                hl.exec_cmd("${pkgs.kdePackages.polkit-kde-agent-1}/libexec/polkit-kde-authentication-agent-1")
                -- Every Hyprland login starts from the declared dark theme;
                -- the interactive toggle may still switch the live session.
                hl.exec_cmd("tokyo-night-set dark")
                hl.exec_cmd("${pkgs.hyprpaper}/bin/hyprpaper")
                ${lib.optionalString isQuebec ''hl.exec_cmd("${quebecClamshell}")''}
                hl.exec_cmd("${pkgs.hypridle}/bin/hypridle")
                hl.exec_cmd("${pkgs.quickshell}/bin/qs -n -c budchris")
                hl.exec_cmd("${pkgs.networkmanagerapplet}/bin/nm-applet --indicator")
                hl.exec_cmd("${pkgs.blueman}/bin/blueman-applet")
                hl.exec_cmd("${pkgs.proton-vpn}/bin/protonvpn-app --start-minimized")
                ${lib.optionalString policy.restartSynology ''
                  hl.exec_cmd("${pkgs.bash}/bin/sh -c 'sleep 1; ${pkgs.systemd}/bin/systemctl --user restart app-synology\\x2ddrive@autostart.service'")
                ''}
              end
            '')
          ];
        } ];

        curve = {
          _args = [ "easeOut" { type = "bezier"; points = [ [ 0.23 1 ] [ 0.32 1 ] ]; } ];
        };
        animation = [
          { leaf = "windows"; enabled = true; speed = 4; bezier = "easeOut"; }
          { leaf = "fade"; enabled = true; speed = 3; bezier = "easeOut"; }
          { leaf = "workspaces"; enabled = true; speed = 4; bezier = "easeOut"; style = "slide"; }
        ];

        # Three-finger horizontal swipes move between adjacent workspaces.
        gesture = {
          fingers = 3;
          direction = "horizontal";
          action = "workspace";
        };

        bind = [
          { _args = [ "SUPER + RETURN" (exec "${pkgs.ghostty}/bin/ghostty") ]; }
          { _args = [ "SUPER + D" (exec "${pkgs.fuzzel}/bin/fuzzel") ]; }
          { _args = [ "SUPER + SHIFT + Q" (lua "hl.dsp.window.close()") ]; }
          { _args = [ "SUPER + SHIFT + E" (lua "hl.dsp.exit()") ]; }
          { _args = [ "SUPER + F" (lua "hl.dsp.window.fullscreen()") ]; }
          { _args = [ "SUPER + SHIFT + SPACE" (lua ''hl.dsp.window.float({ action = "toggle" })'') ]; }
          # Hold Super and drag with the left/right mouse button to move/resize.
          # Super+Alt+left-drag provides a touchpad-friendly resize gesture
          # that does not require holding a secondary click on a clickpad.
          { _args = [ "SUPER + mouse:272" (lua "hl.dsp.window.drag()") { mouse = true; } ]; }
          { _args = [ "SUPER + mouse:273" (lua "hl.dsp.window.resize()") { mouse = true; } ]; }
          { _args = [ "SUPER + ALT + mouse:272" (lua "hl.dsp.window.resize()") { mouse = true; } ]; }
          { _args = [ "SUPER + H" (lua ''hl.dsp.focus({ direction = "left" })'') ]; }
          { _args = [ "SUPER + J" (lua ''hl.dsp.focus({ direction = "down" })'') ]; }
          { _args = [ "SUPER + K" (lua ''hl.dsp.focus({ direction = "up" })'') ]; }
          { _args = [ "SUPER + L" (lua ''hl.dsp.focus({ direction = "right" })'') ]; }
          { _args = [ "SUPER + SHIFT + H" (lua ''hl.dsp.window.move({ direction = "left" })'') ]; }
          { _args = [ "SUPER + SHIFT + J" (lua ''hl.dsp.window.move({ direction = "down" })'') ]; }
          { _args = [ "SUPER + SHIFT + K" (lua ''hl.dsp.window.move({ direction = "up" })'') ]; }
          { _args = [ "SUPER + SHIFT + L" (lua ''hl.dsp.window.move({ direction = "right" })'') ]; }
          # Groups are tabbed containers. Directional bindings move the focused
          # window into a neighboring group, creating one when needed.
          { _args = [ "SUPER + G" (lua "hl.dsp.group.toggle()") ]; }
          { _args = [ "SUPER + TAB" (lua "hl.dsp.group.next()") ]; }
          { _args = [ "SUPER + SHIFT + TAB" (lua "hl.dsp.group.prev()") ]; }
          { _args = [ "SUPER + ALT + H" (lua ''hl.dsp.window.move({ into_or_create_group = "left" })'') ]; }
          { _args = [ "SUPER + ALT + J" (lua ''hl.dsp.window.move({ into_or_create_group = "down" })'') ]; }
          { _args = [ "SUPER + ALT + K" (lua ''hl.dsp.window.move({ into_or_create_group = "up" })'') ]; }
          { _args = [ "SUPER + ALT + L" (lua ''hl.dsp.window.move({ into_or_create_group = "right" })'') ]; }
          { _args = [ "SUPER + CTRL + G" (lua "hl.dsp.window.move({ out_of_group = true })") ]; }
          { _args = [ "SUPER + CTRL + L" (exec "${pkgs.hyprlock}/bin/hyprlock") ]; }
          { _args = [ "SUPER + SHIFT + B" (exec "${pkgs.firefox}/bin/firefox") ]; }
          { _args = [ "SUPER + SHIFT + P" (exec "${pkgs.firefox}/bin/firefox --private-window") ]; }
          { _args = [ "SUPER + SHIFT + F" (exec "${pkgs.xdg-utils}/bin/xdg-open $HOME") ]; }
          { _args = [ "SUPER + SHIFT + O" (exec "${pkgs.obsidian}/bin/obsidian") ]; }
          { _args = [ "SUPER + CTRL + S" (exec "${pkgs.localsend}/bin/localsend_app") ]; }
          { _args = [ "SUPER + SHIFT + ALT + M" (exec "${pkgs.ghostty}/bin/ghostty -e ${pkgs.cliamp}/bin/cliamp") ]; }
          { _args = [ "SUPER + SHIFT + R" (exec "quickshell-toggle") ]; }
          { _args = [ "SUPER + SHIFT + T" (exec "tokyo-night-toggle") ]; }
          { _args = [ "SUPER + CTRL + U" (exec "${pkgs.ghostty}/bin/ghostty -e ${pkgs.dua}/bin/dua i $HOME") ]; }
          # Also provide a shortcut independent of keyboard Print/Mac macros.
          { _args = [ "SUPER + SHIFT + S" (exec "desktop-screenshot-region") ]; }
          { _args = [ "PRINT" (exec "desktop-screenshot-region") ]; }
          { _args = [ "SHIFT + PRINT" (exec "desktop-screenshot-output") ]; }
          { _args = [ "CTRL + PRINT" (exec "desktop-screenshot-annotate") ]; }
        ] ++ workspaces ++ [
          { _args = [ "XF86MonBrightnessDown" (exec "${pkgs.brightnessctl}/bin/brightnessctl set 5%-") { locked = true; repeating = true; } ]; }
          { _args = [ "XF86MonBrightnessUp" (exec "${pkgs.brightnessctl}/bin/brightnessctl set +5%") { locked = true; repeating = true; } ]; }
          { _args = [ "XF86AudioLowerVolume" (exec "${pkgs.wireplumber}/bin/wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-") { locked = true; repeating = true; } ]; }
          { _args = [ "XF86AudioRaiseVolume" (exec "${pkgs.wireplumber}/bin/wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+") { locked = true; repeating = true; } ]; }
          { _args = [ "XF86AudioMute" (exec "${pkgs.wireplumber}/bin/wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle") { locked = true; } ]; }
          { _args = [ "XF86AudioMicMute" (exec "${pkgs.wireplumber}/bin/wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle") { locked = true; } ]; }
          { _args = [ "XF86AudioPlay" (exec "${pkgs.playerctl}/bin/playerctl play-pause") { locked = true; } ]; }
          { _args = [ "XF86AudioNext" (exec "${pkgs.playerctl}/bin/playerctl next") { locked = true; } ]; }
          { _args = [ "XF86AudioPrev" (exec "${pkgs.playerctl}/bin/playerctl previous") { locked = true; } ]; }
        ];
      };
    };

    xdg.configFile = {
      "fuzzel/fuzzel.ini".text = ''
        [main]
        font=JetBrainsMono Nerd Font Mono:size=11
        width=42
        lines=10
        horizontal-pad=16
        vertical-pad=12
        inner-pad=8
        layer=overlay

        [colors]
        background=1a1b26f2
        text=c0caf5ff
        match=7aa2f7ff
        selection=33467cff
        selection-text=c0caf5ff
        selection-match=7aa2f7ff
        border=414868ff

        [border]
        width=1
        radius=6
      '';

      "hypr/hyprpaper.conf".text = ''
        wallpaper {
          monitor =
          path = ${wallpaper}
          fit_mode = cover
        }
        splash = false
      '';

      "hypr/hypridle.conf".text = ''
        general {
          lock_cmd = ${pkgs.procps}/bin/pidof hyprlock || ${pkgs.hyprlock}/bin/hyprlock
          before_sleep_cmd = ${pkgs.systemd}/bin/loginctl lock-session
          after_sleep_cmd = ${if isOscar then lib.getExe oscarDisplayResume else "${pkgs.hyprland}/bin/hyprctl dispatch 'hl.dsp.dpms({ action = \"on\" })'"}
        }
        listener {
          timeout = 600
          on-timeout = ${pkgs.systemd}/bin/loginctl lock-session
        }
        listener {
          timeout = 900
          on-timeout = ${pkgs.hyprland}/bin/hyprctl dispatch 'hl.dsp.dpms({ action = "off" })'
          on-resume = ${pkgs.hyprland}/bin/hyprctl dispatch 'hl.dsp.dpms({ action = "on" })'
        }
        ${lib.optionalString isQuebec ''
        # Keep AC sessions awake; on battery, sleep after 30 minutes of idle.
        # Check at timeout so plugging in during the idle period cancels sleep.
        listener {
          timeout = 1800
          on-timeout = ${pkgs.bash}/bin/sh -c 'if [ -r /sys/class/power_supply/ACAD/online ] && [ "$( ${pkgs.coreutils}/bin/cat /sys/class/power_supply/ACAD/online )" = 0 ]; then ${pkgs.systemd}/bin/systemctl suspend; fi'
        }
        ''}
      '';

      "hypr/hyprlock.conf".text = ''
        auth {
          fingerprint {
            enabled = true
            ready_message = Scan fingerprint to unlock
            present_message = Scanning fingerprint...
            retry_delay = 250
          }
        }
        background {
          monitor =
          path = ${wallpaper}
          blur_passes = 2
        }
        label {
          monitor =
          text = cmd[update:1000] date +"%H:%M"
          color = rgb(c0caf5)
          font_size = 64
          position = 0, 180
          halign = center
          valign = center
        }
        label {
          monitor =
          text = cmd[update:60000] date +"%A, %B %d"
          color = rgb(a9b1d6)
          font_size = 20
          position = 0, 120
          halign = center
          valign = center
        }
        input-field {
          monitor =
          size = 320, 56
          position = 0, -20
          halign = center
          valign = center
          outline_thickness = 2
          outer_color = rgb(7aa2f7)
          inner_color = rgb(1a1b26)
          font_color = rgb(c0caf5)
          placeholder_text = Password
        }
      '';

    };
  };
}
