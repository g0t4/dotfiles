local M = {}
local active
local model = os.getenv("HOME") .. "/Library/Application Support/pywhispercpp/models/ggml-large-v3-turbo.bin"

function M.clean(text)
    local value = text:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", ""):gsub("[.,!]+$", "")
    if value:match("^%[.*%]$") or value:match("^%(.*%)$") then return "" end
    return value
end

local function finish(session, message)
    if session.timer then session.timer:stop() end
    if session.alert then hs.alert.closeSpecific(session.alert, 0) end
    os.remove(session.path)
    if active ~= session then return end
    active = nil
    if message then hs.alert.show(message) end
end

function M.cancel()
    local session = active
    if not session then return end
    finish(session)
    if session.task:isRunning() then session.task:terminate() end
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
    end, {"-m", model, "-nt", "-np", "-l", "en", "--prompt", "Codex. Clanker. Apps. Codex.", session.path})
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
        active.task:interrupt()
    end
end

function M.toggle(apply)
    if active then M.stop() return end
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

return M
