from pathlib import Path
from threading import Lock
from typing import Any

from langchain_community.document_loaders import TextLoader
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import Field

from ..core.config import KNOWLEDGE_DIR
from .knowledge_documents import KnowledgeDocuments
from .rag import text_splitter, vector_store, search_vectors

CHUNK_SIZE = 600
CHUNK_OVERLAP = 80
BUILD_LOCK_TIMEOUT = 0.05


class DocumentIndex:
    """内置资料目录 → 切分后的 Document 列表，按文件指纹缓存。"""

    def __init__(self, knowledge_dir: Path, chunk_size: int = CHUNK_SIZE,
                 chunk_overlap: int = CHUNK_OVERLAP):
        self.knowledge_dir = Path(knowledge_dir)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._lock = Lock()
        self._cache: tuple[tuple, list[Document]] | None = None

    def documents(self) -> list[Document]:
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)
        paths = sorted(self.knowledge_dir.glob('*.md'))
        key = self._fingerprint(paths)

        cached = self._cached(key)
        if cached is not None:
            return cached

        documents = self._split(paths)
        with self._lock:
            self._cache = (key, documents)
        return documents

    def _fingerprint(self, paths: list[Path]) -> tuple:
        """文件集合 + 内容指纹；读取间隙被删的文件记为 None。"""
        entries = []
        for path in paths:
            try:
                entries.append((path.name, hash(path.read_bytes())))
            except OSError:
                entries.append((path.name, None))
        return tuple(entries)

    def _cached(self, key: tuple) -> list[Document] | None:
        with self._lock:
            cached = self._cache
        if cached is not None and cached[0] == key:
            return cached[1]
        return None

    def _split(self, paths: list[Path]) -> list[Document]:
        splitter = text_splitter(self.chunk_size, self.chunk_overlap)
        documents = []
        for path in paths:
            loaded = TextLoader(str(path), encoding='utf-8').load()
            for index, chunk in enumerate(splitter.split_documents(loaded)):
                chunk.metadata = {'source': path.name, 'chunk_index': index}
                documents.append(chunk)
        return documents


class VectorStoreCache:
    """内置资料向量库，按(模型签名, 文档内容)缓存；同 key 只允许一个构建者。"""

    def __init__(self, encoder, build_store, build_lock_timeout: float = BUILD_LOCK_TIMEOUT):
        self.encoder = encoder
        self._build_store = build_store          # (documents, vectors, encoder) -> store
        self._build_lock_timeout = build_lock_timeout
        self._store = None
        self._key = None
        self._store_lock = Lock()                # 保护 _store / _key
        self._build_lock = Lock()                # single-flight 构建权

    def get(self, documents: list[Document]):
        key = self._key_for(documents)
        if self._hit(key):
            return self._store

        if self._build_lock.acquire(timeout=self._build_lock_timeout):
            try:
                if self._hit(key):               # double-check
                    return self._store
                store = self._build(documents)
                self._publish(key, store)
                return store
            finally:
                self._build_lock.release()

        # 没抢到构建权：等构建方完成，复用结果
        with self._build_lock:
            pass
        if self._hit(key):
            return self._store

        # 构建方异常退出、key 未写入 → 本请求兜底构建一次
        store = self._build(documents)
        self._publish(key, store)
        return store

    def _key_for(self, documents: list[Document]) -> tuple:
        return (self.encoder.signature,
                tuple((d.metadata['source'], d.page_content) for d in documents))

    def _hit(self, key: tuple) -> bool:
        with self._store_lock:
            return key == self._key

    def _publish(self, key: tuple, store) -> None:
        with self._store_lock:
            self._store = store
            self._key = key

    def _build(self, documents: list[Document]):
        if not documents:
            return None
        vectors = self.encoder.embed_documents([d.page_content for d in documents])
        return self._build_store(documents, vectors, self.encoder)


class MedicalKnowledgeRetriever(BaseRetriever):
    """把内置资料和上传资料统一为 LangChain 的 Document 返回值。"""
    service: Any = Field(exclude=True)
    limit: int = 5

    def _get_relevant_documents(self, query, *, run_manager):
        docs = []
        for item in self.service.search(query, self.limit):
            meta = {k: v for k, v in item.items() if k != 'content'}
            docs.append(Document(page_content=item['content'], metadata=meta))
        return docs


class KnowledgeService:
    """编排：内置资料检索 + 上传资料检索 + 合并排序。"""

    def __init__(self, knowledge_dir: Path = KNOWLEDGE_DIR,
                 uploaded: KnowledgeDocuments | None = None):
        self.uploaded = uploaded or KnowledgeDocuments()
        self._index = DocumentIndex(knowledge_dir)
        self._stores = VectorStoreCache(
            encoder=self.uploaded.encoder,
            build_store=vector_store,
        )

    def as_retriever(self, limit: int = 5) -> MedicalKnowledgeRetriever:
        return MedicalKnowledgeRetriever(service=self, limit=limit)

    def search(self, query: str, limit: int = 5) -> list[dict]:
        if not query.strip() or limit < 1:
            return []
        builtin = self._search_builtin(query, limit)
        uploaded = self.uploaded.search(query, limit)
        return self._merge(builtin, uploaded, limit)

    def _search_builtin(self, query: str, limit: int) -> list[dict]:
        documents = self._index.documents()
        store = self._stores.get(documents)
        return search_vectors(store, query, limit) if store else []

    @staticmethod
    def _merge(builtin: list[dict], uploaded: list[dict], limit: int) -> list[dict]:
        # 两类资料同为余弦分数，可直接排序，不混用词频与向量分数。
        return sorted(builtin + uploaded, key=lambda item: item['score'], reverse=True)[:limit]