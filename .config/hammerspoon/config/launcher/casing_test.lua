if not vim.fn.getcwd():match("%.config/hammerspoon$") then
    error("\n\n*** CURRENT DIRECTORY IS NOT INSIDE hammerspoon config, require calls in tests won't work...\n\n\tuse `cd $WES_DOTFILES/.config/hammerspoon && nvim`)\n\n")
end
require("config.tests.setup")
local should = require('devtools.tests.should')
local describe = require('devtools.tests.describe')
local only = require('devtools.tests.only')
local skip = require('devtools.tests.skip')
local log = require("config.logs").launcher()

local casing = require("config.launcher.casing")

describe("sentence_case", function()
    describe("change case", function()
        it("first word is uppercase", function()
            should.be_equal(casing.sentence_case("this is a test"), "This is a test")
        end)
        it("not first word is lowercase", function()
            should.be_equal(casing.sentence_case("The Cat Ran Into A Bus"), "The cat ran into a bus")
        end)
    end)

    describe("as-is", function()
        describe("if all uppercase letters then leave as-is (assume acronym)", function()
            -- I shouldn't need to register all acronyms
            it("first word", function()
                should.be_equal(casing.sentence_case("NASA ran a test"), "NASA ran a test") -- first word
            end)
            it("middle word", function()
                should.be_equal(casing.sentence_case("We had NASA run a test"), "We had NASA run a test") -- middle word
            end)
            it("last word", function()
                should.be_equal(casing.sentence_case("They ran a test with NASA"), "They ran a test with NASA") -- last word
            end)
            it("except single character words like 'A' which should be lowercase", function()
                should.be_equal(casing.sentence_case("This is Not A Test"), "This is not a test")
            end)
            -- TODO am I missing a ton of examples of words that are 2+ chars that I would want lowercase if not first word or explicitly perserved?
            -- TODO or can I generalize to a better rule: if any char after first is capitalized, then leave word as-is?
            --  is there ever a time when a general word would be CamelCase if start of sentence but then pascalCase in middle (or smth else like that if not cameal/pascal word cased)
        end)

        describe("preserve words that are a verbatim match (case sensitive) in preserve_words", function()
            -- keep them exactly as-is if they match exactly
            it("first word", function()
                should.be_equal(casing.sentence_case("VirtualBox is great"), "VirtualBox is great")
            end)
            it("middle word", function()
                should.be_equal(casing.sentence_case("I love VirtualBox daily"), "I love VirtualBox daily")
            end)
            it("last word", function()
                should.be_equal(casing.sentence_case("I love VirtualBox"), "I love VirtualBox")
            end)
        end)

        describe("punctuation", function()
            it("dotted notation", function()
                should.be_equal(casing.sentence_case("I used community.docker.docker_containers module"), "I used community.docker.docker_containers module")
            end)
            -- FYI no multi sentence support for now, I do not need it. Add if and when I need it
            it("exclamation at end is preserved", function()
                should.be_equal(casing.sentence_case("I used a module!"), "I used a module!")
            end)
            it("question at end is preserved", function()
                should.be_equal(casing.sentence_case("What are you talking about?"), "What are you talking about?")
            end)
        end)
    end)

    describe("metadata stripping", function()
        describe("prefix stripping", function()
            it("dash separtor", function()
                it("strips m2-04 (lowercase m)", function()
                    should.be_equal(casing.sentence_case("m2-04 this is a test"), "This is a test")
                end)
                it("strips M2-04 (uppercase M)", function()
                    should.be_equal(casing.sentence_case("M2-04 this is a test"), "This is a test")
                end)
            end)
            it("alpha character separtor", function()
                it("strips m01a10", function()
                    should.be_equal(casing.sentence_case("m01a10 this is a test"), "This is a test")
                end)
            end)
            it("space separtor", function()
                it("strips M2 02", function()
                    should.be_equal(casing.sentence_case("M2 02 this is a test"), "This is a test")
                end)
                it("strips m2 04", function()
                    should.be_equal(casing.sentence_case("m2 04 this is a test"), "This is a test")
                end)
                it("strips M2 02 PERFECT", function()
                    should.be_equal(casing.sentence_case("M2 02 PERFECT Tags let you work"), "Tags let you work")
                end)
            end)
            it("strips m2-04 DONE", function()
                should.be_equal(casing.sentence_case("m2-04 DONE this is a test"), "This is a test")
            end)
            it("strips m01a10 FOOBAR", function()
                should.be_equal(casing.sentence_case("m01a10 FOOBAR Tags let you work"), "Tags let you work")
            end)
            it("strips M2 02 DONE", function()
                should.be_equal(casing.sentence_case("M2 02 DONE Verify Tags With The   Tags Filter.30fps Aa7cdd4f"), "Verify tags with the   tags filter")
            end)
        end)

        describe("suffix stripping", function()
            it("strips .30fps suffix attached to word", function()
                should.be_equal(casing.sentence_case("this is a checklist.30fps"), "This is a checklist")
            end)
            it("strips .60fps suffix attached to word", function()
                should.be_equal(casing.sentence_case("this is a checklist.60fps"), "This is a checklist")
            end)
            it("strips .mp4 extension", function()
                should.be_equal(casing.sentence_case("this is a test.mp4"), "This is a test")
            end)
            it("strips .MP4 extension (uppercase)", function()
                should.be_equal(casing.sentence_case("this is a test.MP4"), "This is a test")
            end)
            it("strips .mkv extension", function()
                should.be_equal(casing.sentence_case("this is a test.mkv"), "This is a test")
            end)
            it("strips sha256 hash suffix (8+ hex chars)", function()
                should.be_equal(casing.sentence_case("this is a test abc12345678"), "This is a test")
            end)
            it("strips hyphenated sha256 hash suffix", function()
                should.be_equal(casing.sentence_case("this is a test-abc1234567890abcdef"), "This is a test")
            end)
            it("strips sha256 hash suffix with mixed case hex", function()
                should.be_equal(casing.sentence_case("this is a test Aa7cdd4f"), "This is a test")
            end)
            it("strips hyphenated sha256 hash suffix before .mp4 extension", function()
                should.be_equal(casing.sentence_case("this is a test-abc12345678.mp4"), "This is a test")
            end)
        end)

        describe("combined prefix and suffix stripping", function()
            it("strips m2-04 prefix and .mp4 suffix with hash", function()
                should.be_equal(casing.sentence_case("m2-04 this is a test abc123456789.mp4"), "This is a test")
            end)
            it("with trailing space", function()
                should.be_equal(casing.sentence_case("Verify Tags With The   Tags Filter.30fps Aa7cdd4f "), "Verify tags with the   tags filter")
            end)
            it("full scenario: m2-06 DONE Tags let you work through tasks like a checklist.30fps 91e06127 .mp4", function()
                should.be_equal(casing.sentence_case("m2-06 DONE Tags let you work through tasks like a checklist.30fps 91e06127 .mp4"), "Tags let you work through tasks like a checklist")
            end)
            it("scenario: .30fps suffix", function()
                should.be_equal(casing.sentence_case("this is a test .30fps"), "This is a test")
            end)
        end)
    end)
end)

