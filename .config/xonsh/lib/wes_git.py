"""generated from Fish"""

from __future__ import annotations

import re
import os
import platform

from xonsh.built_ins import XSH
from wes_abbreviations import abbr, reminder_abbr
from wes_fish_bridge import (
    wrap_fish_functions,
    abbr_from_fish_function,
    platform_abbreviation,
    unsupported_abbreviation,
)


_WES_PATCH_GIT = "git -c 'interactive.diffFilter=wes-diff --color-only --compact-headers'"


def _expand_gdlc(_context, match):
    offset = int(match[1]) - 1
    ref = f"HEAD~{offset}" if offset else "HEAD"
    return f"wes-diff -y --ref {ref}"


def _expand_glp(_context, match):
    pretty = "--pretty=full " if match[1] else ""
    return f"git --no-pager log {pretty}--patch --no-color -{match[2]} %| wes-diff -y"


def register_wes_git():
    fish_funcs = (
        '_abbr_git_short_to_long',
        '_abbr_expand_reflog_d',
        '_abbr_expand_grev_d',
        'gdX',
        '_grvcp',
        'mark',
        '_abbr_git_push_up_to',
        'glX',
        'line_numbers',
        'git_unpushed_commits',
        'git_unpulled_commits',
        'glp_x',
        'glsX',
        'git_current_branch',
        'git_current_branch_upstream',
        'gdlcX',
        'hunkdiff',
        'pwd',
        '_pwd',
        'prd',
        '_abbr_expand_grbi_d',
        '_repo_is_index_clean',
        '_repo_is_worktree_clean',
        'gapX',
        '_get_license',
        'get_license_DWTFYW',
        'get_license_MIT0',
    )
    wrap_fish_functions(XSH.aliases, fish_funcs)


    wrap_fish_functions(XSH.aliases, is_value_getter = True, function_names = (
        '_repo_root',
    ))


    abbr('-W', abbr_from_fish_function('_abbr_git_short_to_long'), position="anywhere", commands=('git',))
    abbr('man_gitrevisions', 'man gitrevisions')
    abbr(re.compile('reflog\\d+'), abbr_from_fish_function('_abbr_expand_reflog_d'), position="anywhere")
    abbr('gd_last_amend', "git diff '@{1}..@{0}'")
    abbr('gsts', 'git status -s')
    abbr('gstb', 'git status -sb')
    abbr('gstu', 'git status --untracked-files')
    abbr('gsti', 'git status --ignored .')
    abbr('grhh', 'git reset --hard HEAD')
    abbr('grh_undo_amend_commit', 'git reset --hard HEAD@{1}')
    abbr('grsh', 'git reset --soft HEAD~1')
    abbr('groh', 'git reset --hard ORIG_HEAD')
    abbr('gclean', 'git clean -d --dry-run')
    abbr('gcleani', 'git clean -d --interactive')
    abbr('gcleanx', 'git clean -d -x --dry-run')
    abbr('gpristine', 'git reset --hard && git clean -dffx')
    abbr('ga', 'git add')
    abbr('ga.', 'git add .')
    abbr('ga..', 'git add ..')
    abbr('gav', 'git add --verbose')
    abbr('gaa', 'git add --all')
    abbr('gaaa', 'git add --all')
    abbr('gau', 'git add --update')
    abbr('gap', f"{_WES_PATCH_GIT} add --patch")
    abbr('gai', 'git add --interactive')
    abbr('gb', 'git branch')
    abbr('gbv', 'git branch -vv')
    abbr('gba', 'git branch --all -vv')
    abbr('gbr', 'git branch --remotes -vv')
    abbr('gbd', 'git branch --delete')
    abbr('gbD', 'git branch -D')
    abbr('gbdf', 'git branch --delete --force')
    abbr('gbl', 'git blame -b -w')
    abbr('review', "git commit -a -m 'review'")
    abbr('notes', "git commit -a -m 'notes'")
    abbr('gc', 'git -c core.editor=git-commit-with-function-context commit')
    abbr('gca', 'git -c core.editor=git-commit-with-function-context commit -a')
    abbr('gc!', 'git -c core.editor=git-commit-with-function-context commit --amend')
    abbr('gcn!', 'git commit --no-edit --amend')
    abbr('gca!', 'git -c core.editor=git-commit-with-function-context commit -a --amend')
    abbr('gcan!', 'git commit -a --no-edit --amend')
    abbr('gco', 'git restore')
    abbr('gcob', 'git switch -c')
    #
    # FYI new sub-sub-commands help disambiguate the old --get/--set etc non-sensical commands... only use those if possible
    abbr('gconf', 'grc git config --list --show-origin --show-scope')
    # getting values is trivial for single values but not for sections, so lets just use regexp always to avoid thinking about section vs one key/value pair
    reminder_abbr(['gconfg', 'gconf_get'], 'git config get --all --show-names --regexp ^%', cursor_marker="%")
    #
    abbr('gconf_unset', 'git config unset')
    abbr('gconf_set', 'git config set')
    reminder_abbr('gconf_remove_section', 'git config remove-section')
    #
    abbr('gnoconf', 'env GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null grc git config --list --show-origin --show-scope')
    abbr('gnoconf_export', 'export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null')
    abbr('gcl', 'git clone --recurse-submodules')
    abbr('gcl_no_lfs', 'GIT_LFS_SKIP_SMUDGE=1 git clone --recurse-submodules')
    abbr('wcl_no_lfs', 'GIT_LFS_SKIP_SMUDGE=1 wcl')
    abbr('gf', 'git fetch')
    abbr('gfa', 'git fetch --all --prune --jobs=10')
    abbr('gp', 'git push')
    abbr('gpsup', 'git push --set-upstream origin $(git_current_branch)')
    abbr('gpd', 'git push --dry-run')
    abbr('gpf', 'git push --force')
    abbr('gpl', 'git pull')
    abbr('gplas', 'git pull --autostash')
    abbr('gplr', 'git pull --recurse-submodules')
    abbr('gr', 'git remote')
    abbr('grv', 'git remote -v')
    abbr('gra', 'git remote add')
    abbr('grao', 'git remote add origin')
    abbr('grau', 'git remote add upstream')
    abbr('grsuo', 'git remote set-url origin')
    abbr('grsuu', 'git remote set-url upstream')
    abbr('grup', 'git remote update')
    abbr('gm', 'git merge')
    abbr('gma', 'git merge --abort')
    abbr('gmc', 'git merge --continue')
    abbr('gmff', 'git merge --ff-only')
    abbr(re.compile('grev\\d*'), abbr_from_fish_function('_abbr_expand_grev_d'))
    abbr('grm', 'git rm')
    abbr('grmc', 'git rm --cached')
    abbr('grst', 'git restore --staged')
    abbr('grstp', f"{_WES_PATCH_GIT} restore --staged --patch")
    abbr('grstr', 'git restore --staged $(_repo_root)')
    abbr('grp', f"{_WES_PATCH_GIT} restore --patch")
    abbr('grss', 'git restore --source')
    abbr('grevp_upstream', 'git rev-parse @{upstream}')
    abbr('grevp_upstream_symbolic', 'git rev-parse --symbolic-full-name @{upstream}')
    abbr('grevp_push', 'git rev-parse @{push}')
    abbr('grevp_push_symbolic', 'git rev-parse --symbolic-full-name @{push}')
    abbr('gsh', 'git --no-pager show --no-color %| wes-diff -y', cursor_marker="%")
    abbr('gsh_file', 'git --no-pager show HEAD:%', cursor_marker="%")
    abbr('gsps', 'git show --pretty=short --show-signature')
    abbr('gcat', 'git cat-file -p HEAD:%', cursor_marker="%")
    abbr('gsm', 'git submodule')
    abbr('gsma', 'git submodule add --branch master')
    abbr('gsmd', 'git submodule deinit')
    abbr('gsmf', 'git submodule foreach')
    abbr('gsmfgl', 'git submodule foreach --recursive git pull')
    abbr('gsme', 'git submodule foreach')
    abbr('gsmi', 'git submodule init')
    abbr('gsmu', 'git submodule update --remote --recursive')
    abbr('gsmst', 'git submodule status --recursive')
    abbr('gsw', 'git switch')
    abbr('gswd', 'git switch --detach')
    abbr('gswc', 'git switch -c')
    abbr('gswm', 'git switch master')
    abbr('gts', 'git tag -s')
    abbr('gtv', 'git tag | sort -V')
    abbr('gassume', 'git update-index --assume-unchanged')
    abbr('gassumeun', 'git update-index --no-assume-unchanged')
    abbr('gassumels', 'git ls-files -v | rg_grep ^h')
    abbr('gd', 'wes-diff -y --worktree')
    abbr('gdic', 'git-icdiff HEAD')
    abbr('gdu', 'git --no-pager diff --no-color %| wes-diff', cursor_marker="%")
    abbr(re.compile('g[dt][u]*\\d+'), abbr_from_fish_function('gdX'))
    abbr(re.compile('gdic\\d+'), abbr_from_fish_function('gdX'))
    abbr('gd_summary', 'git diff --summary')
    abbr('gd_worktree', 'git diff')
    abbr('gds', 'wes-diff -y --staged')
    abbr('gdics', 'git-icdiff --staged')
    abbr('gds_summary', 'git diff --staged --summary')
    abbr('git_diff_two_files', 'git diff --no-index')
    abbr('gdni', 'git diff --no-index')
    abbr('git_diff_two_dirs', "git diff --no-index __dir1__ __dir2__ '*foo*'")
    abbr('gd_is_worktree_clean', 'git diff --quiet')
    abbr('gd_is_index_clean', 'git diff --staged --quiet')
    abbr('gdlf', 'git diff-tree -r HEAD~1 HEAD')
    abbr('dsf', 'diff-so-fancy')
    abbr('lfs', 'git lfs')
    abbr('lfsi', 'git lfs install')
    abbr('lfsls', 'git lfs ls-files')
    abbr('lfsm', 'git lfs migrate')
    abbr('lfspr', 'git lfs prune')
    abbr('lfsst', 'git lfs status')
    abbr('lfst', "git lfs track '*.EXT'")
    abbr('lfsup', 'git lfs update')
    abbr('lfsut', "git lfs untrack '*.EXT'")
    abbr('lfsv', 'git lfs version')
    abbr('grvcp', abbr_from_fish_function('_grvcp'))
    abbr('gcmsg', 'git commit -m "%"', cursor_marker="%")
    abbr('gcam', 'git commit -a -m "%"', cursor_marker="%")
    abbr('gptoss', '--author "gptoss120b<wes.mcclure+gptoss120b@gmail.com>"', position="anywhere", commands=('git',))
    abbr('qwen3', '--author "qwen3.6-35b-a3b<wes.mcclure+qwen3.6-35b-a3b@gmail.com>"', position="anywhere", commands=('git',))
    abbr('agentworld', '--author "qwen-agentworld-35b-a3b<wes.mcclure+qwen-agentworld-35b-a3b@gmail.com>"', position="anywhere", commands=('git',))
    abbr('codex', '--author "codex-gpt6<wes.mcclure+codex-gpt6@gmail.com>"', position="anywhere", commands=('git',))
    abbr('deepseek', '--author "deepseek-v4-flash<wes.mcclure+deepseek-v4-flash@gmail.com>"', position="anywhere", commands=('git',))
    abbr('muse', '--author "muse-glimmer-30b-dspark<wes.mcclure+muse-glimmer-30b-dspark@gmail.com>"', position="anywhere", commands=('git',))
    abbr('amend_n_gptoss', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"gptoss120b<wes.mcclure+gptoss120b@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_n_qwen3', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"qwen3.6-35b-a3b<wes.mcclure+qwen3.6-35b-a3b@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_n_agentworld', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"qwen-agentworld-35b-a3b<wes.mcclure+qwen-agentworld-35b-a3b@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_n_codex', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"codex-gpt5<wes.mcclure+codex-gpt5@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_n_deepseek', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"deepseek-v4-flash<wes.mcclure+deepseek-v4-flash@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_n_muse', 'GIT_SEQUENCE_EDITOR=true git rebase -i --exec "git commit --amend --no-edit --author \\"muse-glimmer-30b-dspark<wes.mcclure+muse-glimmer-30b-dspark@gmail.com>\\"" HEAD~%', cursor_marker="%")
    abbr('amend_last_msg', 'git commit --amend -m "%"', cursor_marker="%")
    abbr('yolo', 'git commit --all -m "%" && git push', cursor_marker="%")
    abbr(re.compile('gptf?\\d*f?'), abbr_from_fish_function('_abbr_git_push_up_to'), cursor_marker="%")
    abbr('grl', 'git reflog --pretty=reflog')
    abbr('grla', 'git reflog --all --pretty=reflog')
    abbr('gl', 'git log --color=always | line_numbers')
    abbr('glemails', 'git log --pretty=names')
    abbr('glnames', 'git log --pretty=names')
    abbr(re.compile('gl\\d+'), abbr_from_fish_function('glX'))
    abbr(re.compile('g\\d+'), abbr_from_fish_function('glX'))
    abbr('gst', 'git status')
    abbr('gstl', 'git status && echo && git_unpushed_commits')
    abbr('-b', '--body-numbering', position="anywhere", commands=('nl',))
    abbr('-d', '--section-delimiter', position="anywhere", commands=('nl',))
    abbr('-f', '--footer-numbering', position="anywhere", commands=('nl',))
    abbr('-h', '--header-numbering', position="anywhere", commands=('nl',))
    abbr('-i', '--line-increment', position="anywhere", commands=('nl',))
    abbr('-l', '--join-blank-lines', position="anywhere", commands=('nl',))
    abbr('-n', '--number-format', position="anywhere", commands=('nl',))
    abbr('-p', '--no-renumber', position="anywhere", commands=('nl',))
    abbr('-s', '--number-separator', position="anywhere", commands=('nl',))
    abbr('-v', '--starting-line-number', position="anywhere", commands=('nl',))
    abbr('-w', '--number-width', position="anywhere", commands=('nl',))
    abbr('pln', '| line_numbers', position="anywhere")
    abbr('glo', 'git_unpushed_commits')
    abbr('gup', 'git_unpushed_commits')
    abbr('gt', 'git tail --follow')
    abbr('gout', 'git_unpushed_commits')
    abbr('gin', 'git_unpulled_commits')
    abbr('glp', "git --no-pager log --patch --no-color 'HEAD@{push}~1..HEAD' %| wes-diff -y", cursor_marker="%")
    abbr('glpf', "git --no-pager log --pretty=full --patch --no-color 'HEAD@{push}~1..HEAD' %| wes-diff -y", cursor_marker="%")
    abbr(re.compile(r'glp(f?)([0-9]+)'), _expand_glp, cursor_marker="%")
    abbr('gls', "git log --stat 'HEAD@{push}..HEAD'")
    abbr('glsf', "git log --pretty=full --stat 'HEAD@{push}..HEAD'")
    abbr(re.compile('gls[f]{0,1}\\d+'), abbr_from_fish_function('glsX'))
    abbr('glg', "git log --graph 'HEAD@{push}~1..HEAD'")
    abbr('ggsup', 'git branch --set-upstream-to=origin/$(git_current_branch)')
    abbr('git_delta_copyable', 'git -c core.pager=delta -c delta.side-by-side=false -c delta.line-numbers=false')
    abbr('git_delta_side_by_side', 'git -c core.pager=delta -c delta.side-by-side=true')
    abbr('git_delta_unified', 'git -c core.pager=delta -c delta.side-by-side=false')
    abbr('git_delta_no_line_numbers', 'git -c core.pager=delta -c delta.line-numbers=false')
    abbr('git_ignore_space_changes', 'git diff --ignore-space-change')
    abbr('git_ignore_all_space', 'git diff --ignore-all-space')
    abbr('gdlc', 'wes-diff -y --syntax --ref HEAD')
    abbr('gdiclc', 'git-icdiff HEAD~1..HEAD')
    abbr('gdlcu', 'git -c delta.side-by-side=false log --patch HEAD~2..HEAD')
    abbr(re.compile(r'gdlc0*([1-9][0-9]*)'), _expand_gdlc)
    abbr(re.compile(r'gdlcu\d+'), abbr_from_fish_function('gdlcX'))
    abbr(re.compile('gdiclc\\d+'), abbr_from_fish_function('gdlcX'))
    abbr('gd_stat', "git diff --stat 'HEAD@{push}..HEAD'")
    abbr('glgrep', 'git log --grep="%"', cursor_marker="%")
    abbr('glgrep_all_files_ever', "git log --all --name-only --pretty=format: | sort -u | rg '\\\\.vim%$'", cursor_marker="%")
    abbr('gd_patch', 'git --no-pager diff --no-color')
    abbr('rr', '_repo_root')
    abbr('gwt', 'git worktree')
    abbr('gwtls', 'git worktree list')
    abbr('gwta', 'git worktree add')
    abbr('gwtab', 'git worktree add -b')
    abbr('gwtrm', 'git worktree remove')
    abbr('gwtm', 'git worktree move')
    abbr('grb', 'git rebase')
    abbr('grba', 'git rebase --abort')
    abbr('grbc', 'git rebase --continue')
    abbr('grbs', 'git rebase --skip')
    abbr('grbi', 'git rebase -i')
    abbr('grbias', 'git rebase -i --autostash')
    abbr(re.compile('grbi\\d+'), abbr_from_fish_function('_abbr_expand_grbi_d'))
    abbr('gstash', 'git stash')
    abbr('git_stash_list', 'git stash list --pretty=stash-list')
    abbr('git_stash_show', 'git stash show --text 0')
    abbr('git_stash_drop', 'git stash drop 0')
    abbr('git_stash_pop', 'git stash pop 0')
    abbr('git_stash_apply', 'git stash apply')
    abbr('git_stash_branch', 'git stash branch')
    abbr('git_stash_patch', 'git stash push --patch --no-keep-index')
    abbr(re.compile('gap\\d*'), abbr_from_fish_function('gapX'))
    abbr('git_stash_push', 'git stash push --message "%"', cursor_marker="%")
    abbr('git_stash_save', 'git stash push --message "%"', cursor_marker="%")
    abbr('git_stash_clear', 'git stash clear')
    abbr('git_archive_tgz', 'git archive --format=tgz --output repo.tgz HEAD')
    abbr('git_archive_zip', 'git archive --format=zip --output repo.zip HEAD')
    abbr('git_archive_everything', 'git bundle create repo.bundle --all')
    abbr('gg', "git grep -Ee '%' $(git rev-list --all)", cursor_marker="%")
    abbr('ggc', "git grep -C10 -Ee '%' $(git rev-list --all)", cursor_marker="%")
    abbr('ggf', "git grep --function-context -Ee '%' $(git rev-list --all)", cursor_marker="%")
