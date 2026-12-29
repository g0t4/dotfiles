local log = require("config.logs").launcher()
local M = {}

-- File actions menu for selected files (like Alfred's file actions)
local chooser = nil
local trashTasks = {}
local terminalTasks = {}

local function shellQuote(value)
    return "'" .. value:gsub("'", "'\\''") .. "'"
end

-- Helper to get just filename from path
local function getFilename(path)
    return path:match("^.+/(.+)$") or path
end

-- Format file size for display
local function formatSize(bytes)
    if not bytes then return nil end
    if bytes < 1024 then
        return string.format("%d B", bytes)
    elseif bytes < 1024 * 1024 then
        return string.format("%.1f KB", bytes / 1024)
    elseif bytes < 1024 * 1024 * 1024 then
        return string.format("%.1f MB", bytes / (1024 * 1024))
    else
        return string.format("%.1f GB", bytes / (1024 * 1024 * 1024))
    end
end

-- Format relative time for display
local function formatTimeAgo(timestamp)
    if not timestamp then return nil end
    local diff = os.time() - timestamp
    if diff < 60 then
        return "just now"
    elseif diff < 3600 then
        local mins = math.floor(diff / 60)
        return mins .. (mins == 1 and " min ago" or " mins ago")
    elseif diff < 86400 then
        local hours = math.floor(diff / 3600)
        return hours .. (hours == 1 and " hour ago" or " hours ago")
    elseif diff < 604800 then
        local days = math.floor(diff / 86400)
        return days .. (days == 1 and " day ago" or " days ago")
    else
        return os.date("%b %d, %Y", timestamp)
    end
end

-- Build a rich summary string for selected files
local function buildSummary(paths)
    if #paths == 1 then
        local path = paths[1]
        local attrs = hs.fs.attributes(path)
        local parts = { getFilename(path) }
        if attrs then
            if attrs.mode == "directory" then
                table.insert(parts, "folder")
            elseif attrs.size then
                table.insert(parts, formatSize(attrs.size))
            end
            if attrs.modification then
                table.insert(parts, formatTimeAgo(attrs.modification))
            end
        end
        return table.concat(parts, " · ")
    else
        -- Multiple files: aggregate size
        local totalSize = 0
        local dirCount = 0
        local fileCount = 0
        for _, path in ipairs(paths) do
            local attrs = hs.fs.attributes(path)
            if attrs then
                if attrs.mode == "directory" then
                    dirCount = dirCount + 1
                else
                    fileCount = fileCount + 1
                    totalSize = totalSize + (attrs.size or 0)
                end
            end
        end
        local parts = {}
        if fileCount > 0 then
            table.insert(parts, fileCount .. (fileCount == 1 and " file" or " files"))
        end
        if dirCount > 0 then
            table.insert(parts, dirCount .. (dirCount == 1 and " folder" or " folders"))
        end
        if totalSize > 0 then
            table.insert(parts, formatSize(totalSize))
        end
        return table.concat(parts, " · ")
    end
end

local slopReelBundleID = "com.g0t4.slop-reel"
local videoExtensions = {
    mp4 = true, mov = true, m4v = true, mkv = true, webm = true, avi = true,
    mpg = true, mpeg = true, mts = true, m2ts = true, ts = true, ogv = true,
}

local function allVideos(paths)
    for _, path in ipairs(paths) do
        local extension = getFilename(path):match("%.([^%.]+)$")
        if not extension or not videoExtensions[extension:lower()]
            or hs.fs.attributes(path, "mode") ~= "file" then
            return false
        end
    end
    return true
end

-- Build the actions list for selected files
local function buildActions(paths)
    if #paths == 0 then
        return {{
            text = "No files selected",
            subText = "Select files in Finder or Pip Rot first",
            image = hs.image.imageFromName("NSCaution"),
        }}
    end

    local summary = buildSummary(paths)

    local actions = {}

    if #paths == 1 and hs.fs.attributes(paths[1], "mode") == "directory" then
        table.insert(actions, {
            text = "New Nested Folder",
            subText = "Create a folder inside " .. getFilename(paths[1]),
            action = "new_nested_folder",
            paths = paths,
            image = hs.image.imageFromName("NSFolder"),
        })
    end

    -- Copy path(s)
    table.insert(actions, {
        text = "Copy Path",
        subText = summary,
        action = "copy_path",
        paths = paths,
        image = hs.image.imageFromName("NSPathTemplate"),
    })

    -- Copy file contents
    table.insert(actions, {
        text = "Copy File Contents",
        subText = summary,
        action = "copy_contents",
        paths = paths,
        image = hs.image.imageFromName("NSMultipleDocuments"),
    })

    -- Copy filename(s)
    table.insert(actions, {
        text = "Copy Filename",
        subText = summary,
        action = "copy_filename",
        paths = paths,
        image = hs.image.imageFromName("NSPathTemplate"),
    })

    -- Copy as Markdown link
    table.insert(actions, {
        text = "Copy as Markdown Link",
        subText = summary,
        action = "copy_markdown",
        paths = paths,
        image = hs.image.imageFromName("NSPathTemplate"),
    })

    -- Open Terminal Here
    table.insert(actions, {
        text = "Open Terminal Here",
        subText = summary,
        action = "open_terminal",
        paths = paths,
        image = hs.image.imageFromName("NSActionTemplate"),
    })

    table.insert(actions, {
        text = "Reveal in  Pip Rot",
        subText = summary,
        action = "reveal_pip_rot",
        paths = paths,
        image = hs.image.imageFromPath(os.getenv("HOME") .. "/repos/github/g0t4/dotfiles/tools/pip-rot/assets/pip-rot.png"),
    })

    -- Reveal in Finder (useful if triggered from non-Finder app later)
    table.insert(actions, {
        text = "Reveal in Finder",
        subText = summary,
        action = "reveal",
        paths = paths,
        image = hs.image.imageFromName("NSRevealFreestandingTemplate"),
    })

    if allVideos(paths) then
        local appPath = hs.application.pathForBundleID(slopReelBundleID)
        table.insert(actions, {
            text = "Open as Slop Reel Playlist",
            subText = summary,
            action = "open_slop_reel",
            paths = paths,
            image = appPath and hs.image.iconForFile(appPath) or hs.image.imageFromName("NSActionTemplate"),
        })
    end

    -- Open with...
    table.insert(actions, {
        text = "Open With...",
        subText = "Choose application",
        action = "open_with",
        paths = paths,
        image = hs.image.imageFromName("NSShareTemplate"),
    })

    -- Diff (only for exactly 2 files)
    if #paths == 2 and hs.fs.attributes(paths[1], "mode") == "file"
        and hs.fs.attributes(paths[2], "mode") == "file" then
        table.insert(actions, {
            text = "Compare File Contents",
            subText = getFilename(paths[1]) .. " vs " .. getFilename(paths[2]),
            action = "diff",
            paths = paths,
            image = hs.image.imageFromName("NSColumnViewTemplate"),
        })
    end

    -- Move to Trash
    table.insert(actions, {
        text = "Move to Trash",
        subText = summary,
        action = "trash",
        paths = paths,
        image = hs.image.imageFromName("NSTrashFull"),
    })

    return actions
end

-- Execute the chosen action
local function onChoice(choice)
    if not choice or not choice.action then
        return
    end

    if choice.action == "close_other_reels" then
        require("config.launcher.app_actions").closeOtherReels(choice.app_context)
        return
    end

    if choice.action == "restart_app" then
        require("config.launcher.app_actions").restart(choice.app_context)
        return
    end

    if choice.action == "pip_rot_folder" then
        require("config.launcher.app_actions").folderAction(choice.app_context, choice.command)
        return
    end

    local paths = choice.paths

    if choice.action == "new_nested_folder" then
        local script = os.getenv("HOME") .. "/repos/github/g0t4/dotfiles/misc/alfred/file-actions/finder-new-nested-folder.applescript"
        local task = hs.task.new("/usr/bin/osascript", function(exitCode, _, stderr)
            -- Canceling the name prompt is an expected outcome (AppleScript error -128).
            if exitCode ~= 0 and not (stderr or ""):find("(-128)", 1, true) then
                log:error("New Nested Folder failed:", stderr)
                hs.alert.show("Could not create nested folder")
            end
        end, {script})
        if not task or not task:start() then
            hs.alert.show("Could not start New Nested Folder")
        end

    elseif choice.action == "copy_contents" then
        local contents = {}
        local skipped = 0
        for _, path in ipairs(paths) do
            local attrs = hs.fs.attributes(path)
            if attrs and attrs.mode == "directory" then
                skipped = skipped + 1
            else
                local file = io.open(path, "r")
                if file then
                    local data = file:read("*all")
                    file:close()
                    if data then
                        if #paths > 1 then
                            table.insert(contents, "--- " .. getFilename(path) .. " ---\n" .. data)
                        else
                            table.insert(contents, data)
                        end
                    end
                else
                    skipped = skipped + 1
                end
            end
        end
        if #contents > 0 then
            hs.pasteboard.setContents(table.concat(contents, "\n\n"))
            local msg = #contents == 1 and "Contents copied" or #contents .. " files copied"
            if skipped > 0 then
                msg = msg .. " (" .. skipped .. " skipped)"
            end
            hs.alert.show(msg)
        else
            hs.alert.show("No readable file contents")
        end

    elseif choice.action == "copy_path" then
        local escaped = {}
        for _, path in ipairs(paths) do
            -- Backslash-escape shell metacharacters
            table.insert(escaped, (path:gsub("([%s%(%)%&%;%|%<%>%*%?%[%]%#%$%!%'%\"%\\])", "\\%1")))
        end
        local pathStr = table.concat(escaped, "\n")
        hs.pasteboard.setContents(pathStr)
        if #paths == 1 then
            hs.alert.show("Copied: " .. escaped[1])
        else
            hs.alert.show("Copied " .. #paths .. " paths")
        end

    elseif choice.action == "copy_filename" then
        local names = {}
        for _, path in ipairs(paths) do
            table.insert(names, getFilename(path))
        end
        local nameStr = table.concat(names, "\n")
        hs.pasteboard.setContents(nameStr)
        if #names == 1 then
            hs.alert.show("Copied: " .. names[1])
        else
            hs.alert.show("Copied " .. #names .. " filenames")
        end

    elseif choice.action == "copy_markdown" then
        local links = {}
        for _, path in ipairs(paths) do
            local name = getFilename(path)
            table.insert(links, string.format("[%s](file://%s)", name, path))
        end
        local linkStr = table.concat(links, "\n")
        hs.pasteboard.setContents(linkStr)
        if #links == 1 then
            hs.alert.show("Copied link: " .. links[1])
        else
            hs.alert.show("Copied " .. #links .. " markdown links")
        end

    elseif choice.action == "terminal_with_filename" then
        local repo = os.getenv("HOME") .. "/repos/github/g0t4/dotfiles"
        local task
        task = hs.task.new(repo .. "/.venv/bin/python", function(code, _, stderr)
            terminalTasks[task] = nil
            if code ~= 0 then
                log:error("Terminal with filename failed:", stderr)
                hs.alert.show("Could not open iTerm with filename")
            end
        end, {repo .. "/iterm2/terminal_with_filename.py", paths[1]})
        if task and task:start() then
            terminalTasks[task] = true
        else
            hs.alert.show("Could not start iTerm helper")
        end

    elseif choice.action == "open_terminal" then
        for _, path in ipairs(paths) do
            -- Resolve directory: if path is a file, use its containing folder
            local dir = path
            local attrs = hs.fs.attributes(path)
            if attrs and attrs.mode ~= "directory" then
                dir = path:match("^(.+)/[^/]+$") or path
            end
            -- Open iTerm at the resolved directory
            M.openPath({"-a", "iTerm", dir})
        end

    elseif choice.action == "dropbox_offline" then
        require("config.launcher.dropbox").offline(paths)

    elseif choice.action == "reveal_pip_rot" then
        require("config.launcher.pip_rot").reveal(paths)

    elseif choice.action == "reveal" then
        for _, path in ipairs(paths) do
            M.openPath({"-R", path})
        end

    elseif choice.action == "open_slop_reel" then
        local manifest = os.tmpname() .. ".slop-reel-playlist"
        local file, error = io.open(manifest, "w")
        if not file then
            log:error("Could not create Slop Reel playlist:", error)
            hs.alert.show("Could not create Slop Reel playlist")
            return
        end
        file:write(hs.json.encode({version = 1, paths = paths}))
        file:close()
        local task
        task = hs.task.new(
            "/usr/bin/open",
            function(code, _, stderr)
                if code ~= 0 then
                    os.remove(manifest)
                    log:error("Open Slop Reel playlist failed:", stderr)
                    hs.alert.show("Could not open Slop Reel playlist")
                end
            end,
            {"-b", slopReelBundleID, manifest}
        )
        if not task or not task:start() then
            os.remove(manifest)
            hs.alert.show("Could not start Slop Reel")
        end

    elseif choice.action == "open_with" then
        -- Show app chooser for "Open With"
        M.showOpenWith(paths)

    elseif choice.action == "diff" then
        require("config.launcher.compare_files").compare(paths, choice.file_context)

    elseif choice.action == "trash" then
        local args = {"-F"}
        for _, path in ipairs(paths) do table.insert(args, path) end
        local task
        task = hs.task.new("/opt/homebrew/bin/trash", function(code, _, stderr)
            trashTasks[task] = nil
            if code ~= 0 then
                log:error("Move to Trash failed:", stderr)
                hs.alert.show("Some items could not be moved to Trash")
            else
                hs.alert.show("Moved " .. #paths .. " item(s) to Trash")
            end
        end, args)
        if task then
            trashTasks[task] = true
            if not task:start() then
                trashTasks[task] = nil
                hs.alert.show("Could not start trash")
            end
        else
            hs.alert.show("Could not start trash")
        end
    end
end

-- Pass paths as arguments, preserving spaces, quotes, dollars, and newlines.
function M.openPath(args)
    local task = hs.task.new("/usr/bin/open", function(code, _, stderr)
        if code ~= 0 then
            log:error("Open failed:", stderr)
            hs.alert.show("Could not open path")
        end
    end, args)
    if not task or not task:start() then hs.alert.show("Could not start open") end
end

-- Show "Open With" app chooser
function M.showOpenWith(paths)
    local appChooser = hs.chooser.new(function(choice)
        if not choice or not choice.appPath then
            return
        end
        for _, path in ipairs(paths) do
            M.openPath({"-a", choice.appPath, path})
        end
    end)

    appChooser:bgDark(true)
    appChooser:fgColor({red=1.0, green=1.0, blue=1.0})
    appChooser:subTextColor({red=0.6, green=0.6, blue=0.6})
    appChooser:width(50)

    -- Search for apps with mdfind
    appChooser:queryChangedCallback(function(query)
        if query == "" then
            appChooser:choices({})
            return
        end

        local escaped = query:gsub("'", "'\\''")
        local mdfind_query = string.format(
            "kMDItemContentType == 'com.apple.application-bundle' && kMDItemFSName == '*%s*'c",
            escaped
        )

        local output, status = hs.execute(string.format("/usr/bin/mdfind '%s'", mdfind_query))
        if not status then return end

        local results = {}
        for line in output:gmatch("[^\n]+") do
            local appName = line:match("([^/]+)%.app$")
            if appName then
                table.insert(results, {
                    text = appName,
                    subText = line,
                    appPath = line,
                    image = hs.image.iconForFile(line),
                })
            end
            if #results >= 20 then break end
        end

        appChooser:choices(results)
    end)

    appChooser:show()
end

-- Show file actions menu
function M.show()
    local context = require("config.launcher.action_context").capture()
    local paths = context and context.paths or {}
    local actions = buildActions(paths)
    local targets = require("config.launcher.dropbox").targets(context)
    if targets then
        table.insert(actions, {
            text = "Dropbox · Make available offline",
            subText = buildSummary(targets),
            action = "dropbox_offline",
            paths = targets,
        })
    end
    -- A current-directory fallback is useful for navigation, never for Trash.
    if context and context.source == "pip-rot" and context.selection_explicit ~= true then
        for index = #actions, 1, -1 do
            if actions[index].action == "trash" then table.remove(actions, index) end
        end
    end
    if context and context.source == "pip-rot" then
        if context.selection_explicit and #paths == 1 and hs.fs.attributes(paths[1], "mode") == "file" then
            table.insert(actions, {
                text = "Open Terminal with Filename",
                subText = "Prefill Xonsh · " .. getFilename(paths[1]),
                action = "terminal_with_filename",
                paths = paths,
                image = hs.image.imageFromName("NSActionTemplate"),
            })
        end
        for index = #actions, 1, -1 do
            if actions[index].action == "new_nested_folder" then table.remove(actions, index) end
        end
    end
    for _, action in ipairs(actions) do
        action.context_source = context and context.source
        action.file_context = context
    end
    for _, action in ipairs(require("config.launcher.app_actions").choices(context)) do
        table.insert(actions, 1, action)
    end
    if chooser then chooser:delete() end

    chooser = hs.chooser.new(onChoice)

    -- Styling (match launcher)
    chooser:bgDark(true)
    chooser:fgColor({red=1.0, green=1.0, blue=1.0})
    chooser:subTextColor({red=0.6, green=0.6, blue=0.6})
    chooser:width(50)

    chooser:choices(actions)
    chooser:show()
end

-- Setup keybinding
function M.init()
    local previousShutdown = hs.shutdownCallback
    hs.shutdownCallback = function()
        if chooser then chooser:hide(); chooser:delete(); chooser = nil end
        if previousShutdown then previousShutdown() end
    end
    hs.hotkey.bind({"alt", "cmd"}, "/", function()
        M.show()
    end)
    -- 1XL's Close Others button. Leave the chord free in every other app.
    local close = hs.hotkey.new({"ctrl", "alt", "shift", "cmd"}, "/", function()
        require("config.launcher.app_actions").closeOtherReelsFromFocus()
    end)
    local function syncClose()
        local app = hs.application.frontmostApplication()
        if app and app:bundleID() == slopReelBundleID then close:enable() else close:disable() end
    end
    M.reelWatcher = hs.application.watcher.new(function(_, event)
        if event == hs.application.watcher.activated then syncClose() end
    end):start()
    syncClose()
    log:info("File actions initialized (alt+cmd+/)")
end

return M

