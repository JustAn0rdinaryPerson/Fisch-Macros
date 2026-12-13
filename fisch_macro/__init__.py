"""Fischy Macro: an open source fishing macro with a stats dashboard."""

# Releases get their version from the build (CI writes fisch_macro/_build_info.py with
# major.minor from BASE_VERSION plus the build number). Running from source shows BASE_VERSION.
BASE_VERSION = "0.2.0"
try:
    from fisch_macro._build_info import VERSION as __version__
except ImportError:
    __version__ = BASE_VERSION
APP_NAME = "Fischy Macro"
REPO_URL = "https://github.com/JustAn0rdinaryPerson/Fisch-Macros"
