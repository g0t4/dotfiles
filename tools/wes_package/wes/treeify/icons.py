"""Nerd Font glyphs used for treeify rendering."""

from __future__ import annotations

__all__ = [
    "FILE_ICON",
    "FILE_ICONS",
    "FOLDER_ICON",
]


FOLDER_ICON = ""  # nf-fa-folder
FILE_ICON = ""  # nf-fa-file

FILE_ICONS: dict[str, str] = {
    # languages
    "py": "",  # nf-dev-python
    "js": "",  # nf-dev-javascript
    "mjs": "",
    "cjs": "",
    "ts": "",  # nf-dev-typescript
    "tsx": "",
    "jsx": "",  # nf-dev-react
    "rs": "",  # nf-dev-rust
    "go": "",  # nf-dev-go
    "c": "",  # nf-dev-c
    "h": "",
    "cpp": "",  # nf-dev-cpp
    "cc": "",
    "hpp": "",
    "java": "",  # nf-dev-java
    "lua": "",  # nf-dev-lua
    "rb": "",  # nf-dev-ruby
    "php": "",  # nf-dev-php
    "kt": "",  # nf-dev-kotlin
    "swift": "",  # nf-dev-swift
    # web
    "html": "",  # nf-fa-html5
    "htm": "",
    "css": "",  # nf-dev-css3
    "scss": "",  # nf-dev-sass
    "json": "",  # nf-dev-json
    "md": "",  # nf-md-language_markdown
    "markdown": "",
    "yml": "",  # nf-dev-yaml
    "yaml": "",
    "toml": "",
    # data / docs
    "txt": "",  # nf-fa-file
    "pdf": "",  # nf-fa-file-pdf-o
    "doc": "",  # nf-fa-file-word-o
    "docx": "",
    "xls": "",  # nf-fa-file-excel-o
    "xlsx": "",
    "csv": "",
    "ppt": "",  # nf-fa-file-powerpoint-o
    "pptx": "",
    # media
    "png": "",  # nf-fa-file-image-o
    "jpg": "",
    "jpeg": "",
    "gif": "",
    "svg": "",
    "webp": "",
    "mp3": "",  # nf-fa-file-audio-o
    "wav": "",
    "flac": "",
    "ogg": "",
    "mp4": "",  # nf-fa-file-video-o
    "mkv": "",
    "avi": "",
    "mov": "",
    # archives
    "zip": "",  # nf-fa-file-archive-o
    "tar": "",
    "gz": "",
    "7z": "",
    "rar": "",
    # config / misc
    "sh": "",  # nf-md-language_bash
    "bash": "",
    "zsh": "",
    "fish": "",
    "conf": "",
    "cfg": "",
    "ini": "",
    "env": "",
    "git": "",  # nf-dev-git
    "lock": "",
    "sql": "",  # nf-dev-database
    "db": "",
}
