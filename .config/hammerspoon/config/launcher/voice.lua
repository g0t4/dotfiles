local M = {}
local active
local vad = os.getenv("HOME") .. "/Library/Application Support/pywhispercpp/models/ggml-silero-v6.2.0.bin"
local model = os.getenv("HOME") .. "/Library/Application Support/pywhispercpp/models/ggml-large-v3-turbo.bin"

function M.clean(text)
    local value = text:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", ""):gsub("[.,!]+$", "")
    if value:match("^%[.*%]$") or value:match("^%(.*%)$") then return "" end
    return value
end

local function finish(session, message)
    if session.timer then session.timer:stop() end
    if session.alert then hs.alert.closeSpecific(session.alert, 0) end
    if session.path then os.remove(session.path) end
    if session.socket then session.socket:disconnect() end
    if session.limit then session.limit:stop() end
    if active ~= session then return end
    active = nil
    if message then hs.alert.show(message) end
end

function M.cancel()
    local session = active
    if not session then return end
    finish(session)
    if session.task and session.task:isRunning() then session.task:terminate() end
end

local function timeout(session, seconds)
    session.timer = hs.timer.doAfter(seconds, function()
        if active == session then
            M.cancel()
            hs.alert.show("Voice input timed out")
        end
    end)
end

local function transcribe(session, code)
    if active ~= session then os.remove(session.path) return end
    if code ~= 0 and code ~= 255 then
        finish(session, "Cannot record · Check Hammerspoon microphone access")
        return
    end
    session.timer:stop()
    hs.alert.closeSpecific(session.alert, 0)
    session.alert = hs.alert.show("Transcribing locally…", 30)
    session.phase = "transcribing"
    session.task = hs.task.new("/opt/homebrew/bin/whisper-cli", function(status, stdout)
        if active ~= session then return end
        local text = M.clean(stdout or "")
        if status ~= 0 then finish(session, "Whisper transcription failed") return end
        if text == "" then finish(session, "No speech detected") return end
        finish(session)
        session.apply(text)
    end, {"-m", model, "--vad", "-vm", vad, "-nt", "-np", "-l", "en", "--prompt", "Codex. Clanker. Apps. Codex.", session.path})
    if not session.task or not session.task:start() then
        finish(session, "Cannot start whisper-cli")
        return
    end
    timeout(session, 30)
end

function M.busy()
    return active ~= nil
end

function M.stop()
    if active and active.phase == "recording" then
        active.phase = "stopping"
        if active.socket then
            active.socket:write([[{"type":"dictation_stop"}]] .. "\n")
            active.timer:stop()
            timeout(active, 10)
            hs.alert.closeSpecific(active.alert, 0)
            active.alert = hs.alert.show("Finishing…", 10)
        else
            active.task:interrupt()
        end
    elseif active and active.phase == "connecting" then
        M.cancel()
    end
end

local function recordFile(apply)
    if not hs.fs.attributes(vad) then hs.alert.show("Install voiced speech detection") return end
    if not hs.fs.attributes(model) then hs.alert.show("Missing local Whisper model") return end
    local mic = hs.audiodevice.defaultInputDevice()
    if not mic then hs.alert.show("No input device") return end
    local session = {path = hs.fs.temporaryDirectory() .. hs.host.uuid() .. ".wav",
        phase = "recording", apply = apply}
    active = session
    session.task = hs.task.new("/opt/homebrew/bin/ffmpeg", function(code)
        transcribe(session, code)
    end, {"-nostdin", "-loglevel", "error", "-f", "avfoundation", "-i", ":" .. mic:name(),
        "-t", "20", "-ac", "1", "-ar", "16000", session.path})
    if not session.task or not session.task:start() then finish(session, "Cannot start ffmpeg") return end
    session.alert = hs.alert.show("Listening · ⌥⇧Space or Return finish · Esc cancel", 25)
    timeout(session, 25)
end

local socketPath = os.getenv("HOME") .. "/.local/state/ask-openai/voiced.sock"

function M.toggle(apply, preview)
    if active then M.stop() return end
    if not hs.socket or not hs.fs.attributes(socketPath) then return recordFile(apply) end
    local session = {phase = "connecting"}
    active = session
    local function fallback()
        if active ~= session then return end
        finish(session)
        recordFile(apply)
    end
    session.timer = hs.timer.doAfter(0.5, fallback)
    local socket
    socket = hs.socket.new(function(line)
        if active ~= session then return end
        local event = hs.json.decode(line)
        if not event then finish(session, "Invalid voiced reply") return end
        if event.type == "hello" then
            if event.private_dictation ~= 1 then return fallback() end
            session.timer:stop()
            timeout(session, 8)
            socket:write([[{"type":"dictation_start","launcher":true}]] .. "\n")
        elseif event.type == "error" then
            finish(session, event.message or "Voice input failed")
            return
        elseif event.type == "status" and event.state == "listening" then
            session.timer:stop()
            timeout(session, 30)
            session.phase = "recording"
            session.limit = hs.timer.doAfter(20, function() if active == session then M.stop() end end)
            session.alert = hs.alert.show("Listening · ⌥⇧Space or Return finish · Esc cancel", 22)
        elseif event.type == "transcription" then
            local text = M.clean(event.text or "")
            if event.final then
                local submit = session.phase == "stopping" and text ~= ""
                finish(session, text == "" and "No speech detected" or nil)
                if submit then apply(text) end
                return
            elseif preview and text ~= "" and session.phase == "recording" then
                preview(text)
            end
        elseif event.type == "status" and event.state == "idle" then
            finish(session, "No speech detected")
            return
        end
        if active == session then socket:read("\n") end
    end)
    session.socket = socket
    socket:connect(socketPath, function()
        if active ~= session then return end
        socket:write([[{"type":"hello"}]] .. "\n")
        socket:read("\n")
    end)
end

return M
