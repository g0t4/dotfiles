local api = vim.api
local ts = vim.treesitter

local function cache_dependencies(query_files)
    local files = {}
    local languages = vim.fn.sort(vim.tbl_keys(query_files))
    for _, lang in ipairs(languages) do
        vim.list_extend(files, query_files[lang])
        vim.list_extend(files, ts.query.get_files(lang, "injections"))
        if lang == "yaml" then
            vim.list_extend(files, ts.query.get_files(lang, "wes_swatches"))
        end
        vim.list_extend(files, api.nvim_get_runtime_file("parser/" .. lang .. ".*", false))
    end
    for _, script in ipairs(vim.fn.getscriptinfo()) do
        if script.name ~= "" then
            files[#files + 1] = script.name
        end
    end
    vim.fn.sort(files)
    return {
        files = files,
        languages = languages,
        runtime = api.nvim_list_runtime_paths(),
        config = vim.list_extend({ vim.fn.stdpath("config") }, vim.fn.stdpath("config_dirs")),
    }
end

local function query_for(language)
    local files = ts.query.get_files(language, "highlights")
    local loaded, parser = pcall(ts.language.add, language)
    if not loaded or not parser then
        return nil, files, "Neovim has no " .. language .. " parser"
    end
    local compiled, query = pcall(ts.query.get, language, "highlights")
    if not compiled then
        return nil, files, tostring(query)
    end
    if not query then
        return nil, files, "Neovim has no " .. language .. " highlight queries"
    end
    return query, files
end

local function inspect(input, buf)
    if input.inventory then
        local installed = {}
        for _, path in ipairs(api.nvim_get_runtime_file("parser/*", true)) do
            local name = vim.fs.basename(path):match("^([%w_]+)%.")
            if name and not installed[name] then
                installed[name] = path
            end
        end
        local languages = {}
        for _, name in ipairs(vim.fn.sort(vim.tbl_keys(installed))) do
            local _, files, reason = query_for(name)
            languages[#languages + 1] = { language = name, parser = installed[name], query_files = files, reason = reason }
        end
        return { languages = languages }
    end

    local lines = vim.split(input.source, "\n", { plain = true })
    if #lines > 1 and lines[#lines] == "" then
        table.remove(lines)
    end
    api.nvim_buf_set_lines(buf, 0, -1, false, lines)

    local aliases = { py3 = "python", python3 = "python", wlua = "lua", xsh = "xonsh", shell = "bash" }
    local language = input.language
    if language then
        language = aliases[language] or ts.language.get_lang(language)
        if #api.nvim_get_runtime_file("parser/" .. language .. ".*", false) == 0 then
            local filetype = vim.filetype.match({ filename = "sample." .. input.language })
            language = filetype and ts.language.get_lang(filetype) or language
        end
    elseif input.filename and vim.fs.basename(input.filename) == "-" then
        language = "python"
    elseif input.filename then
        local filetype = vim.filetype.match({ filename = input.filename, buf = buf })
        if not filetype and input.filename:lower():match("%.wlua$") then
            filetype = "lua"
        end
        language = filetype and ts.language.get_lang(filetype)
    end
    if not language then
        return { reason = "Neovim could not detect a filetype", query_files = {} }
    end

    local query, files, reason = query_for(language)
    if reason then
        return { language = language, reason = reason, query_files = files }
    end

    local parser = ts.get_parser(buf, language)
    parser:parse(true)
    local ok, wes = pcall(require, "non-plugins.wes_syntax_colors")
    local query_files = { [language] = files }
    local queries = { [language] = query }
    local colors = {}
    local spans = {}
    local offsets = { [0] = 0 }
    for index, line in ipairs(lines) do
        offsets[index] = offsets[index - 1] + #line + 1
    end

    local function foreground(capture, lang)
        for _, suffix in ipairs({ "." .. lang, "" }) do
            local name = capture
            while name do
                local color = vim.fn.synIDattr(vim.fn.synIDtrans(vim.fn.hlID("@" .. name .. suffix)), "fg#", "gui")
                if color:match("^#%x%x%x%x%x%x$") then
                    return color
                end
                name = name:match("^(.+)%.[^.]+$")
            end
        end
        return false
    end

    local applied = {}
    parser:for_each_tree(function(tree, language_tree)
        local lang = language_tree:lang()
        if queries[lang] == nil then
            queries[lang], query_files[lang] = query_for(lang)
            queries[lang] = queries[lang] or false
        end
        local current = queries[lang]
        if not current then
            return
        end
        if ok and not applied[lang] then
            wes.apply(input.colors, { lang })
            applied[lang] = true
        end

        local regions = tree:included_ranges(true)
        for id, node, metadata in current:iter_captures(tree:root(), buf) do
            local capture = current.captures[id]
            if capture:sub(1, 1) ~= "_" and capture ~= "spell" and capture ~= "nospell" then
                local range = ts.get_range(node, buf, metadata[id])
                local priority = tonumber(metadata.priority or (metadata[id] or {}).priority) or vim.hl.priorities.treesitter
                local key = capture .. "." .. lang
                if colors[key] == nil then
                    colors[key] = foreground(capture, lang)
                end
                local start_line, end_line = offsets[range[1]], offsets[range[4]]
                if colors[key] and start_line and end_line then
                    for _, region in ipairs(regions) do
                        local start_byte = math.max(start_line + range[2], region[3])
                        local end_byte = math.min(end_line + range[5], region[6], #input.source)
                        if start_byte < end_byte then
                            spans[#spans + 1] = { start_byte, end_byte, priority, capture, colors[key] }
                        end
                    end
                end
            end
        end
    end)
    local swatch_query_files
    if language == "yaml" then
        local swatches_ok, swatches = pcall(require, "non-plugins.wes_swatches")
        if swatches_ok then
            swatch_query_files = ts.query.get_files(language, "wes_swatches")
            swatches.each(buf, parser:trees()[1], nil, nil, function(row, col, fg, bg)
                local start = offsets[row] + col
                spans[#spans + 1] = { start, start + 7, swatches.priority, "rgb", fg, bg }
            end)
        end
    end
    local injected = vim.deepcopy(query_files)
    injected[language] = nil
    local dependencies
    if input.cache_dependencies then
        local collected, result = pcall(cache_dependencies, query_files)
        if collected then
            dependencies = result
        end
    end
    return {
        language = language,
        query_files = files,
        swatch_query_files = swatch_query_files,
        injected_query_files = injected,
        spans = spans,
        cache_dependencies = dependencies,
    }
end

local function response(request)
    local buf = api.nvim_create_buf(false, true)
    local ok, result = pcall(function()
        return inspect(vim.json.decode(request), buf)
    end)
    api.nvim_buf_delete(buf, { force = true })
    if not ok then
        result = { reason = tostring(result), query_files = {} }
    end
    return vim.json.encode(result)
end

if vim.env.WES_HIGHLIGHT_SESSION == "1" then
    for request in io.lines() do
        io.stdout:write(response(request), "\n")
        io.stdout:flush()
    end
else
    io.stdout:write(response(io.read("*a")))
end
