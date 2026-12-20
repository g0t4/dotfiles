# Restarting the wes iTerm2 plugin

After editing Python files, use the Stream Deck script restart button.
It invokes the Keyboard Maestro macro **iTerm2 Restart Last Script - GLOBAL TRIGGER**.
You can also trigger it from the shell.

```sh
osascript -e 'tell application "Keyboard Maestro Engine" to do script "iTerm2 Restart Last Script - GLOBAL TRIGGER"'
```

The macro activates iTerm2, opens or raises **Script Console** (⌘⌥J),
selects the last script whose name lacks the ≈ marker, and clicks Restart.
That selection depends on row order. If another long-running script is last,
open Script Console yourself, select **wes**, and click **Restart**.

The macro checks the last row after half a second. A name in parentheses
indicates a stopped script. Check the log in Script Console if the window
stays open or the new behavior is missing. A successful launch should
return focus to the previous window. Test the action you changed.

To locate the button and macro again in a configured shell, try

```sh
rg_km_elgato_alfred_dotfiles -i 'restart.*script'
```

For a broken Python environment see [the environment repair notes](FIXING-ITERM-VENV.md).
