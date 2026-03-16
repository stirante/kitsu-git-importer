from __future__ import annotations

import logging

from git_importer.config import load_settings
from git_importer.service import ImportService


def main() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    service = ImportService(settings)
    service.run_forever()
