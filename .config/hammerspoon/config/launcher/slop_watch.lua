local M = {}
local home = os.getenv("HOME")
local state = home .. "/.local/state/slop-watch/"
local picker, notification
local tasks = {}

local function readStatus()
    local file = io.open(state .. "status.json")
    if not file then return end
    local data = file:read("*a")
    file:close()
    return hs.json.decode(data)
end

local function choose(rows, callback)
    picker = hs.chooser.new(function(choice)
        if choice then callback(choice) end
    end)
    picker:choices(rows):show()
end

local function reveal(path)
    require("config.launcher.pip_rot").reveal({path})
end

local function confirm(item, action, label)
    choose({
        {text = "Cancel", subText = item.path},
        {text = "Confirm " .. label, subText = item.path, confirmed = true},
    }, function(choice)
        if not choice.confirmed then return end
        local task
        task = hs.task.new(home .. "/.local/bin/slop-watch", function(code, _, err)
            tasks[task] = nil
            hs.alert.show(code == 0 and "Done · status updates within a minute"
                or (err:match("error: ([^\n]+)") or "Log action failed"))
        end, {action, item.path, item.identity})
        if task and task:start() then tasks[task] = true else hs.alert.show("Cannot start slop-watch") end
    end)
end

local function actions(item)
    choose({
        {text = "Reveal in Pip Rot", subText = item.path},
        {text = "Roll Over", subText = "Rename closed log with timestamp", action = "roll"},
        {text = "Move to Trash", subText = "Closed logs only · Finder Put Back", action = "trash"},
    }, function(choice)
        if choice.action then confirm(item, choice.action, choice.text) else reveal(item.path) end
    end)
end

function M.rows(status)
    local rows = {}
    if os.time() - status.at > 180 then
        table.insert(rows, {text = "Stale status · check launchd", subText = os.date("%c", status.at)})
    end
    for name, check in pairs(status.checks) do
        for key, message in pairs(check.alerts) do
            local item = name == "files" and check.details.files and check.details.files[key]
            table.insert(rows, {text = message, subText = item and item.path or name .. " · Show incident log", item = item})
        end
    end
    table.insert(rows, {text = "Slop Watch · " .. #rows .. " issues", subText = os.date("%c", status.at) .. " · Show status.json", status = true})
    table.insert(rows, {text = "Incident History", subText = "Reveal incidents.jsonl"})
    return rows
end

function M.show()
    local status = readStatus()
    if not status then hs.alert.show("No Slop Watch status yet") return end
    choose(M.rows(status), function(choice)
        local item = choice.item
        if item then
            if item.log then actions(item) else reveal(item.path) end
        else
            reveal(state .. (choice.status and "status.json" or "incidents.jsonl"))
        end
    end)
end

function M.notify()
    local status = readStatus()
    if not status or #status.notice == 0 then return end
    notification = hs.notify.new(function() M.show() end, {
        title = "Slop Watch · " .. #status.notice .. " new",
        informativeText = table.concat(status.notice, "\n", 1, math.min(3, #status.notice)),
    })
    notification:send()
end

return M
