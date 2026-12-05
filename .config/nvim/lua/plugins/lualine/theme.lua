local M = {}

function M.theme()
    if vim.g.colors_name ~= "wes" then
        return "auto"
    end

    local function highlight(name)
        local hl = vim.api.nvim_get_hl(0, { name = name, link = false })
        local function rgb(value)
            return value and string.format("#%06x", value)
        end
        return { fg = rgb(hl.fg), bg = rgb(hl.bg) }
    end

    local normal = highlight("Normal")
    local inactive = highlight("StatusLineNC")
    local split = highlight("NormalNC")

    local function mode(group)
        local accent = highlight(group).fg
        return {
            a = { fg = normal.bg, bg = accent, gui = "bold" },
            b = { fg = accent, bg = split.bg },
            c = { fg = normal.fg, bg = normal.bg },
        }
    end

    return {
        normal = mode("Function"),
        insert = mode("String"),
        visual = mode("Keyword"),
        replace = mode("Error"),
        command = mode("Type"),
        inactive = {
            a = { fg = inactive.fg, bg = inactive.bg },
            b = { fg = normal.fg, bg = inactive.bg },
            c = { fg = inactive.fg, bg = inactive.bg },
        },
    }
end

return M
