local assert = require("luassert")
local stub = require("luassert.stub")

local directory = vim.fs.dirname(debug.getinfo(1, "S").source:sub(2))
local inspector = dofile(directory .. "/syntax_inspector.lua")

describe("Inspect", function()
    local echo
    local inspect_pos

    after_each(function()
        inspect_pos:revert()
        echo:revert()
    end)

    it("colors highlight groups and preserves the full inspection details", function()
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
        echo = stub(vim.api, "nvim_echo")
        inspector.setup()
        vim.cmd.Inspect()

        local output, colors = {}, {}
        local chunks, history = unpack(echo.calls[1].vals)
        for _, chunk in ipairs(chunks) do
            output[#output + 1] = chunk[1]
            if chunk[2] then
                colors[#colors + 1] = chunk
            end
        end
        assert.same(vim.inspect(details), table.concat(output))
        assert.same({
            { "@section_header.toml", "@section_header.toml" },
            { "Type", "Type" },
        }, colors)
        assert.is_true(history)
    end)
end)
