from __future__ import annotations

from contextlib import contextmanager, closing
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import sqlite3
from threading import Lock
from uuid import uuid4
from zipfile import ZipFile, BadZipFile

from langchain_core.documents import Document as KnowledgeDocument
from langchain_core.embeddings import Embeddings

from .rag import text_splitter, vector_store, search_vectors

from ..core.config import (KNOWLEDGE_INDEX_DIR, EMBEDDING_PROVIDER, EMBEDDING_MODEL,
                           EMBEDDING_BASE_URL, EMBEDDING_API_KEY)

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
EXTENSIONS = {'.txt', '.md', '.pdf', '.docx'}

#模型编码器
class EmbeddingEncoder(Embeddings):
    def __init__(self):
        self.provider = EMBEDDING_PROVIDER
        self.model = EMBEDDING_MODEL
        self.signature = sha256(f'{self.provider}:{self.model}:{EMBEDDING_BASE_URL}'.encode()).hexdigest()
        self._client = None
        self._lock = Lock()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # 实现 LangChain Embeddings 接口，确保入库向量为有效单位向量。
        return KnowledgeDocuments.normalize(self.encode(texts), len(texts))

    def embed_query(self, text: str) -> list[float]:
        # 查询和资料使用相同模型、维度及归一化方式。
        return KnowledgeDocuments.normalize(self.encode([text], query=True), 1)[0]

    def _load_local_client(self):
        # 本地模式调用 SentenceTransformer，不发送远程请求。
        from sentence_transformers import SentenceTransformer
        try:
            return SentenceTransformer(self.model, device='cpu', trust_remote_code=False,
                                       local_files_only=True)
        # 本地缓存未加载成功时允许模型库正常获取模型文件。
        except OSError:
            return SentenceTransformer(self.model, device='cpu', trust_remote_code=False)

    def _load_openai_client(self):
        # 此分支拒绝继续处理：Embedding API 尚未配置。
        if not EMBEDDING_API_KEY or not EMBEDDING_BASE_URL:
            raise ValueError('Embedding API 尚未配置')
        # API 模式使用独立 Embedding 配置创建客户端。
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(model=self.model, api_key=EMBEDDING_API_KEY,
                                base_url=EMBEDDING_BASE_URL, request_timeout=60, max_retries=1,
                                check_embedding_ctx_length=False, chunk_size=32)

    def _load_client(self):
        # 首次使用才加载模型客户端，后续请求复用。
        # 此分支拒绝继续处理：尚未配置向量模型名称。
        if not self.model:
            raise ValueError('尚未配置向量模型名称')
        # 本地模式调用 SentenceTransformer，不发送远程请求。
        if self.provider == 'local':
            return self._load_local_client()
        # API 模式使用独立 Embedding 配置创建客户端。
        if self.provider == 'openai':
            return self._load_openai_client()
        raise ValueError('不支持的向量模型提供方')

    def _local_query_inputs(self, texts: list[str], query: bool) -> list[str]:
        # 本地 BGE 查询向量补充检索指令，资料向量不加该前缀。
        if query and 'bge-' in self.model.lower():
            # 为每条查询文本补充模型需要的检索前缀。
            return ['为这个句子生成表示以用于检索相关文章：' + t for t in texts]
        return texts

    def encode(self, texts: list[str], query: bool = False) -> list[list[float]]:
        with self._lock:
            if self._client is None:
                self._client = self._load_client()
            # 本地模式调用 SentenceTransformer，不发送远程请求。
            if self.provider == 'local':
                # 调用本地向量模型并归一化输出。
                return self._client.encode(self._local_query_inputs(texts, query), batch_size=8,
                                           normalize_embeddings=True,
                                           show_progress_bar=False).tolist()
            # 查询与批量文档分别调用对应向量接口。
            if query:
                # 生成单条查询向量。
                return [self._client.embed_query(texts[0])]
            # 批量生成资料分段向量。
            return self._client.embed_documents(texts)

