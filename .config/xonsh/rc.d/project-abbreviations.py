"""Discover project commands at startup and on cd."""

import os

from xonsh.built_ins import XSH
from xonsh.events import events

import wes_abbreviations
from wes_project_abbreviations import ProjectAbbreviations


_wes_project_abbreviations = ProjectAbbreviations(wes_abbreviations.XONSH_ABBREVIATIONS)


@events.on_chdir
def _wes_project_abbreviations_on_chdir(olddir, newdir, **_):
    _wes_project_abbreviations.update(newdir)


_wes_project_abbreviations.update(os.getcwd())


def _wes_project_abbr(args):
    if args == ["flush"]:
        _wes_project_abbreviations.flush()
    elif args == ["refresh"]:
        _wes_project_abbreviations.flush()
        _wes_project_abbreviations.update(os.getcwd()).result()
    else:
        print("Clear generated commands until the next cd:\n  project-abbr flush")
        print("Reload commands in the current directory:\n  project-abbr refresh")


XSH.aliases["project-abbr"] = _wes_project_abbr
