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
end)
