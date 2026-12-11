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

    before_each(function()
        ensure_open = stub(messages, "ensure_open")
        append = stub(messages, "append")
        get_hl = stub(vim.api, "nvim_get_hl")
        get_hl.returns({ fg = 0x00FF7F })
    end)

    after_each(function()
        inspect_pos:revert()
        get_hl:revert()
        ensure_open:revert()
        append:revert()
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
end)
