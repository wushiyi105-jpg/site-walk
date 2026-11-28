import os
import tempfile
from pathlib import Path

os.environ.setdefault("SITE_WALK_DB", str(Path(tempfile.mkdtemp()) / "test.db"))
