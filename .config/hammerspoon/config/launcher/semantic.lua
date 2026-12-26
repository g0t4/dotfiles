-- Optional private search provider. The launcher only knows its JSON contract.
local M = {}
local home = os.getenv("HOME")
local running = {}

function M.choice(hit)
    if hit.alias then
        local query = "sg /root:" .. hit.alias .. " "
        return { text = query, subText = "↩ Search here  ·  " .. hit.root, grepQuery = query }
    end
    local metadata = {}
    for k, v in pairs(hit) do if k ~= "text" then metadata[k] = v end end
    local path = hit.root .. "/" .. hit.path
    local preview = (hit.text or ""):gsub("%s+", " "):gsub("^ ", "")
    local pos = hit.line and (":" .. hit.line) or ""
    if hit.part then pos = pos .. string.format(" · %d/%d", hit.part, hit.parts) end
    if hit.start then pos = string.format("  %g–%gs", hit.start, hit["end"]) end
    local model = hit.model .. (hit.modality and (" /" .. hit.modality) or "") .. (hit.reranker and (" → " .. hit.reranker) or "")
    local image
    if hit.kind ~= "text" then
        image = hs.image.imageFromPath(home .. "/.cache/semantic-grep-lab/thumbs/" .. hit.id .. ".jpg")
    end
    return {
        text = preview ~= "" and preview or ((hit.path:match("[^/]+$") or hit.path) .. pos),
        subText = "⌥→ Info  ·  " .. model .. "  ·  " .. (hit.root:match("[^/]+$") or hit.root) .. "/" .. hit.path .. pos,
        path = path, image = image or hs.image.iconForFile(path),
        grepHit = metadata, grepStart = hit.start, grepCode = hit.text,
    }
end

function M.search(query, id, callback)
    local timer, task, cancelled
    local function status(text)
        callback(id, {{text = text, subText = "sg green triangle   ·   /roots   ·   /video   /audio   /fused   /image   /domain:py   /rj   /rq   /test"}})
    end
    if not query:find("%S") then
        status("Search indexed files with slop_grep")
        return function() end
    end
    status("Searching…")
    timer = hs.timer.doAfter(0.22, function()
        if cancelled then return end
        task = hs.task.new(home .. "/.local/bin/slop_grep", function(code, out, err)
            task = nil
            if cancelled then return end
            if code ~= 0 then status(err:match("[^\n]+") or "Search failed"); return end
            local ok, hits = pcall(hs.json.decode, out)
            if not ok or type(hits) ~= "table" then status("Invalid search response"); return end
            local rows = {}
            for _, hit in ipairs(hits) do rows[#rows+1] = M.choice(hit) end
            if #rows == 0 then status("No matches"); return end
            callback(id, rows)
        end, {"--json", "--", query})
        if not task or not task:start() then
            task = nil
            status("Install slop_grep in ~/.local/bin")
        end
    end)
    return function()
        cancelled = true
        timer:stop()
        if task then task:terminate() end
    end
end

function M.open(choice)
    -- Text and images fall through to the launcher's default file handler.
    if not choice.grepStart then return false end
    local cmd = home .. "/.nix-profile/bin/mpv"
    local args = {"--start=" .. choice.grepStart, "--", choice.path}
    if not hs.fs.attributes(cmd) then return false end
    local task
    task = hs.task.new(cmd, function(code)
        running[task] = nil
        if code ~= 0 then hs.alert.show("Could not open search result") end
    end, args)
    if not task or not task:start() then return false end
    running[task] = true
    return true
end

return M
