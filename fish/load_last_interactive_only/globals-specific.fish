# emoji
abbr love "❤️"
abbr fire "🔥"
abbr smile "😊"
abbr thumbsup "👍"
abbr party "🥳"
abbr coffee "☕"
abbr check "✅"
abbr star "⭐"
abbr rocket "🚀"
abbr grin "😁"
abbr think "🤔"
abbr clap "👏"
abbr ok "👌"
abbr shrug "🤷"
abbr wave "👋"
abbr music "🎵"
abbr sun "☀️"
abbr moon "🌙"

# use p(ext) unless prominent, in which use shortened p(e) format (ensure not gonna need to not expand that often)
#
# * grep pipes
abbr --position=anywhere -- pgr '| rg_grep -i' # FYI --no-column disables line numbers too (in my testing) else --no-line-number/-N is needed
abbr --position=anywhere -- pgrv '| rg_grep -i --invert-match' # inverted match
#
# * jq pipes
abbr --position=anywhere -- pjq '| jq .'
abbr --position=anywhere -- pjqr '| jq -r .'
abbr --position=anywhere -- pjqj '| jq --join-output .' # shortened (-r w/o trailing newline)
#
# * syntax highlighting (can swap tool, using highlight for now)
abbr --position=anywhere -- pbat '| highlight -l'
abbr --position=anywhere -- ph '| highlight -l'
abbr --position=anywhere -- phelp '| highlight -l help'
abbr --position=anywhere -- pini '| highlight -l ini'
abbr --position=anywhere -- pmd '| highlight -l md'
abbr --position=anywhere -- prb '| highlight -l rb'
abbr --position=anywhere -- psh '| highlight -l sh'
abbr --position=anywhere -- pxml '| highlight -l xml'
abbr --position=anywhere -- pyml '| highlight -l yml'
abbr --position=anywhere -- plua '| highlight -l lua'
abbr --position=anywhere -- ppy '| highlight -l py'
#
# * sort pipes
abbr --position=anywhere -- puniq '| sort | uniq -c'
abbr --position=anywhere -- psort '| sort -h' # TODO? include -h or not by default?

# redirect stderr to stdout abbreviation (cmd | errout => cmd 2>&1)
abbr --position=anywhere -- errout '2>&1'

# * head abbrs
# ph<SPACE> => | head
#  I would use pipe_head for this abbr but you cannot tab complete abbrs outside of command position... so have to add | myself then I can tab complete the h10 belowj
abbr --position=anywhere --add _head_pipe_d --regex 'ph\d+' --function _abbr_expand_head_pipe_d # keep ph1 yes
# h10<SPACE> in cmd position
abbr --add _head_d --regex 'h\d+' --function _abbr_expand_head_pipe_d # keep h1/h2 etc for now and see if it catches on..
function _abbr_expand_head_pipe_d
    set text (string replace --regex "^p" "| " $argv[1]) # replace p => |
    set text (string replace --regex 'h(\d+)$' 'head -\1' $text) # h10 => head -10
    echo $text
end

# # * tail abbrs
abbr --position=anywhere --add _tail_pipe_d --regex 'pt\d+' --function _abbr_expand_tail_pipe_d # keep pt1 yes! this one I should habitutate
# abbr --add _tail_d --regex 't\d+' --function _abbr_expand_tail_pipe_d # disable t\d b/c I wanna use that for my trace abbr... and I cannot think of when I used h1/t1 anytime recently
function _abbr_expand_tail_pipe_d
    set text (string replace --regex "^p" "| " $argv[1]) # replace p => |
    set text (string replace --regex 't(\d+)$' 'tail -\1' $text) # t10 => tail -10
    echo $text
end

# TODO make pwc insert pbpaste if line is empty? else just `| wc`?
abbr --position=anywhere -- pwc '| wordcount'

abbr --position=anywhere -- hC '| hexyl -C'
abbr --position=anywhere -- pcp '| pbcopy' # copy to clipboard
# i.e.    echo -n $IFS | hexyl -C

# use `pxargs` if `px` is a problem
# TODO I would like to wrap xargs with some more features... i.e. show command colorfully / bold so it is clear vs regular output
abbr --set-cursor --position=anywhere -- px '| xargs --verbose -I_ -- % _' # --verbose == show command before running it
abbr --set-cursor --position=anywhere -- pxi '| xargs --interactive -I_ -- % _' # --interactive == show cmd and approve yes/no each one
# PRN helper for multiple commands or complex commands pased to xargs
#   dpkg -L cups-browsed | xargs -I {} sh -c 'test -d "{}" && echo "{}"'
#     lightning fast in bash relative to fish -c overhead
#     *** just use bash or /bin/sh -c # plenty fast and likely suits my needs most of the time

# use GNU xargs when typing `xargs`
abbr xargs 'gxargs'
