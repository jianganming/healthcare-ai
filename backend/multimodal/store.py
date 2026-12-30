from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from threading import RLock, local
from uuid import uuid4

class Store:
    def __init__(self, directory):
        """只创建新增目录，不触碰原知识库和医院数据库。"""
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.media = self.directory / 'media'
        self.media.mkdir(exist_ok=True)
        self.lock = RLock()  # 单进程中串行认领生成任务和会话。
        # 线程本地连接池：同线程内复用，跨线程互不干扰。
        self._local = local()
        with self.connection() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS objects (
                    id TEXT PRIMARY KEY, -- 随机记录编号
                    owner TEXT NOT NULL, -- 登录用户编号
                    kind TEXT NOT NULL, -- asset/report/document/session/plan/job
                    payload TEXT NOT NULL, -- 对应业务 JSON，包含状态和关联关系
                    created_at TEXT NOT NULL, -- 创建时间
                    updated_at TEXT NOT NULL -- 最近更新时间
                );
                CREATE INDEX IF NOT EXISTS owner_kind ON objects(owner,kind);
            ''')

    def _new_connection(self):
        """建立线程内专用连接：FastAPI 同步端点运行在线程池中，
        每线程各自持有连接避免跨线程冲突，且同线程内复用免去重复建连。"""
        conn = sqlite3.connect(self.media / 'multimodal.sqlite3', timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def connection(self):
        """按线程复用连接；按调用提交或回滚，首次使用时惰性建立。"""
        conn = getattr(self._local, 'conn', None)
        if conn is None:
            conn = self._new_connection()
            self._local.conn = conn
        with conn:
            yield conn

    def save(self, owner, kind, payload, object_id=None):
        """新建或更新所属记录；普通 float 才能进入严格 JSON。"""
        with self.lock:
            created_at = updated_at = None
            if object_id:
                old = self.get(owner, object_id, kind)
                created_at = old['created_at']  # 更新时沿用原记录的创建时间。
            object_id = object_id or uuid4().hex
            now = datetime.now(timezone.utc).isoformat()
            updated_at = now
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
            with self.connection() as conn:
                conn.execute('''INSERT INTO objects VALUES(?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at''',
                             (object_id, str(owner), kind, encoded, created_at or now, updated_at))
        # 从刚写入的 JSON 重组返回值，与原先整行回读结果一致，但省去一次数据库往返。
        return {**json.loads(encoded), 'id': object_id, 'kind': kind,
                'created_at': created_at or updated_at, 'updated_at': updated_at}

    def get(self, owner, object_id, kind=None):
        """所有详情读取都验证 owner；其他账号的编号也返回不存在。"""
        with self.connection() as conn:
            row = conn.execute('SELECT * FROM objects WHERE id=? AND owner=?', (object_id, str(owner))).fetchone()
        if not row or (kind and row['kind'] != kind):
            raise KeyError('记录不存在')
        return {**json.loads(row['payload']), 'id': row['id'], 'kind': row['kind'],
                'created_at': row['created_at'], 'updated_at': row['updated_at']}

    def list(self, owner, kind):
        """按时间倒序列出本用户的一类记录，单连接一次查询完成，不逐条回读。"""
        with self.connection() as conn:
            rows = conn.execute('''SELECT * FROM objects WHERE owner=? AND kind=? ORDER BY created_at DESC''',
                                (str(owner), kind)).fetchall()
        return [{**json.loads(row['payload']), 'id': row['id'], 'kind': row['kind'],
                 'created_at': row['created_at'], 'updated_at': row['updated_at']} for row in rows]

    def update(self, owner, object_id, **changes):
        with self.lock:
            old = self.get(owner, object_id)
            kind = old['kind']
            payload = {k: v for k, v in old.items() if k not in {'id', 'kind', 'created_at', 'updated_at'}}
            new_palyload = {**payload, **changes}
            return self.save(owner, kind, new_palyload, object_id)

    def add_file(self, owner, name, data, mime, purpose, **extra):
        suffix = Path(name).suffix.lower()
        token = uuid4().hex + suffix
        (self.media / token).write_bytes(data)
        return self.save(owner, 'asset', {'name': Path(name.replace('\\', '/')).name,
                                          'file': token, 'mime': mime, 'size': len(data), 'purpose': purpose, **extra})

    def file(self, owner, asset_id):
        """先核对所有权，再解析服务端生成的媒体路径。"""
        asset = self.get(owner, asset_id, 'asset')
        path = (self.media / asset['file']).resolve()
        if path.parent != self.media.resolve() or not path.is_file():
            raise KeyError('媒体文件不存在')
        return path, asset