describe("clipboard casing", function()
    local saved_hs, target, focused, clipboard, generation, keys, timers, now
    local function write(data)
        clipboard = data
        generation = generation + 1
        return true
    end
    local function later(delay, fn)
        table.insert(timers, fn)
        return fn
    end
    local function tick()
        table.remove(timers, 1)()
    end
    local function start()
        casing.transform_selection_via_clipboard(casing.sentence_case, target)
        tick() -- chooser dismissed
    end
    before_each(function()
        saved_hs = hs
        target = {application = function() return "editor" end}
        focused, keys, timers, now, generation = target, {}, {}, 0, 0
        clipboard = {text = "Old clipboard", html = "<b>Old clipboard</b>"}
        hs = {
            window = {frontmostWindow = function() return focused end},
            alert = {show = function() end},
            pasteboard = {
                changeCount = function() return generation end,
                readAllData = function() return clipboard end,
                writeAllData = write,
                readString = function() return clipboard.text end,
                setContents = function(s) return write({text = s}) end,
            },
            eventtap = {keyStroke = function(_, key, _, app)
                should.be_equal(app, "editor")
                table.insert(keys, key)
            end},
            timer = {
                secondsSinceEpoch = function() return now end,
                doAfter = later,
                waitUntil = function(ready, fn)
                    local function poll()
                        if ready() then fn() else later(0, poll) end
                    end
                    return later(0, poll)
                end,
            },
        }
    end)
    after_each(function() hs = saved_hs end)

    it("waits for the selection, holds the result for paste and restores rich data", function()
        start()
        tick()
        should.be_equal(table.concat(keys), "c")
        write({text = "Did They Just Get Lucky?"})
        tick()
        should.be_equal(table.concat(keys), "cv")
        should.be_equal(clipboard.text, "Did they just get lucky?")
        tick()
        should.be_equal(clipboard.html, "<b>Old clipboard</b>")
    end)
    it("never pastes stale clipboard text on timeout", function()
        start()
        now = 1
        tick()
        should.be_equal(table.concat(keys), "c")
        should.be_equal(generation, 0)
    end)
    it("aborts if the user switches windows while copying", function()
        start()
        focused = nil
        write({text = "Another Selection"})
        tick()
        should.be_equal(table.concat(keys), "c")
        should.be_equal(clipboard.text, "Another Selection")
    end)
    it("leaves a newer copy alone", function()
        start()
        write({text = "A Small Mistake"})
        tick()
        write({text = "Saved later"})
        tick()
        should.be_equal(clipboard.text, "Saved later")
    end)
end)
