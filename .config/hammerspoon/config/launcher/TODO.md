# Launcher TODO

## Ideas

- **App switcher: persist activation recency** — `app_switcher.lua` tracks
  `last_activated` in memory only, so after a Hammerspoon reload all apps tie
  and sort arbitrarily by PID until they are activated again. Persist the map
  to `~/.local/state/hammerspoon/app-switcher-activations` so ordering
  survives reloads. Key it by bundle ID rather than PID (PIDs get reused).
- **App switcher: Return/Enter to activate immediately** — committing the
  highlighted app without releasing Cmd. Reuses the same activate-and-dismiss
  path as the Cmd-release handler.
- **App switcher: anchor the panel to the cursor's screen** — currently drawn
  on `hs.screen.mainScreen()`. The red "!" warning box experiment logs when
  the cursor screen differs; if false positives don't show up in practice,
  switch the panel to the cursor's screen and drop the warning.
