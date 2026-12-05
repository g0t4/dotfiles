local swatches = require("non-plugins.wes_swatches")

describe("Wes RGB swatches", function()
    local buf

    after_each(function()
        vim.api.nvim_buf_delete(buf, { force = true })
    end)

    local function collect(language, lines, first, last)
        buf = vim.api.nvim_create_buf(false, true)
        vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
        local parser = vim.treesitter.get_parser(buf, language)
        local results = {}
        swatches.each(buf, parser, first, last, function(...)
            results[#results + 1] = { ... }
        end)
        return results
    end

    it("paints hex codes in comments and strings at byte columns", function()
        local results = collect("yaml", {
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
        assert.same({}, collect("yaml", {
            "color: '#12345678 #123 #123456z name#123456 #123456_name'",
            "# ignore #123456A #1234G6",
        }))
    end)

    it("paints the visible lines inside literal and folded blocks", function()
        assert.same({
            { 2, 2, "#000000", "#abcdef" },
            { 4, 2, "#ffffff", "#123456" },
        }, collect("yaml", {
            "literal: |",
            "  #ffffff",
            "  #abcdef",
            "folded: >",
            "  #123456",
            "  #ffffff",
        }, 2, 5))
    end)

    it("finds Python comments, f-string text, and strings inside interpolation", function()
        assert.same({
            { 0, 11, "#ffffff", "#123456" },
            { 0, 24, "#000000", "#abcdef" },
            { 0, 41, "#000000", "#7181f4" },
            { 1, 2, "#000000", "#dddddd" },
        }, collect("python", {
            [[x = f"from #123456 to {'#ABCDEF'}" # old #7181f4]],
            "# #dddddd",
            "css = '#123456aa'",
        }))
    end)

    it("finds Lua long strings and comments while skipping the length operator", function()
        assert.same({
            { 2, 4, "#000000", "#abcdef" },
            { 3, 10, "#ffffff", "#123456" },
            { 5, 2, "#000000", "#7181f4" },
        }, collect("lua", {
            "local len = #abcdef",
            "local color = [[",
            "    #abcdef",
            "]] -- old #123456",
            "--[[",
            "  #7181f4",
            "]]",
        }))
    end)

    it("reuses the string and comment captures in Xonsh expressions and subprocesses", function()
        assert.same({
            { 0, 12, "#ffffff", "#202020" },
            { 0, 20, "#000000", "#f8f8f2" },
            { 1, 6, "#ffffff", "#123456" },
            { 1, 21, "#000000", "#abcdef" },
            { 2, 13, "#000000", "#aabbcc" },
        }, collect("xonsh", {
            [[style = "bg:#202020 #f8f8f2"]],
            [[echo "#123456" # old #abcdef]],
            [[$(echo "%s" "#AABBCC")]],
        }))
    end)

    it("paints CSS hex colors and comments while skipping ID selectors and other lengths", function()
        assert.same({
            { 0, 7, "#000000", "#abcdef" },
            { 2, 9, "#000000", "#7181f4" },
        }, collect("css", {
            "/* old #ABCDEF */",
            "#abcdef {",
            "  color: #7181f4;",
            "  background: #123;",
            "  border-color: #12345678;",
            "}",
        }))
    end)
end)
