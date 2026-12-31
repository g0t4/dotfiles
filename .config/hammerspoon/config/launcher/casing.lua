local log = require("config.logs").launcher()

local M = {}

---@param text string
---@return string
local function strip_metadata(text)
    local result = text
    -- log:info("start    ", result)
    -- Strip prefix patterns:
    -- 1. m2-04, M2-04, etc. optionally followed by a 3+ all-caps word
    result = result:gsub("^[mM][0-9]+-[0-9]+%s+([A-Z][A-Z][A-Z]+%s+)", "")
    result = result:gsub("^[mM][0-9]+-[0-9]+%s+", "")
    -- 2. m01a10, M01A10, etc. optionally followed by a 3+ all-caps word
    result = result:gsub("^[mM][0-9]+[aA][0-9]+%s+([A-Z][A-Z][A-Z]+%s+)", "")
    result = result:gsub("^[mM][0-9]+[aA][0-9]+%s", "")
    -- 3. M2 02, m2 04, etc. optionally followed by a 3+ all-caps word
    result = result:gsub("^[mM][0-9]+%s+[0-9]+%s+([A-Z][A-Z][A-Z]+%s+)", "")
    result = result:gsub("^[mM][0-9]+%s+[0-9]+%s+", "")

    -- Strip suffix patterns:
    -- 1. .30fps, .60fps, etc. (fps metadata) - strip from words like checklist.30fps -> checklist
    result = result:gsub("%.[0-9]+fps", "")

    -- 2. .mp4, .mkv, .mov, .webm extensions at the end
    result = result:gsub("%.[mM][pP]4$", "")
    result = result:gsub("%.[mM][kK][vV]$", "")
    result = result:gsub("%.[mM][oO][vV]$", "")
    result = result:gsub("%.[wW][eE][bB][mM]$", "")

    -- 3. Trim trailing whitespace that might be left
    result = result:gsub("%s+$", "")

    -- 4. shasum hashed value 8+ hex chars at the end (preceded by space or hyphen)
    result = result:gsub("[%s%-][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9][a-fA-F0-9]*$", "")

    return result
end

function M.sentence_case(original_text)
    local text_without_metadata = strip_metadata(original_text)

    local preserve_words = {
        "GNU", "PROMPT_COMMAND", "PIPESTATUS", "IFS", "PATH", "STDERR", "STDOUT",
        "STDIN", "TTY", "PTY", "PID", "PPID", "UID", "GID", "ANSI", "EOF", "EOL",
        "shopt", "sed", "awk", "wget", "vim", "nvim", "jq",
        "grok.com", "x.com", "PDF", "CSV", "eBay", "xAI", "DeepSearch", "DeeperSearch",
        "vLLM", "FastAPI", "StreamingResponse", "WebSocket", "WebSockets", "HTTPX",
        "ASGI", "WSGI", "GZipMiddleware", "SlowAPIMiddleware", "SlowApi",
        "HorizontalPodAutoscaler", "HPA", "CPU", "GitRepo", "K3s", "RKE2", "RKE", "RKE1",
        "GCP", "GKE", "YAML", "ChatGPT", "K8s", "GPU", "MCP", "ModelContextProtocol",
        "LLM", "LLMs", "AI", "HTTPS", "GH", "PAT",
        "StatefulSet", "DaemonSet", "CronJob", "ReplicaSet",
        "NodePort", "LoadBalancer", "ClusterIP",
        "PersistentVolume", "PersistentVolumeClaim", "StorageClass",
        "ConfigMap", "HostPath", "JDK", "DSL", "systemd", "dockerd", "containerd",
        "ctr", "runc", "k3s", "kubectl", "kubeadm", "PackageReference", "dotnet",
        "CLI", "aspnetcore", "SDK", "dockerignore", "WSL2", "WSL", "VirtualBox", "vagrant",
        "gitignore", "Dockerfile", "docker-compose", "docker-compose.yml", "compose.yml",
        "package.json", "git", "gRPC", "xDS", "Valkey", "valkey", "Redis", "redis", "VM", "VMs", "DNS",
        "/etc/resolv.conf", "dig", "HCL", "SMTP", "SIGHUP", "SIGKILL", "SIGINT", "SIGTERM",
        "MailHog", "VSCode", "SRV", "curl", "consul-template", "envconsul",
        "localhost", "tcpflow", "tcpdump", "ipconfig", "ifconfig", "NGINX",
        ".editorconfig", "EditorConfig", "Vagrantfile",
        "LF", "CRLF", "CR",
        ".gitconfig", ".gitignore", ".gitattributes", ".bash_history", ".zsh_history",
        ".hush_login", ".zshenv", ".zshrc", ".bashrc", ".bash_logout", ".profile",
        ".vscode", ".vagrant.d", ".vagrant", ".ssh", ".config",
        "bash_history",
    }

    -- convert table array to dict for easy lookup
    local perserved_dict = {}
    for _, w in ipairs(preserve_words) do
        perserved_dict[w] = true
    end

    local function to_sentence_case(text)
        -- Each word:
        --   - if exact match in preserve_words then leave as-is
        --   - else if all uppercase letters then leave as-is (assume acronym)
        --   - else if first word => uppercase
        --   - else if not first word => lowercase
        --
        --   - TODO decide if preserve CamelCase too? (do not do this yet)
        --
        local words = {}
        for match_word, sep in text:gmatch("([^%s]+)(%s*)") do
            -- log:info("word", vim.inspect(match_word))
            local word = match_word
            local is_acronym = word:match("^%u+$") and #word > 1
            if perserved_dict[word] or is_acronym then
                -- keep word as-is
            else
                if #words == 0 then
                    word = word:sub(1, 1):upper() .. word:sub(2):lower()
                else
                    word = word:sub(1, 1):lower() .. word:sub(2)
                end
            end
            table.insert(words, word .. sep)
        end
        return table.concat(words)
    end

    return to_sentence_case(text_without_metadata)