class KnowledgeDocuments:
    def __init__(self, directory: Path = KNOWLEDGE_INDEX_DIR, encoder=None):
        self.directory = Path(directory)
        # 装配独立向量模型配置，首次使用时才加载客户端。
        self.encoder = encoder or EmbeddingEncoder()
        self._init_lock = Lock()
        self._initialized = False
        # 短期保存 upload 阶段已解析的文本，供 process 直接复用，避免重复解析。
        self._extract_cache = {}
        # 检索索引缓存：保存已构建的 FAISS 索引及其对应的数据版本，版本未变时复用。
        self._search_lock = Lock()
        self._search_cache = None  # 形如 (version, store) 的二元组

    def _ensure_schema(self):
        with self._init_lock:
            # 第一次访问时创建目录和资料表，后续直接复用。
            if not self._initialized:
                self.directory.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(self.directory / 'documents.sqlite3', timeout=30)) as conn:
                    # 初始化文档元数据表与分段表。
                    # documents.id：上传文档唯一编号，供分段表关联。
                    # documents.filename：上传文件名，仅用于展示与格式识别。
                    # documents.digest：原文件内容摘要，用于识别重复上传。
                    # documents.original：上传原文件二进制内容，便于重新处理。
                    # documents.size：原文件字节数。
                    # documents.created_at：创建时间，用于排序和追踪记录。
                    # documents.status：处理状态：pending、processing、ready 或 failed。
                    # documents.error：错误说明；无错误时通常为空。
                    # documents.model：生成向量所使用的模型名称。
                    # documents.signature：提供方、模型和地址的配置指纹，防止混用不同向量空间。
                    # documents.dimensions：每个向量的维度数。
                    # documents.chunk_size：单个分段允许的最大字符数。
                    # documents.chunk_overlap：相邻片段重复保留的字符数，用于衔接上下文。
                    # documents.updated_at：最近更新时间，同时用于处理租约和并发领取判断。
                    # chunks.document_id：片段所属文档的编号。
                    # chunks.chunk_index：文档内从零开始的片段序号。
                    # chunks.content：当前分段的纯文本正文。
                    # chunks.vector：以 JSON 文本保存的归一化向量。
                    conn.executescript('''
                            CREATE TABLE IF NOT EXISTS documents (
                                id TEXT PRIMARY KEY, filename TEXT NOT NULL, digest TEXT UNIQUE NOT NULL,
                                original BLOB NOT NULL, size INTEGER NOT NULL, created_at TEXT NOT NULL,
                                status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
                                model TEXT NOT NULL DEFAULT '', signature TEXT NOT NULL DEFAULT '',
                                dimensions INTEGER NOT NULL DEFAULT 0, chunk_size INTEGER NOT NULL,
                                chunk_overlap INTEGER NOT NULL, updated_at TEXT NOT NULL);
                            CREATE TABLE IF NOT EXISTS chunks (
                                document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                                chunk_index INTEGER NOT NULL, content TEXT NOT NULL, vector TEXT NOT NULL,
                                PRIMARY KEY(document_id, chunk_index));
                        ''')
                self._initialized = True

    def _new_connection(self):
        conn = sqlite3.connect(self.directory / 'documents.sqlite3', timeout=30)
        conn.row_factory = sqlite3.Row
        # 启用当前 SQLite 连接的外键约束。
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    @contextmanager
    def connection(self):
        self._ensure_schema()
        conn = self._new_connection()
        try:
            with conn:
                yield conn
        finally:
            # 关闭本次 SQLite 连接，释放资源。
            conn.close()

    def settings(self) -> dict:
        return {'provider': self.encoder.provider, 'model': self.encoder.model,
                'configured': bool(self.encoder.model) and (
                            self.encoder.provider != 'openai' or bool(EMBEDDING_API_KEY and EMBEDDING_BASE_URL)),
                'max_file_bytes': MAX_FILE_BYTES, 'extensions': sorted(EXTENSIONS),
                'chunk_size': 500, 'chunk_overlap': 80}

    @staticmethod
    def _extract_text(data: bytes) -> str:
        # 文本文件先按 UTF-8 解码，编码不符再尝试 GB18030。
        try:
            return data.decode('utf-8-sig')
        # UTF-8 解码失败时尝试兼容中文编码。
        except UnicodeDecodeError:
            return data.decode('gb18030')

    @staticmethod
    def _extract_pdf(data: bytes) -> str:
        # PDF 逐页提取文字，同时限制页数和文字总量。
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data))
        # 此分支拒绝继续处理：暂不支持加密 PDF，请先解密。
        if reader.is_encrypted:
            raise ValueError('暂不支持加密 PDF，请先解密')
        # 此分支拒绝继续处理：PDF 最多支持 500 页。
        if len(reader.pages) > 500:
            raise ValueError('PDF 最多支持 500 页')
        parts = []
        length = 0
        # 逐页提取 PDF 文字并累计总长度。
        for page in reader.pages:
            part = page.extract_text() or ''
            length += len(part)
            # 此分支拒绝继续处理：提取文本超过 20 万字，请拆分文档。
            if length > MAX_TEXT_CHARS:
                raise ValueError('提取文本超过 20 万字，请拆分文档')
            parts.append(part)
        return '\n\n'.join(parts)

    @staticmethod
    def _extract_docx(data: bytes) -> str:
        # Word 先检查解压体积，再按原顺序读取段落和表格。
        from docx import Document
        with ZipFile(BytesIO(data)) as archive:
            # 此分支拒绝继续处理：Word 解压内容过大，请拆分文档。
            # 累计压缩包内文件的解压大小，限制资源占用。
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError('Word 解压内容过大，请拆分文档')
        document = Document(BytesIO(data))
        # iter_inner_content retains paragraph/table order.
        from docx.text.paragraph import Paragraph
        # 段落读取正文，表格按行和单元格拼接文本。
        # 按文档原顺序遍历段落、表格行或单元格，保留正文顺序。
        return '\n\n'.join(block.text if isinstance(block, Paragraph) else
                           '\n'.join(' | '.join(cell.text for cell in row.cells) for row in block.rows)
                           for block in document.iter_inner_content())

    @staticmethod
    def _clean_text(text: str) -> str:
        text = text.replace('\x00', '').replace('\r\n', '\n').strip()
        # 此分支拒绝继续处理：没有提取到文字；扫描 PDF 请先进行 OCR 识别。
        if not text:
            raise ValueError('没有提取到文字；扫描 PDF 请先进行 OCR 识别')
        # 此分支拒绝继续处理：提取文本超过 20 万字，请拆分文档。
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError('提取文本超过 20 万字，请拆分文档')
        return text

    @staticmethod
    def extract(filename: str, data: bytes) -> str:
        extension = Path(filename).suffix.lower()
        try:
            if extension in {'.txt', '.md'}:
                text = KnowledgeDocuments._extract_text(data)
            elif extension == '.pdf':
                text = KnowledgeDocuments._extract_pdf(data)
            elif extension == '.docx':
                text = KnowledgeDocuments._extract_docx(data)
            else:
                raise ValueError('仅支持 TXT、Markdown、PDF 和 DOCX 文件')
        # 把格式或向量处理异常转换成可读错误信息，隐藏底层异常细节。
        except (UnicodeError, BadZipFile):
            raise ValueError('文件编码或格式无效，请使用 UTF-8 文本或有效的 PDF / DOCX 文件') from None
        # 保留原异常向上抛出，由调用方统一处理。
        except ValueError:
            raise
        # 把格式或向量处理异常转换成可读错误信息，隐藏底层异常细节。
        except Exception:
            raise ValueError('文档无法解析，请确认文件未损坏且格式正确') from None
        return KnowledgeDocuments._clean_text(text)

    @staticmethod
    def split(text: str, size: int, overlap: int) -> list[str]:
        # split_text 返回正文列表，文件列表与分段分页仍使用原来的存储结构。
        return text_splitter(size, overlap).split_text(text)

    @staticmethod
    def normalize(vectors: list, expected: int) -> list[list[float]]:
        # 此分支拒绝继续处理：向量模型返回数量不符。
        if len(vectors) != expected or not vectors:
            raise ValueError('向量模型返回数量不符')
        dimension = len(vectors[0])
        # 此分支拒绝继续处理：向量维度不合法。
        if not 1 <= dimension <= 8192:
            raise ValueError('向量维度不合法')
        normalized = []
        # 逐个核对向量维度与数值，再归一化。
        for vector in vectors:
            # 此分支拒绝继续处理：向量数据不合法。
            # 逐维计算范数或执行归一化。
            if len(vector) != dimension or any(not math.isfinite(v) for v in vector):
                raise ValueError('向量数据不合法')
            # 逐维计算范数或执行归一化。
            norm = math.sqrt(sum(v * v for v in vector))
            # 此分支拒绝继续处理：向量不能为零。
            if norm == 0:
                raise ValueError('向量不能为零')
            # 逐维计算范数或执行归一化。
            normalized.append([v / norm for v in vector])
        return normalized

    @staticmethod
    def _normalize_upload_name(filename: str) -> str:
        filename = (filename or '').replace('\\', '/').split('/')[-1].strip()
        # 此分支拒绝继续处理：请上传文件名不超过 200 字的 TXT、Markdown、PDF 或 DOCX。
        if not filename or len(filename) > 200 or Path(filename).suffix.lower() not in EXTENSIONS:
            raise ValueError('请上传文件名不超过 200 字的 TXT、Markdown、PDF 或 DOCX')
        return filename

    @staticmethod
    def _validate_upload_limits(data: bytes, chunk_size: int, chunk_overlap: int) -> None:
        # 此分支拒绝继续处理：文件不能为空，且不能超过 10 MB。
        if not data or len(data) > MAX_FILE_BYTES:
            raise ValueError('文件不能为空，且不能超过 10 MB')
        # 此分支拒绝继续处理：分段长度须为 200～500，重叠须为 0～150 且不超过分段长度的三分之一。
        if not 200 <= chunk_size <= 500 or not 0 <= chunk_overlap <= min(150, chunk_size // 3):
            raise ValueError('分段长度须为 200～500，重叠须为 0～150 且不超过分段长度的三分之一')

    def _insert_or_reuse(self, conn, document_id: str, filename: str, digest: str, data: bytes,
                         now: str, chunk_size: int, chunk_overlap: int) -> tuple[str, bool]:
        # 执行参数化查询，读取当前连接可见的数据。
        existing = conn.execute('SELECT id FROM documents WHERE digest=?', (digest,)).fetchone()
        # 重复内容复用原文档编号，不再插入相同文件。
        if existing:
            document_id = existing['id']
            return document_id, True
        try:
            # 绑定数据参数并写入新记录。
            conn.execute(
                'INSERT INTO documents (id,filename,digest,original,size,created_at,status,chunk_size,chunk_overlap,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (
                document_id, filename, digest, data, len(data), now, 'pending', chunk_size, chunk_overlap, now))
        except sqlite3.IntegrityError:
            # 并发插入相同摘要时读取已存在文档，避免生成重复资料。
            # 执行参数化查询，读取当前连接可见的数据。
            document_id = conn.execute('SELECT id FROM documents WHERE digest=?', (digest,)).fetchone()['id']
            return document_id, True
        return document_id, False

    def upload(self, filename: str, data: bytes, chunk_size: int = 500, chunk_overlap: int = 80) -> dict:
        filename = self._normalize_upload_name(filename)
        # Validate extraction before creating a record; embedding failures remain retryable.
        # 按文件格式提取纯文本并检查大小。
        self._validate_upload_limits(data, chunk_size, chunk_overlap)
        text = self.extract(filename, data)
        digest = sha256(data).hexdigest()
        document_id = uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            document_id, existing = self._insert_or_reuse(conn, document_id, filename, digest, data,
                                                          now, chunk_size, chunk_overlap)
        # 重复内容复用原文档编号，不再插入相同文件。
        if existing:
            # 重复上传时清理暂存文本，避免缓存无界增长。
            self._extract_cache.pop(document_id, None)
            # 读取指定文档的当前状态与分段数量。
            return {**self.get(document_id), 'duplicate': True}
        # 把 upload 阶段已解析的文本交给 process 复用，省去同一文件的重复解析。
        self._extract_cache[document_id] = text
        try:
            # 读取原文件、生成分段并更新向量索引状态。
            return self.process(document_id)
        finally:
            # 处理结束后清掉暂存文本，缓存只在 upload→process 之间短期存在。
            self._extract_cache.pop(document_id, None)

    def _claim_lease(self, document_id: str, now: str):
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 执行参数化查询，读取当前连接可见的数据。
            row = conn.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
            # 未取得所需业务记录时提前结束，避免继续访问空对象。
            if not row:
                raise KeyError(document_id)
            # A stopped process can be retried after its lease expires.
            # 此分支拒绝继续处理：文档正在处理，请稍后刷新。
            if row['status'] == 'processing' and (
                    datetime.now(timezone.utc) - datetime.fromisoformat(row['updated_at'])).total_seconds() < 900:
                raise ValueError('文档正在处理，请稍后刷新')
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            claimed = conn.execute(
                "UPDATE documents SET status='processing',error='',updated_at=? WHERE id=? AND updated_at=?",
                (now, document_id, row['updated_at']))
            # 此分支拒绝继续处理：文档正在处理，请稍后刷新。
            if claimed.rowcount != 1:
                raise ValueError('文档正在处理，请稍后刷新')
        return row

    def _store_plain_chunks(self, document_id: str, chunks: list[str]) -> None:
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 按限定条件删除记录。
            conn.execute('DELETE FROM chunks WHERE document_id=?', (document_id,))
            # 绑定数据参数并写入新记录。
            # 为文档分段分配从零开始的顺序编号。
            conn.executemany('INSERT INTO chunks VALUES (?,?,?,?)',
                             [(document_id, i, content, '') for i, content in enumerate(chunks)])

    def _store_vector_chunks(self, document_id: str, chunks: list[str], vectors: list) -> None:
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 按限定条件删除记录。
            conn.execute('DELETE FROM chunks WHERE document_id=?', (document_id,))
            # 绑定数据参数并写入新记录。
            # 按位置配对正文与向量，保证片段索引一致。
            conn.executemany('INSERT INTO chunks VALUES (?,?,?,?)',
                             [(document_id, i, text, json.dumps(vector)) for i, (text, vector) in
                              enumerate(zip(chunks, vectors))])
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            conn.execute(
                "UPDATE documents SET status='ready',error='',model=?,signature=?,dimensions=?,updated_at=? WHERE id=?",
                (
                self.encoder.model, self.encoder.signature, len(vectors[0]), datetime.now(timezone.utc).isoformat(),
                document_id))

    def _mark_failed(self, document_id: str) -> None:
        # 处理失败时保留原文件并标记失败状态，方便后续重试。
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            conn.execute("UPDATE documents SET status='failed',error=?,updated_at=? WHERE id=?",
                         ('分段或向量化失败，请检查模型是否可用及服务端配置，然后重试。原文件已保留。',
                          datetime.now(timezone.utc).isoformat(), document_id))

    def process(self, document_id: str) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        row = self._claim_lease(document_id, now)
        try:
            # 按字符上限、句末边界和重叠区切分文本。
            # upload 暂存过解析文本时直接复用，否则按原文件重新解析。
            text = self._extract_cache.pop(document_id, None)
            if text is None:
                # 按文件格式提取纯文本并检查大小。
                text = self.extract(row['filename'], row['original'])
            chunks = self.split(text, row['chunk_size'], row['chunk_overlap'])
            self._store_plain_chunks(document_id, chunks)
            # 检查向量数量、维度和数值，再归一化。
            # 调用配置的向量模型生成真实向量。
            vectors = self.normalize(self.encoder.embed_documents(chunks), len(chunks))
            self._store_vector_chunks(document_id, chunks, vectors)
        except Exception:
            self._mark_failed(document_id)
        # 读取指定文档的当前状态与分段数量。
        return self.get(document_id)

    def list(self) -> list[dict]:
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 执行参数化查询，读取当前连接可见的数据。
            # LEFT JOIN + GROUP BY 一次聚合出分段数量，替代逐行相关子查询。
            rows = conn.execute('''SELECT d.id,d.filename,d.size,d.created_at,d.status,d.error,d.model,d.signature,d.dimensions,d.chunk_size,d.chunk_overlap,d.updated_at,
                COUNT(c.document_id) AS chunk_count FROM documents d
                LEFT JOIN chunks c ON c.document_id=d.id
                GROUP BY d.id ORDER BY d.created_at DESC''').fetchall()
        items = []
        # 当前时间在循环外取一次，供全部记录复用。
        now = datetime.now(timezone.utc)
        # 逐条整理查询记录，返回页面可用的数据。
        for row in rows:
            item = dict(row)
            signature = item.pop('signature')
            item['needs_reindex'] = item['status'] == 'ready' and signature != self.encoder.signature
            item['can_retry'] = item['status'] != 'processing' or (
                        now - datetime.fromisoformat(item['updated_at'])).total_seconds() >= 900
            items.append(item)
        return items

    def get(self, document_id: str) -> dict:
        # 按编号单行查询文档，附上分段数量，避免整表 list 过滤。
        with self.connection() as conn:
            row = conn.execute('''SELECT id,filename,size,created_at,status,error,model,signature,dimensions,chunk_size,chunk_overlap,updated_at,
                (SELECT COUNT(*) FROM chunks WHERE document_id=documents.id) AS chunk_count FROM documents WHERE id=?''',
                               (document_id,)).fetchone()
        # 未取得所需业务记录时提前结束，避免继续访问空对象。
        if row is None:
            raise KeyError(document_id)
        item = dict(row)
        signature = item.pop('signature')
        # 需重建与可重试为派生状态，与 list 的字段结构保持一致。
        item['needs_reindex'] = item['status'] == 'ready' and signature != self.encoder.signature
        item['can_retry'] = item['status'] != 'processing' or (
            datetime.now(timezone.utc) - datetime.fromisoformat(item['updated_at'])).total_seconds() >= 900
        return item

    def chunks(self, document_id: str, page: int = 1, page_size: int = 10) -> dict:
        # 读取指定文档的当前状态与分段数量。
        item = self.get(document_id)
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            # 执行参数化查询，读取当前连接可见的数据。
            rows = conn.execute(
                'SELECT chunk_index,content FROM chunks WHERE document_id=? ORDER BY chunk_index LIMIT ? OFFSET ?',
                (document_id, page_size, (page - 1) * page_size)).fetchall()
        # 逐条整理查询记录，返回页面可用的数据。
        return {'document': item, 'page': page, 'page_size': page_size, 'total': item['chunk_count'],
                'items': [{**dict(row), 'characters': len(row['content'])} for row in rows]}

    def _search_version(self) -> tuple:
        # 以 ready 文档数量和最近一次 ready 状态更新时间作为数据版本标记。
        with self.connection() as conn:
            row = conn.execute('''SELECT COUNT(*) AS document_count, MAX(updated_at) AS latest_update FROM documents
                WHERE status='ready' AND signature=?''', (self.encoder.signature,)).fetchone()
        if row is None:
            return (0, '')
        return (row['document_count'], row['latest_update'] or '')

    def _load_ready_rows(self):
        # 取得知识库 SQLite 连接并管理提交与关闭。
        with self.connection() as conn:
            rows = conn.execute('''SELECT c.content,c.vector,c.chunk_index,d.filename,d.id FROM chunks c
                JOIN documents d ON d.id=c.document_id WHERE d.status='ready' AND d.signature=?''',
                                (self.encoder.signature,)).fetchall()
        return rows

    def _search_store(self, version, query: str, limit: int) -> list[dict]:
        with self._search_lock:
            cached = self._search_cache
        # 数据版本未变化时复用已构建的 FAISS 索引，不再整表载入并重建。
        if cached is not None and cached[0] == version:
            store = cached[1]
        else:
            rows = self._load_ready_rows()
            if not rows:
                return []
            try:
                # 仅加载当前模型已完成的向量；SQLite 保留原件和分段，FAISS 负责相似检索。
                documents = [KnowledgeDocument(page_content=row['content'], metadata={
                    'source': row['filename'], 'chunk_index': row['chunk_index'],
                    'document_id': row['id'],
                }) for row in rows]
                # 入库路径 _store_vector_chunks 已写入归一化单位向量，此处不再重复归一化。
                vectors = [json.loads(row['vector']) for row in rows]
                store = vector_store(documents, vectors, self.encoder)
            except Exception:
                raise ValueError('上传文档的向量检索暂不可用，请检查向量模型配置或重新索引') from None
            with self._search_lock:
                # 构建完成后写入缓存，供后续相同版本查询复用。
                self._search_cache = (version, store)
        # 每次查询只对查询文本做一次向量化的语义保持不变。
        return search_vectors(store, query, limit)

    def search(self, query: str, limit: int = 5) -> list[dict]:
        if not query.strip() or limit < 1:
            return []
        return self._search_store(self._search_version(), query, limit)
