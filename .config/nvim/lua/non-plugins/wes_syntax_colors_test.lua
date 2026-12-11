local wes = require("non-plugins.wes_syntax_colors")

describe("Neovim palette loading", function()
    local root, palette, previous_root

    before_each(function()
        root = vim.fn.tempname()
        previous_root = vim.env.WES_DOTFILES
        vim.env.WES_DOTFILES = root
        palette = root .. "/tools/wes_package/wes/syntax/palette.yaml"
        vim.fn.mkdir(vim.fs.dirname(palette), "p")
    end)

    after_each(function()
        vim.env.WES_DOTFILES = previous_root
        vim.fn.delete(root, "rf")
    end)

    --- nvim_get_hl returns 24-bit integers; render them back as hex like the themes do
    ---@param group string
    ---@return table<string, string>
    local function hl(group)
        local attributes = vim.api.nvim_get_hl(0, { name = group, link = false })
        local rendered = {}
        for _, color_key in ipairs({ "fg", "bg" }) do
            local color = attributes[color_key]
            if color then
                rendered[color_key] = string.format("#%06x", color)
            end
        end
        for _, flag in ipairs({ "bold", "underline" }) do
            if attributes[flag] then
                rendered[flag] = true
            end
        end
        return rendered
    end

    it("reads the named default or an explicit theme directly from YAML", function()
        local lines = {
            "# theme fixtures",
            "default_theme: 'other theme'",
            "themes:",
            "  default: { text: '#112233' }",
            '  "other theme":',
            '    text: "#223344" # inline comment',
            "    custom: '#445566'",
            "    digits: 123456",
        }
        vim.fn.writefile(lines, palette)
        assert.same({ text = "#223344", custom = "#445566", digits = "123456" }, wes.load_palette())
        assert.same({ text = "#112233" }, wes.load_palette("default"))

        lines[2] = "default_theme: default"
        vim.fn.writefile(lines, palette)
        assert.same({ text = "#112233" }, wes.load_palette())
    end)

    it("colors comment annotations from the palette's comment_* roles", function()
        vim.fn.writefile({
            "default_theme: default",
            "themes:",
            "  default:",
            "    background: '#101010'",
            "    comment_todo: '#eeeeee'",
            "    comment_section: '#dddddd'",
            "    comment_fyi: '#cccccc'",
            "    comment_warning: '#bbbbbb'",
            "    comment_question: '#aaaaaa'",
        }, palette)
        wes.apply_comment_annotations(wes.load_palette())
        assert.same({ fg = "#eeeeee" }, hl("@comment_todo"))
        -- a "bang" marker inverts its role color into a badge on the palette background
        assert.same({ bg = "#eeeeee", fg = "#101010", bold = true }, hl("@comment_todo_bang"))
        assert.same({ fg = "#bbbbbb" }, hl("@comment_single_bang"))
        assert.same({ bg = "#aaaaaa", fg = "#101010", bold = true }, hl("@comment_triple_question"))
        -- cell dividers are structural: no color at all
        assert.same({ underline = true }, hl("@comment_cell_divider"))
        assert.same({ bold = true, underline = true }, hl("@comment_cell_divider_bang"))
    end)

    it("falls back to built-in colors when a theme omits a comment role", function()
        vim.fn.writefile({
            "default_theme: default",
            "themes:",
            "  default: { text: '#112233' }",
        }, palette)
        wes.apply_comment_annotations(wes.load_palette())
        assert.same({ fg = "#e5c07b" }, hl("@comment_todo"))
    end)
end)

describe("color_for_capture", function()
    local colors = {
        type = "#d9bd83",
        section_header = "#ff8faf",
        func = "#82b0df",
        comment = "#707a8f",
        string = "#acd095",
    }

    it("matches the full capture, language suffixes, and dot-separated prefixes", function()
        assert.same("#d9bd83", wes.color_for_capture(colors, "@type"))
        -- toml override maps the section_header capture to its own role
        assert.same("#ff8faf", wes.color_for_capture(colors, "@section_header.toml"))
        assert.same("#ff8faf", wes.color_for_capture(colors, "section_header"))
        assert.same("#82b0df", wes.color_for_capture(colors, "@function.method"))
        assert.same("#707a8f", wes.color_for_capture(colors, "@comment.documentation"))
        assert.is_nil(wes.color_for_capture(colors, "@nope.nope"))
    end)
end)
