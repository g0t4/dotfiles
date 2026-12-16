local M = {}
local root = os.getenv("HOME") .. "/repos/github/g0t4/dotfiles"
local tasks = {}
local modes = {codex = "c ", clanker = "clanker ", apps = "a "}

function M.spoken(text)
    local word, rest = text:match("^(%a+)[,.:!?%s%-]*(.*)$")
    local prefix = word and modes[word:lower()]
    if not prefix or text:match("^%a+[^%a%s,.:!?%-]") then return text end
    return prefix .. rest
end

local function run(action, kind, value, callback)
    local task
    task = hs.task.new(root .. "/.venv/bin/python", function(code, stdout, stderr)
        tasks[task] = nil
        callback(code, stdout, stderr)
    end, {root .. "/tools/launcher_sessions.py", action, kind, "--", value})
    if not task or not task:start() then callback(1, "", "") return end
    tasks[task] = true
    return task
end

function M.search(kind, query, id, callback)
    local cancelled = false
    local task = run("search", kind, query, function(code, stdout)
        if cancelled then return end
        local ok, entries = pcall(hs.json.decode, stdout)
        if code ~= 0 or not ok or type(entries) ~= "table" then
            callback(id, {{text = "Cannot read " .. kind .. " sessions", sessionInfo = true}})
            return
        end
        local rows = {}
        for _, entry in ipairs(entries) do
            table.insert(rows, {text = entry.title, sessionKind = kind, sessionID = entry.id,
                subText = entry.updated .. " · " .. entry.cwd .. " · ↩ Resume in iTerm"})
        end
        if #rows == 0 then
            rows[1] = {text = "No matching " .. kind .. " sessions", subText = "Edit the filter", sessionInfo = true}
        end
        callback(id, rows)
    end)
    return function()
        cancelled = true
        if task and task:isRunning() then task:terminate() end
    end
end

function M.open(choice)
    run("open", choice.sessionKind, choice.sessionID, function(code, _, stderr)
        if code ~= 0 then
            hs.alert.show(stderr:match("Session directory unavailable") or "Could not resume " .. choice.sessionKind)
        end
    end)
end
return M
