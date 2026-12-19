-- Run in a clean headless Neovim, using the sibling devtools.nvim checkout.
vim.opt.rtp:prepend(arg[1])
local histogram = require("devtools.diff.histogram")
local lcs = require("devtools.diff.weslcs")
local combined = require("devtools.diff.combined")

local function rotation(old, new)
    local result = combined.combined_word_diff(table.concat(old, "\n"), table.concat(new, "\n"))
    local kept = {}
    for _, chunk in ipairs(result) do
        if chunk[1] == "=" then
            vim.list_extend(kept, vim.split(chunk[2], "\n", { trimempty = true }))
        end
    end
    return kept
end

local old, new = {"A","B","C","D","A"}, {"A","C","A","B","D"}
local calls = {"log()", "read()", "parse()", "send()"}
local moved = {"read()", "parse()", "send()", "log()"}
local count, shorter, asymmetric = 0, 0, 0
local function matches(a, b)
    return #vim.tbl_filter(function(pair) return pair[1] == "=" end, histogram.diff(a, b))
end
local function permute(p, i)
    if i > #p then
        local n = matches(calls, p)
        count = count + 1
        if n < #lcs.get_longest_sequence(calls, p) then shorter = shorter + 1 end
        if n ~= matches(p, calls) then asymmetric = asymmetric + 1 end
        return
    end
    for j = i, #p do
        p[i], p[j] = p[j], p[i]
        permute(p, i+1)
        p[i], p[j] = p[j], p[i]
    end
end
permute(vim.deepcopy(calls), 1)
io.write(vim.json.encode({
    matrix = lcs.get_longest_common_subsequence_matrix(old, new),
    sequence = lcs.get_longest_sequence(old, new),
    calls = calls, moved = moved,
    forward = rotation(calls, moved), reverse = rotation(moved, calls),
    best = lcs.get_longest_sequence(calls, moved),
    count = count, shorter = shorter, asymmetric = asymmetric,
}))
