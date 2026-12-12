"""Local development bundle: live checkout, existing Python/Qt environment."""
from pathlib import Path
from setuptools import setup

PIP_ROT_DIR = Path(__file__).resolve().parent
setup(
    name='Pip Rot',
    app=[str(PIP_ROT_DIR / 'pip_rot.py')],
    options={'py2app': {
        'alias': True,
        'argv_emulation': False,
        'no_chdir': True,  # Preserve the shell's cwd for paths such as `.`.
        'iconfile': str(PIP_ROT_DIR / 'assets/pip-rot.icns'),
        'plist': {
            'CFBundleIdentifier': 'com.g0t4.pip-rot',
            'CFBundleName': 'Pip Rot',
            'NSAppleEventsUsageDescription': 'Pip Rot asks Finder to move selected files to Trash so Finder can Put Back them.',
            'CFBundleDocumentTypes': [{
                'CFBundleTypeName': 'Folder',
                'LSItemContentTypes': ['public.folder'],
                'CFBundleTypeRole': 'Viewer',
            }],
        },
    }},
)
