import rich
import os
from common import *
from typing import Callable, Awaitable


async def close_other_tabs(connection):
    current_tab = await get_current_tab_throw_if_none(connection)

    assert current_tab.window is not None
    for tab in current_tab.window.tabs:
        if tab != current_tab:
            await tab.async_close()


async def new_tab_then_close_others(connection):
    window = await get_current_window_throw_if_none(connection)

    new_tab = await wes_new_tab(connection, force_local=False)
    for tab in window.tabs:
        if tab != new_tab:
            await tab.async_close(force=True)


async def prepare_new_profile(session: iterm2.Session, force_local_shell: bool) -> tuple[iterm2.LocalWriteOnlyProfile, bool]:
    current_profile = await session.async_get_profile()
    # rich.inspect(current_profile)

    # ** logging of font sizing to see if I can find why src font is sometimes wrong size!
    #    i.e.  parent tiny font, open new tab and reset its font to default big, then new window/tab is wrong usually
    #    so far cannot reproduce this
    #
    # smth weird is happening with font size, sometimes the font size of the current session returns a value for what might be the parent session!?
    src_font_values = current_profile._simple_get("Normal Font")
    src_normal_font = current_profile.normal_font
    # print(f"src profile font values:{src_font_values}, normal_font: {src_normal_font}")
    # FYI AFAICT I do not have to set the font (its copied into new profile):
    new_profile = current_profile.local_write_only_copy
    new_font_values = new_profile.values["Normal Font"]
    # print(f"new_profile font size: {new_font_values}")

    # print(f"directories:\n  {current_profile.custom_directory},\n  {current_profile.initial_directory_mode},\n  {current_profile.advanced_working_directory_pane_directory}\n  {current_profile.advanced_working_directory_pane_setting}\n  {current_profile.advanced_working_directory_tab_directory}\n  {current_profile.advanced_working_directory_tab_setting}\n  {current_profile.advanced_working_directory_window_directory}\n  {current_profile.advanced_working_directory_window_setting}")
    new_profile.set_initial_directory_mode(iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_RECYCLE)

    jobName = await session.async_get_variable("jobName")
    commandLine = await session.async_get_variable("commandLine")
    was_sshed = jobName == "ssh"
    was_xonsh = commandLine == "xonsh"
    # rich.inspect(session)
    # leave for troubleshooting next time a bogus session appears to be copied:
    print(f'''
        {jobName=}
        {commandLine=}
        {session.session_id=}
        {session.tab.tab_id=}
        {session.window.window_id=}
    ''')

    use_ssh = was_sshed and not force_local_shell
    print(f"{force_local_shell=}, {was_sshed=}, {use_ssh=}, {was_xonsh=}")
    if was_sshed:
        if force_local_shell:
            # force local means don't reconnect over SSH, open a local terminal
            # FYI, might want to address what happens when was_ssh b/c the path then if the ssh window was opened directly to SSH isn't going to be useful
            #    but, this might be where setting advanced_working_directory_* helps when I open a new window/tab/pane to track what local dir to come back to...
            #    OR, how about open it to home dir?
            new_profile.set_use_custom_command("No")
            print(f"was_sshed:force_local_shell")
        else:
            # Wrap the original SSH command in a fish invocation, that way if the SSH connection dies (i.e. shutdown remote) the window/tab/pane won't close b/c fish will run on after SSH dies
            # this does mean I'll have to double exit to close these windows too, so we'll see if I like this or not
            # default_shell = "/opt/homebrew/bin/fish"
            default_shell = os.getenv("SHELL", None)
            if default_shell == None:
                raise Exception("SHELL environment variable not set, cannot open default shell")
            escaped_cmd = commandLine.replace('"', '\\"')
            # Use -C so the fish shell stays alive after running the SSH command.
            if default_shell.endswith("fish"):
                new_profile.set_command(f"{default_shell} -C \"{escaped_cmd}\"")
            elif default_shell.endswith("xonsh"):
                # Set env var to run init command and keep xonsh open after SSH exits
                # b/c xonsh has no equivalent `fish -C` arg that lets you run an init command + then keeping shell open after command exits (interactive shell)
                # FYI wrap full "name=value" in the ""s... not just the value
                new_profile.set_command(f"/usr/bin/env \"XONSH_WES_INTERACTIVE_INIT_COMMAND={escaped_cmd}\" {default_shell}")
            else:
                print(f"default shell {default_shell} is not supported yet, you need to find the equivlanet of `fish -C` for keeping shell open after command exits")
                raise NotImplementedError(f"Shell {default_shell} not supported")

            new_profile.set_use_custom_command("Yes")
            print(f"was_sshed:escaped_cmd {escaped_cmd=}")
            # PRN also replicate bash over ssh on build21 for strace demos there?
    else:
        # * at least for duration of course, launch bash shell... when in bash in current session
        # that way no accidents when I don't realize I'm not in bash b/c I've replicated all my abbrs bash can feel like fish at times ;)
        was_bash = jobName == "bash"
        if force_local_shell:
            # force fish when splitting from another local shell
            #
            # * old, hardcoded fish path
            # new_profile.set_command("/opt/homebrew/bin/fish --login")
            # new_profile.set_use_custom_command("Yes")
            #
            # * use $SHELL instead
            default_shell = os.getenv("SHELL", None)
            if default_shell == None:
                raise Exception("SHELL environment variable not set, cannot open default shell")
            new_profile.set_command(f"{default_shell} --login")
            new_profile.set_use_custom_command("Yes")

            print("was local => force_local_shell")
        elif was_bash:
            HOME = os.getenv("HOME")
            # if using bash (locally) then mirror that in new tab
            # ALLOW iterm to pass env vars that are crucial for a new top-level shell
            #   your startup files can override as needed (i.e. currently they will change path to be consistent)
            # PRN would be nice to use fish shell path precedence for this
            bash_cmd = f"{HOME}/repos/github/g0t4/bash/bash --login"
            print(f"BASH LOCAL: {bash_cmd}")
            new_profile.set_command(bash_cmd)
            new_profile.set_use_custom_command("Yes")
            print("was local => was_bash")
        elif was_xonsh:
            # need full path to xonsh
            # FYI I don't think my check above for xonsh is reliably working (might be install approach alters it or not... also keep in mind you can install xonsh into a venv, i.e. diff version, so really just use the below code to clone the profile as-is even for xonsh case, right?)
            HOME = os.getenv("HOME")
            xonsh_cmd = f"{HOME}/.local/bin/xonsh"
            new_profile.set_command(xonsh_cmd)  # iterm is only macOS, so its safe to do this :)
            new_profile.set_use_custom_command("Yes")
            print("was local => was_xonsh")
        else:
            new_profile.set_use_custom_command("No")  # FYI "No" is default for Custom Command
            print("was local => keep command")

        # {current_profile.__props=} # ridiculous how much trouble iterm goes to, to hide this shit

    print(f'''
         {current_profile._simple_get("Command")=}
         {current_profile._simple_get("Custom Command")=}
         {new_profile.values["Command"]=}
         {new_profile.values["Custom Command"]=}
    ''')

    return new_profile, use_ssh