end

-- Keep the current timer alive through garbage collection. Only one action
-- can own the clipboard until Paste has had a chance to consume the result.
local pending

local function copy_and_transform(operation, target)
    local pb = hs.pasteboard
    if hs.window.frontmostWindow() ~= target then
        pending = nil
        return hs.alert.show("Focus changed before copy")
    end
    local original = pb.readAllData() or {}
    local function restore(count)
        pending = nil
        if pb.changeCount() ~= count then return end  -- a newer copy wins
        if next(original) then
            pb.writeAllData(original)
        else
            pb.clearContents()
        end
    end

    -- Watch before sending Copy so even an immediate write is detected.
    local before = pb.changeCount()
    local deadline = hs.timer.secondsSinceEpoch() + 0.8
    pending = hs.timer.waitUntil(function()
        return pb.changeCount() ~= before or hs.timer.secondsSinceEpoch() >= deadline
    end, function()
        local copied = pb.changeCount()
        if copied == before or hs.window.frontmostWindow() ~= target then
            pending = nil
            return hs.alert.show("Couldn't copy the selection")
        end
        local text = pb.readString()
        if not text or text == "" then
            restore(copied)
            return hs.alert.show("Select text first")
        end
        local ok, result = pcall(operation, text)
        if pb.changeCount() ~= copied or hs.window.frontmostWindow() ~= target then
            pending = nil
            return
        end
        if not ok or not result or result == "" then
            restore(copied)
            if not ok then hs.alert.show("Case conversion failed") end
            return
        end
        if not pb.setContents(result) then
            pending = nil
            return hs.alert.show("Couldn't put the converted text on the clipboard")
        end
        local pasted = pb.changeCount()
        hs.eventtap.keyStroke({"cmd"}, "v", 0, target:application())
        -- The receiving app reads the pasteboard asynchronously.
        pending = hs.timer.doAfter(0.35, function() restore(pasted) end)
    end, 0.015)
    hs.eventtap.keyStroke({"cmd"}, "c", 0, target:application())
end

function M.transform_selection_via_clipboard(operation, target)
    if pending then return end
    if not target then return hs.alert.show("Select text in a window first") end
    -- Yield to the chooser so it can return focus to the original window.
    pending = hs.timer.doAfter(0.05, function() copy_and_transform(operation, target) end)
end

local function execOrLog(cmd)
    local stdout, ok, _, rc = hs.execute(cmd)
    if not ok then
        log:error(string.format("[launcher] exec failed (rc=%s): %s", tostring(rc), cmd))
    end
    return stdout, ok
end

function M.title_case(original_text)
    -- escape '
    local escaped = original_text:gsub("'", "\\'")

    local stdout, ok = execOrLog("/opt/homebrew/bin/fish -c 'title_case_wrapper " .. escaped .. "'")
    if not ok then
        hs.alert.show("Title case conversion failed (see HS console)")
        return
    end

    -- Trim trailing whitespace/newlines from the wrapper output.
    local title = stdout:gsub("%s+$", "")
    if title == "" then
        hs.alert.show("Title case produced empty result")
        return
    end

    return title
end

return M
