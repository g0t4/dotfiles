-- testing:
require("tests.setup").modify_package_path()
local assert = require("luassert")
local stub = require("luassert.stub")

-- system under test:
local directory = vim.fs.dirname(debug.getinfo(1, "S").source:sub(2))
local inspector = dofile(directory .. "/syntax_inspector.lua")
local wes_colors = require("non-plugins.wes_syntax_colors")
local ansi = require("devtools.ansi")

describe("Inspect", function()
    local messages = require("devtools.messages")
    local inspect_pos
    local get_hl
    local ensure_open
    local append
    local header

    before_each(function()
        ensure_open = stub(messages, "ensure_open")
        append = stub(messages, "append")
        header = stub(messages, "header")
        get_hl = stub(vim.api, "nvim_get_hl")
        get_hl.returns({ fg = 0x00FF7F })
    end)

    after_each(function()
        inspect_pos:revert()
        get_hl:revert()
        ensure_open:revert()
        append:revert()
        header:revert()
    end)

    it("ANSI colors highlight groups and preserves the full inspection details", function()
        local details = {
            treesitter = {
                {
                    capture = "section_header",
                    hl_group = "@section_header.toml",
                    hl_group_link = "Type",
                    metadata = { priority = "105" },
                },
            },
            row = 1,
            col = 2,
        }
        inspect_pos = stub(vim, "inspect_pos", details)
        inspector.setup()
        vim.cmd.Inspect()

        assert.spy(ensure_open).was_called(1)
        assert.spy(append).was_called(1)
        -- header segments the run with the command + cursor position
        assert.spy(header).was_called(1)
        assert.is_true(header.calls[1].vals[1]:find("^Inspect ", 1) ~= nil)
        assert.is_true(header.calls[1].vals[1]:find("0:0", 1, true) ~= nil)
        local text = append.calls[1].vals[1]
        local plain = text:gsub("\27%[[0-9;]*m", "")
        assert.same(vim.inspect(details), plain)
        -- treesitter capture colored with its palette role (section_header)
        local palette = wes_colors.load_palette()
        local palette_hex = assert(palette.section_header):gsub("#", "")
        local colored_capture = ansi.rgb_hex("@section_header.toml", palette_hex)
        assert.is_true(text:find(colored_capture, 1, true) ~= nil)
        -- non-capture group falls back to its own foreground color
        local colored_link = ansi.rgb_hex("Type", "00ff7f")
        assert.is_true(text:find(colored_link, 1, true) ~= nil)
    end)

    it("InspectCompact shows color influences without the myopic args", function()
        local pos = {
            buffer = 1,
            col = 10,
            row = 0,
            extmarks = {
                {
                    col = 10,
                    end_col = 11,
                    end_row = 0,
                    id = 7,
                    ns = "ns",
                    ns_id = 31,
                    opts = { hl_group = "DiagnosticWarn", priority = 150 },
                    row = 0,
                },
            },
            syntax = {},
            semantic_tokens = {},
            treesitter = {
                {
                    capture = "section_header",
                    hl_group = "@section_header.toml",
                    hl_group_link = "@section_header.toml",
                    id = 22,
                    lang = "toml",
                    metadata = {},
                    pattern_id = 31,
                },
            },
        }
        inspect_pos = stub(vim, "inspect_pos", pos)
        inspector.setup()
        vim.cmd.InspectCompact()

        assert.spy(append).was_called(1)
        local text = append.calls[1].vals[1]
        local plain = text:gsub("\27%[[0-9;]*m", "")
        assert.spy(header).was_called(1)
        assert.is_true(header.calls[1].vals[1]:find("^InspectCompact ", 1) ~= nil)
        -- color influence + the args worth keeping
        assert.is_true(plain:find("extmark:", 1, true) ~= nil)
        assert.is_true(plain:find("DiagnosticWarn", 1, true) ~= nil)
        assert.is_true(plain:find("priority=150", 1, true) ~= nil)
        assert.is_true(plain:find("treesitter:", 1, true) ~= nil)
        assert.is_true(plain:find("capture=section_header", 1, true) ~= nil)
        assert.is_true(plain:find("lang=toml", 1, true) ~= nil)
        -- capture is colored with its palette role
        local palette = wes_colors.load_palette()
        local palette_hex = assert(palette.section_header):gsub("#", "")
        local colored_capture = ansi.rgb_hex("@section_header.toml", palette_hex)
        assert.is_true(text:find(colored_capture, 1, true) ~= nil)
        -- myopic args and trivial {} categories are omitted
        for _, omitted in ipairs({ "pattern_id", "metadata", "ns_id", "end_col", "buffer", "syntax:", "semantic:" }) do
            assert.is_nil(plain:find(omitted, 1, true), "expected omission: " .. omitted)
        end
    end)

    it("InspectCompact notes when there are no color influences", function()
        inspect_pos = stub(vim, "inspect_pos", {
            buffer = 1,
            col = 0,
            row = 0,
            extmarks = {},
            syntax = {},
            semantic_tokens = {},
            treesitter = {},
        })
        inspector.setup()
        vim.cmd.InspectCompact()

        assert.spy(append).was_called(1)
        assert.same("no color influences at the cursor", append.calls[1].vals[1])
    end)

    it("Inspect! labels its header with the bang", function()
        inspect_pos = stub(vim, "inspect_pos", {
            buffer = 1,
            col = 0,
            row = 0,
            extmarks = {},
            syntax = {},
            semantic_tokens = {},
            treesitter = {},
        })
        inspector.setup()
        vim.cmd("Inspect!")

        assert.spy(header).was_called(1)
        assert.is_true(header.calls[1].vals[1]:find("^Inspect! ", 1) ~= nil)
    end)
end)