async def get_path(session: iterm2.Session) -> str:
    # default to using split_path to avoid issues with path being unreliable
    #   i.e. over SSH when running a program the path changes back to a local path!
    #     once program completes it reverts to remote path
    #     I capture split_path myself --on-variable PWD so it is always what I want
    split_path = await session.async_get_variable("user.split_path")
    if split_path is not None:
        print(f"using split_path: {split_path}")
        return split_path

    path = await session.async_get_variable("path")
    print(f"WARNING: no user.split_path found, using path: {path}")
    return path


async def wes_new_window(connection: iterm2.Connection, force_local=False):
    current_window = await get_current_window(connection)
    if current_window is None:
        log("UNEXPECTED NO PRIOR WINDOW, opening new window")
        # this is not possible AFAIK right now b/c you have to have a window open to invoke keyboard monitor handlers
        await iterm2.Window.async_create(connection)
        return
    session = await get_current_session_throw_if_none(connection)
    new_profile, use_ssh = await prepare_new_profile(session, force_local)

    path = await get_path(session)

    new_window = await iterm2.Window.async_create(connection, profile_customizations=new_profile)
    if new_window is None:
        raise Exception("UNEXPECTED NO WINDOW CREATED")

    if force_local or not use_ssh:
        return

    new_session = get_current_session_for_window_throw_if_none(new_window)
    new_path = await new_session.async_get_variable("path")
    log(f"new_path: {new_path}, path: {path}")
    if new_path != path:
        await new_session.async_send_text(f"cd {path}; clear\n")
        # clear does same as Cmd+K (clears scrollback, not just screen)


