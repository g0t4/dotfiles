local swatches = require("non-plugins.wes_swatches")

describe("Wes YAML swatches", function()
    local buf

    after_each(function()
        vim.api.nvim_buf_delete(buf, { force = true })
    end)

    local function collect(lines, first, last)
        buf = vim.api.nvim_create_buf(false, true)
        vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
        local parser = vim.treesitter.get_parser(buf, "yaml")
        local results = {}
        swatches.each(buf, parser:parse()[1], first, last, function(...)
            results[#results + 1] = { ... }
        end)
        return results
    end

    it("paints hex codes in comments and strings at byte columns", function()
        local results = collect({
            "dark: '#1f2229'",
            'é: "#ABCDEF then #123456"',
            "# old '#abcdef'",
            "plain: color=#abcdef # fallback #123456",
        })
        assert.same({
            { 0, 7, "#ffffff", "#1f2229" },
            { 1, 5, "#000000", "#abcdef" },
            { 1, 18, "#ffffff", "#123456" },
            { 2, 7, "#000000", "#abcdef" },
            { 3, 13, "#000000", "#abcdef" },
            { 3, 32, "#ffffff", "#123456" },
        }, results)
    end)

    it("requires exactly six hex digits at token boundaries", function()
        assert.same({}, collect({
            "color: '#12345678 #123 #123456z name#123456 #123456_name'",
            "# ignore #123456A #1234G6",
        }))
    end)

    it("paints the visible lines inside literal and folded blocks", function()
        assert.same({
            { 2, 2, "#000000", "#abcdef" },
            { 4, 2, "#ffffff", "#123456" },
        }, collect({
            "literal: |",
            "  #ffffff",
            "  #abcdef",
            "folded: >",
            "  #123456",
            "  #ffffff",
        }, 2, 5))
    end)
end)
