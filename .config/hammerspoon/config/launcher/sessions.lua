local M = {}
local root = os.getenv("HOME") .. "/repos/github/g0t4/dotfiles"
local tasks = {}
local modes = {codex = "c ", clanker = "clanker ", apps = "a "}
modes.clinker = modes.clanker

function M.spoken(text)
    local word, rest = text:match("^(%a+)[,.:!?%s%-]*(.*)$")
    local prefix = word and modes[word:lower()]
    if not prefix or text:match("^%a+[^%a%s,.:!?%-]") then return text end
    return prefix .. rest
end

function M.direct(text)
    local name = text:lower():match("^(%a+)[%s.,!?]*$")
    if name == "clinker" then return "clanker" end
    if name == "codex" or name == "clanker" then return name end
end

function M.parse(text)
    for _, name in ipairs({"codex", "clanker", "c"}) do
        local query = text:match("^" .. name .. " (.*)")
        if query or text == name and name ~= "c" then
            return name == "c" and "codex" or name, query or ""
        end
    end
end

local function fresh(kind, cwd)
    return {text = "New " .. (kind == "codex" and "Codex" or "Clanker") .. " session in " .. cwd:match("[^/]+$"),
        subText = cwd .. " · ↩ Open in iTerm", sessionKind = kind, sessionDirectory = cwd}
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
    local repo = query:match("^[Ii][Nn]%s+(.*)") or (query:lower() == "in" and "")
    local rows = {}
    if query:match("^%s*$") then
        rows[1] = fresh(kind, root)
        callback(id, rows)
    end
    local task = run(repo and "repos" or "search", kind, repo or query, function(code, stdout)
        if cancelled then return end
        local ok, entries = pcall(hs.json.decode, stdout)
        if code ~= 0 or not ok or type(entries) ~= "table" then
            table.insert(rows, {text = repo and "Cannot list repositories" or ("Cannot read " .. kind .. " sessions"), sessionInfo = true})
            callback(id, rows)
            return
        end
        for _, entry in ipairs(entries) do
            if repo then
                table.insert(rows, fresh(kind, entry.cwd))
            else
                table.insert(rows, {text = entry.title, sessionKind = kind, sessionID = entry.id,
                    subText = entry.updated .. " · " .. entry.cwd .. " · ↩ Resume in iTerm"})
            end
        end
        if #rows == 0 then
            rows[1] = {text = repo and "No matching repository" or ("No matching " .. kind .. " sessions"), subText = "Edit the filter", sessionInfo = true}
        end
        callback(id, rows)
    end)
    return function()
        cancelled = true
        if task and task:isRunning() then task:terminate() end
    end
end

function M.open(choice)
    run(choice.sessionDirectory and "new" or "open", choice.sessionKind, choice.sessionDirectory or choice.sessionID, function(code, _, stderr)
        if code ~= 0 then
            hs.alert.show(stderr:match("Session directory unavailable") or "Could not open " .. choice.sessionKind)
        end
    end)
end
function M.start(kind) M.open(fresh(kind, root)) end
return M
