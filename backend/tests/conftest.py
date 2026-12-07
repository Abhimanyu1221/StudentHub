import os
import tempfile
from pathlib import Path

# Use mkdtemp (not TemporaryDirectory) so Windows never tries to delete an
# SQLite file that the test engine still has open at interpreter shutdown.
_test_dir = Path(tempfile.mkdtemp(prefix="studenthub-tests-"))
os.environ['DATABASE_URL'] = 'sqlite:///' + str(_test_dir / 'test.db')
os.environ['UPLOAD_DIR'] = str(_test_dir / 'uploads')
os.environ['ENVIRONMENT'] = 'development'
os.environ['DEMO_SEED'] = 'true'
