"""Private temporary identity + recognized revenue index.

Disk-backed in the signed compact commercial path. Revenue kept as decimal
integer TEXT and accumulated in Python (no SQLite 64-bit overflow or
float coercion). No persistent customer record or network access.
"""
import sqlite3,tempfile
from pathlib import Path
from .field_operations import ident

class MemoryIndex:
    def __init__(self):self.rows={};self.eids=set();self.acceptance_ids=set()
    def __enter__(self):return self
    def __exit__(self,*args):return None
    def add(self,wid,eid,bid,state,acceptance_id=None):
        if wid in self.rows:raise ValueError('duplicate work ID')
        if eid in self.eids:raise ValueError('duplicate work evidence ID')
        if acceptance_id is not None:
            if acceptance_id in self.acceptance_ids:raise ValueError('duplicate actual acceptance record')
            self.acceptance_ids.add(acceptance_id)
        self.eids.add(eid);self.rows[wid]=(bid,state,0,False)
    def get(self,wid):return self.rows.get(wid)
    def add_revenue(self,wid,row,part):
        b,s,n,seen=row;self.rows[wid]=(b,s,n+part,True)
    def verify_accepted(self):
        for b,s,n,seen in self.rows.values():
            if s=='accepted_on_time_work' and (not seen or n<0):raise ValueError('accepted work lacks explicit reconciled nonnegative recognized revenue')
    def __len__(self):return len(self.rows)

class DiskIndex:
    def __init__(self):
        self.temp=None;self.conn=None;self.count=0
    def __enter__(self):
        self.temp=tempfile.TemporaryDirectory(prefix='eaco-private-work-')
        try:
            self.conn=sqlite3.connect(str(Path(self.temp.name)/'index.sqlite'))
            self.conn.execute('PRAGMA cache_size=-8192')
            self.conn.execute('PRAGMA temp_store=FILE')
            self.conn.execute('PRAGMA synchronous=OFF')
            self.conn.execute('CREATE TABLE w (wid TEXT PRIMARY KEY, eid TEXT NOT NULL UNIQUE, bid TEXT NOT NULL, state TEXT NOT NULL, rev TEXT NOT NULL, seen INTEGER NOT NULL, acceptance_id TEXT UNIQUE)')
            return self
        except BaseException:
            self.__exit__(None,None,None)
            raise
    def __exit__(self,*args):
        try:
            if self.conn is not None:self.conn.close()
        finally:
            self.conn=None
            if self.temp is not None:self.temp.cleanup()
            self.temp=None
    def add(self,wid,eid,bid,state,acceptance_id=None):
        # Input identity length cap avoids pathological disk/text records.
        for k in (wid,eid,bid)+((acceptance_id,) if acceptance_id is not None else ()):
            if len(ident(k,'work identity'))>512:raise ValueError('work identity too long')
        try:self.conn.execute('INSERT INTO w VALUES(?,?,?,?,?,?,?)',(wid,eid,bid,state,'0',0,acceptance_id))
        except sqlite3.IntegrityError as e:raise ValueError('duplicate work ID, work evidence ID, or acceptance record') from e
        self.count+=1
    def get(self,wid):
        if type(wid) is not str:return None
        row=self.conn.execute('SELECT bid,state,rev,seen FROM w WHERE wid=?',(wid,)).fetchone()
        return (row[0],row[1],int(row[2]),bool(row[3])) if row is not None else None
    def add_revenue(self,wid,row,part):
        b,s,n,seen=row
        self.conn.execute('UPDATE w SET rev=?,seen=1 WHERE wid=?',(str(n+part),wid))
    def verify_accepted(self):
        for n,seen in self.conn.execute("SELECT rev,seen FROM w WHERE state='accepted_on_time_work'"):
            if not seen or int(n)<0:raise ValueError('accepted work lacks explicit reconciled nonnegative recognized revenue')
    def __len__(self):return self.count
