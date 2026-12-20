import gzip
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path


@contextmanager
def snapshot(database):
    # SQLite copies a consistent view, including committed WAL pages.
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'snapshot.db'
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(path)) as copy:
            source.backup(copy)
            if copy.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise sqlite3.DatabaseError('SQLite backup verification failed')
        yield path


def daily_backup(database, day):
    folder = Path(str(database) + '.backups')
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f'{day}.db.gz'
    if not target.exists():
        with snapshot(database) as path, tempfile.TemporaryDirectory(dir=folder) as temp:
            packed = Path(temp) / 'backup.gz'
            with path.open('rb') as src, gzip.open(packed, 'wb', compresslevel=3) as dst:
                shutil.copyfileobj(src, dst)
            packed.replace(target)
    for old in sorted(folder.glob('????-??-??.db.gz'), reverse=True)[2:]:
        old.unlink(missing_ok=True)
    return target