async def wes_new_tab(connection, force_local=False):
    session = await get_current_session_throw_if_none(connection)

    current_window = session.window
    print(f"{current_window=}")
    assert current_window is not None

    new_profile, use_ssh = await prepare_new_profile(session, force_local)
    print()

    path = await get_path(session)

    new_tab = await current_window.async_create_tab(profile_customizations=new_profile)
    if new_tab is None:
        raise Exception("UNEXPECTED NO TAB CREATED")

    if force_local or not use_ssh:
        return new_tab

    new_session = get_current_session_for_current_tab_throw_if_none(new_tab)

    # FYI I don't need to check for SSH, just let it always CD, NBD!
    #   right now variables are not set for what appears to be an unpredictable delay, so for SSSH tabs just CD always...
    #   it is possible I am doing something wrong... that said,
    #     if I introduce delays then variables appear set though it seems they go through an initialization process and I can end up catching them before they are fully set
    #     I cannot wait 1+ second to see what the remote path is
    # new_path = await new_session.async_get_variable("path")
    # print(f"new_path: {new_path}, path: {path}")
    #
    # ALSO, the original path is not always the remote path!
    #     must be a shell integration issue?

    await new_session.async_send_text(f"cd {path}; clear\n")
    return new_tab


# *** split panes:
async def wes_split_pane(connection: iterm2.Connection, split_vert: bool = False, force_local=False):
    # *** FYI force_local not passed to this func yet by any wes.py handlers
    log(f"Splitting pane, vertical={split_vert}")

    current_session = await get_current_session_throw_if_none(connection)
    new_profile, use_ssh = await prepare_new_profile(current_session, force_local)

    path = await get_path(current_session)

    new_session = await current_session.async_split_pane(vertical=split_vert, profile_customizations=new_profile)
    if new_session is None:
        raise Exception("UNEXPECTED NO SESSION CREATED")

    if force_local or not use_ssh:
        return

    await new_session.async_send_text(f"cd {path}; clear\n")


# *** replace pane (split + close original):
async def wes_replace_pane(connection: iterm2.Connection, force_local=False, then: Callable[[], Awaitable[None]] | None = None):
    # Split the current pane, then close the original (focus moves to new pane)
    # effectively "replacing" the current pane with a fresh one

    current_session = await get_current_session_throw_if_none(connection)
    new_profile, use_ssh = await prepare_new_profile(current_session, force_local)

    path = await get_path(current_session)

    new_session = await current_session.async_split_pane(vertical=False, profile_customizations=new_profile)
    if new_session is None:
        raise Exception("UNEXPECTED NO SESSION CREATED")

    jobName = await current_session.async_get_variable("jobName")  # see inspector for vars

    async def ctrl_c_clear():
        await current_session.async_send_text("\x03")  # ctrl+c (clear)

    if jobName is not None and (jobName.lower().startswith("python")  # xonsh python mode reports "Python"; other installs show python3.14
                                or jobName in ["fish", "bash", "zsh", "lldb", "gdb"]):
        # * quit shell so history saves in xonsh
        # shell command line must be empty to quit
        # FYI xonsh needs slight delay after ctrl+c (clear) and before ctrl+d (quit) to close it... I'm sure other shells need this too and I just missed it b/c I was closing the pane regardless!
        #  thus I moved the logic (next) to `cd+clear` in the new pane ahead of Ctrl+D (see below, when applicable) which gives a natural delay
        await ctrl_c_clear()
    else:
        # unknown job: no known quit mechanism, just send ctrl+d and skip the ctrl+c clear
        log(f"do not have a mechanism to quit {jobName=}, skipping to just close pane")

    async def ctrl_d_quit():
        await current_session.async_send_text("\x04")  # ctrl+d (exit)

    then = then or NOOP
    if force_local or not use_ssh:
        await ctrl_d_quit()
        await then()
        return

    await new_session.async_send_text(f"cd {path}; clear\n")

    await ctrl_d_quit()

    await then()

    # FYI if it was a nested shell, the window will remain open which is fine! let me close it for now
    # - no reason to warn unless I get confused about this later on...
    # - alternative is to keep closing shells (loop) until all nested shells are gone (maybe go this route if I want later)
    #
    # await current_session.async_close() # no need to close explicitly b/c Ctrl+D will do this for me now!
    # - I only needed to close when I wasn't quitting the shell
