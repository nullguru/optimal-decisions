"""Source parsers. Each is registered in scrapers/config.py SOURCES."""

import importlib


def load_parser(dotted_path: str, fetcher):
    """Import 'pkg.mod.ClassName' and instantiate with the fetcher."""
    module_path, cls_name = dotted_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, cls_name)(fetcher)
