"""Optional maintenance after a backup: python -m web.optimize_court_images."""
import os
from pathlib import Path
from uuid import uuid4
from web.auth import Accounts, AuthError
from web.courts import initialize, compress_image


def optimize(store):
    saved = changed = skipped = 0
    with store.connect() as db:
        initialize(db)
        photos = [r[0] for r in db.execute('SELECT court FROM court_photos')]
        images = [r[0] for r in db.execute("SELECT id FROM court_files WHERE mime LIKE 'image/%'")]
    for table, key, ids in [('court_photos','court',photos),('court_files','id',images)]:
        for identifier in ids:
            with store.connect() as db:
                row=db.execute(f'SELECT * FROM {table} WHERE {key}=?',(identifier,)).fetchone()
            if not row or table == 'court_photos' and row['mime'] == 'image/webp':
                continue
            try:
                content,mime=compress_image(row['content'],profile=table=='court_photos')
            except AuthError:
                skipped+=1
                continue
            if len(content)>=len(row['content']):
                continue
            with store.connect() as db:
                # Do not overwrite a photo or file replaced during maintenance.
                if table=='court_photos':
                    result=db.execute('UPDATE court_photos SET content=?,mime=?,version=? WHERE court=? AND version=?',
                                      (content,mime,uuid4().hex,identifier,row['version']))
                else:
                    name=str(Path(row['name']).with_suffix({'image/webp':'.webp','image/jpeg':'.jpg','image/png':'.png'}[mime]))
                    result=db.execute('UPDATE court_files SET content=?,mime=?,name=? WHERE id=? AND content=?',
                                      (content,mime,name,identifier,row['content']))
                if result.rowcount:
                    changed+=1; saved+=len(row['content'])-len(content)
    return {'changed':changed,'saved_bytes':saved,'skipped':skipped}


if __name__=='__main__':
    path=Path(os.environ.get('HALLENRADAR_DB','data/hallenradar.sqlite3'))
    if not path.is_file():
        raise SystemExit('Database not found; no changes made.')
    print(optimize(Accounts(path)))
