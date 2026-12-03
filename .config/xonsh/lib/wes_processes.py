"""generated from Fish"""

from __future__ import annotations

import re
import os
import platform

from xonsh.built_ins import XSH
from wes_abbreviations import abbr
from wes_fish_bridge import (
    wrap_fish_functions,
    abbr_from_fish_function,
    platform_abbreviation,
    unsupported_abbreviation,
)


def register_wes_processes():
    fish_funcs = (
        'ps_dump_env_vars_when_process_started',
        'pstreeX',
        'pstree',
        '_flush_dns',
        'kill_hung_grc',
        '_abbr_ze',
        'custom-kill-command-word',
        'toggle-grc',
        'toggle-git_commit_command',
    )
    wrap_fish_functions(XSH.aliases, fish_funcs)

    abbr('els', 'env | highlight --language dotenv')
    abbr('egr', 'env | rg_grep -i ')
    abbr('envb', 'env | highlight -l env')
    abbr('vls', 'set | highlight --language ini')
    abbr('vgr', 'set | rg_grep -i ')
    abbr('agr', "_abbr_list --any '%' --fish-functions", cursor_marker="%")
    abbr('agrs', "_abbr_list --prefix '%'", cursor_marker="%")
    abbr('agrr', "_abbr_list --regex '%'", cursor_marker="%")
    abbr('completeC', "complete -C '%'", cursor_marker="%")
    abbr('pid', '@(os.getpid())', position="anywhere")
    abbr('psg', 'grc ps aux | rg_grep -i ')
    abbr('enable_fish_tracing', 'set fish_trace 1')
    abbr('disable_fish_tracing', 'set --erase fish_trace')
    abbr('pgrep', 'pgrep -ilfa')
    abbr('pgrepu', 'pgrep -U $USER -ilfa')
    abbr('pkill', platform_abbreviation('pkill -9 -ilf', 'pkill -9 -if'))
    abbr('pkillu', platform_abbreviation('pkill -9 -U $USER -ilf', 'pkill -9 -U $USER -if'))
    abbr('kill9', 'kill -9')
    abbr('psfull', "grc ps -o 'user,pid,pcpu,pmem,vsz,rss,tty,stat,start,time,comm' -ax")
    abbr('psf', 'grc ps f')
    abbr('pstreeg', "pstree_grep --show-full-cmd '%'", cursor_marker="%")
    abbr('pstreeg_watch', 'viddy \'fish -i -c "pstree_grep \\\'%\\\'"\'', cursor_marker="%")
    abbr(re.compile('pstree\\d+'), abbr_from_fish_function('pstreeX'))
    abbr('pstrees', 'pstree -s "%"', cursor_marker="%")
    abbr('pstreep', 'pstree -p')
    abbr('pstreet', 'pstree  (ps -o pid=)')
    abbr('pstreeU', 'pstree -U')
    abbr('pstreeu', 'pstree -u $(whoami)')
    abbr('pstreew', 'pstree -w')
    abbr('lua_logs', "rg -g '*.lua' '^\\s*log'")
    abbr('lua_logs_commented_out', "rg -g '*.lua' '^\\s*--\\s*log'")
    abbr('lua_prints', "rg -g '*.lua' '^\\s*print\\\\('")
    abbr('lua_prints_commented_out', "rg -g '*.lua' '^\\s*--\\s*print\\\\('")
    abbr('z_clean', 'z --clean')
    abbr('ze', abbr_from_fish_function('_abbr_ze'), position="anywhere", cursor_marker="%")
    abbr('tform', 'terraform')
    abbr('tformv', 'terraform validate')
    abbr('tformi', 'terraform init')
    abbr('tformimport', 'terraform import')
    abbr('tformf', 'terraform fmt')
    abbr('tforma', 'terraform apply')
    abbr('tformp', 'terraform plan')
    abbr('tformo', 'terraform output')
    abbr('tformshow', 'terraform show')
    abbr('tforms', 'terraform state')
    abbr('tformsl', 'terraform state list')
    abbr('tformss', 'terraform state show')
    abbr('tformsrm', 'terraform state rm')
    abbr('tformr', 'terraform refresh')
    abbr('tformd', 'terraform destroy')
    abbr('tformt', 'terraform taint')
    abbr('tformu', 'terraform untaint')
    abbr('lsofi', 'sudo lsof -i :8080%', cursor_marker="%")
    abbr('lsof_process_for_port', 'sudo lsof -i :8080%', cursor_marker="%")
    abbr('lsof_processes_for_port_range', 'sudo lsof -i :8080-8100%', cursor_marker="%")
    abbr('lsofp', 'sudo lsof -p $(pgrep -if "%" | head -1)', cursor_marker="%")
    abbr('lsof_ports_for_process_pgrep', 'sudo lsof -p $(pgrep -if "%" | head -1)', cursor_marker="%")
    abbr('lsofpi', 'sudo lsof -p $(pgrep -if "%" | head -1) -a -i', cursor_marker="%")
    abbr('lsof_ports_for_pid', 'sudo lsof -p % -a -i', cursor_marker="%")
    abbr('lsofp_watch', '$WATCH_COMMAND "sudo lsof -p \\$(pgrep -if \\"%\\" | head -1)"', cursor_marker="%")
    abbr('ss_listening_ports', 'sudo ss -tunl')
    abbr('ss_notlistening_ports', 'sudo ss -tun')
    abbr('ss_all_ports', 'sudo ss -tuna')


