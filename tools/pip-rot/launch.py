"""Route a CLI open to the installed app through macOS Launch Services."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote, unquote

OPEN_URL = 'pip-rot://open/'


def argument_parser():
    parser = argparse.ArgumentParser(
        prog='pip-rot',
        description='Pip Rot: browse files and folders in tabs.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            'Open folders in the installed app:\n'
            '  pip-rot .\n'
            '  pip-rot ~/Movies ~/Downloads\n'
            'Reveal a file in its parent folder:\n'
            '  pip-rot --reveal ~/Movies/clip.mp4\n'
            'Debug in a separate process attached to your terminal:\n'
            '  pip-rot --foreground .'
        ),
    )
    parser.add_argument('paths', nargs='*', default=[str(Path.cwd())])
    parser.add_argument('--reveal', action='store_true', help='Show each item selected in its parent directory')
    parser.add_argument('--restore-session', type=Path, help=argparse.SUPPRESS)
    return parser


def absolute_paths(parser, paths):
    resolved = []
    for value in paths:
        path = Path(value).expanduser().absolute()
        if not path.exists():
            parser.error(f'Path does not exist: {value}')
        resolved.append(str(path))
    return resolved


def encode_open(paths, reveal):
    return OPEN_URL + quote(json.dumps([paths, reveal], ensure_ascii=True), safe='')


def decode_open(url):
    request = json.loads(unquote(url.removeprefix(OPEN_URL)))
    if not isinstance(request, list) or len(request) != 2:
        raise ValueError('Invalid Pip Rot open request')
    paths, reveal = request
    if (not isinstance(paths, list) or not paths or not isinstance(reveal, bool)
            or not all(isinstance(path, str) and Path(path).is_absolute() and '\x00' not in path
                       for path in paths)):
        raise ValueError('Invalid Pip Rot open request')
    return paths, reveal


def main(bundle, arguments):
    parser = argument_parser()
    args = parser.parse_args(arguments)
    paths = absolute_paths(parser, args.paths)
    return subprocess.call(['/usr/bin/open', '-a', bundle, encode_open(paths, args.reveal)])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2:]))
