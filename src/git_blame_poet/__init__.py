"""git-blame-poet: Turn git blame into dramatic literary narratives 🎭"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("git-blame-poet")
except PackageNotFoundError:
    __version__ = "0.0.0"
