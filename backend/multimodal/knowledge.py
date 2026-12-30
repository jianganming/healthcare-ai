import re
import fitz
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import Field
from typing import Any

from backend.services.knowledge_documents import EmbeddingEncoder
from backend.services.rag import text_splitter, vector_store, search_vectors
from backend.multimodal import media
from backend.multimodal.models import PageReading

MIN_TEXT_LEN = 40          # 文字少于该值的页交给视觉模型补全
MAX_TEXT_LEN = 100_000     # 单页核对文本上限
MAX_PAGES = 12             # PDF 页数上限
TOP_K = 5

# 实例级索引缓存：键 (owner, 模型签名)，值为 (文档集版本, store)
_INDEX_CACHE: dict[tuple, tuple] = {}


class PictureRetriever(BaseRetriever):
    service: Any = Field(exclude=True)
    owner: str

    def _get_relevant_documents(self, query, *, run_manager):
        return [
            Document(
                page_content=row['content'],
                metadata={k: v for k, v in row.items() if k != 'content'},
            )
            for row in self.service.search(self.owner, query)
        ]


class DocumentExtractor:
    """把知识资产提取为带预览图的逐页记录。"""

    def __init__(self, store, providers):
        self.store = store
        self.providers = providers

    def extract(self, owner, asset_id, asset, path) -> list[dict]:
        if path.suffix.lower() in {'.txt', '.md'}:
            return self._text_pages(path)
        if path.suffix.lower() == '.pdf':
            return self._pdf_pages(owner, path)
        return self._image_pages(owner, path)

    def _text_pages(self, path) -> list[dict]:
        return [{'page': 1, 'text': path.read_text('utf-8-sig'), 'preview_id': None}]

    def _image_pages(self, owner, path) -> list[dict]:
        page_pairs = media.pages(path)
        return [self._page_entry(owner, image, text, index, graphical=set())
                for index, (image, text) in enumerate(page_pairs, 1)]

    def _pdf_pages(self, owner, path) -> list[dict]:
        with fitz.open(path) as pdf:
            self._validate_pdf(pdf)
            graphical = self._graphical_pages(pdf)
            page_pairs = [self._render_pdf_page(page) for page in pdf]
        return [self._page_entry(owner, image, text, index, graphical)
                for index, (image, text) in enumerate(page_pairs, 1)]

    @staticmethod
    def _validate_pdf(pdf):
        if pdf.is_encrypted or not 1 <= len(pdf) <= MAX_PAGES:
            raise ValueError(f'请上传未加密且不超过 {MAX_PAGES} 页的 PDF')

    @staticmethod
    def _graphical_pages(pdf) -> set[int]:
        """带图片或矢量绘图的页码；含文字的页也可能带流程图，不能只看文字量。"""
        return {i for i, page in enumerate(pdf, 1) if page.get_images() or page.get_drawings()}

    @staticmethod
    def _render_pdf_page(page) -> tuple[bytes, str]:
        # 按页面尺寸控制渲染像素，避免异常 PDF 创建巨大位图
        scale = min(1.8, 2200 / max(page.rect.width, page.rect.height, 1))
        image = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes('png')
        return image, page.get_text().strip()

    def _page_entry(self, owner, image, extracted, index, graphical) -> dict:
        preview = self.store.add_file(owner, f'资料第{index}页.png', image, 'image/png', 'preview')
        if len(extracted) < MIN_TEXT_LEN or index in graphical:
            extracted = self._vision_read(image)
        return {'page': index, 'text': extracted, 'preview_id': preview['id']}

    def _vision_read(self, image) -> str:
        result = self.providers.structured(
            PageReading,
            '提取可见文字和图示步骤，未知信息留空。',
            '逐段读取这页资料，保留表格和顺序，不新增医学建议。',
            [image], vision=True,
        )
        return result.text + '\n图示说明：' + result.description


class DocumentIndexer:
    """核对文本 → 切分 → 向量化，成功后才标记 ready。"""

    def __init__(self, store, encoder):
        self.store = store
        self.encoder = encoder

    def index(self, owner, document_id, texts):
        with self.store.lock:
            doc = self._validated_doc(owner, document_id, texts)
            pages = [{**p, 'text': text} for p, text in zip(doc['pages'], texts)]
            self.store.update(owner, document_id, status='processing', pages=pages, chunks=[], error='')

        try:
            chunks = self._split_pages(doc['name'], document_id, pages)
            vectors = self._embed(chunks)
        except Exception:
            self.store.update(owner, document_id, status='failed',
                              error='向量化失败，核对正文已保存，请检查 Embedding 配置后重试')
            raise ValueError('向量化失败，核对正文已保存，可以重试') from None

        return self.store.update(owner, document_id, status='ready', chunks=chunks, vectors=vectors,
                                 signature=self.encoder.signature, error='')

    def _validated_doc(self, owner, document_id, texts):
        doc = self.store.get(owner, document_id, 'document')
        if doc['status'] == 'processing':
            raise ValueError('该资料正在向量化，请稍后刷新')
        if len(texts) != len(doc['pages']) or any(not t.strip() or len(t) > MAX_TEXT_LEN for t in texts):
            raise ValueError('请逐页填写非空、十万字符以内的核对内容')
        return doc

    @staticmethod
    def _split_pages(name, document_id, pages) -> list[dict]:
        chunks = []
        for page in pages:
            for index, text in enumerate(text_splitter().split_text(page['text'])):
                chunks.append({
                    'content': text,
                    'source': name,
                    'page': page['page'],
                    'preview_id': page['preview_id'],
                    'chunk_index': index,
                    'document_id': document_id,
                })
        return chunks

    def _embed(self, chunks) -> list:
        vectors = self.encoder.embed_documents([c['content'] for c in chunks])
        if len(vectors) != len(chunks):
            raise ValueError('返回向量数量不符')
        return vectors


class KnowledgeIndexCache:
    """按 (owner, 模型签名) 缓存向量库，文档集版本变化时失效。"""

    def __init__(self, store, encoder):
        self.store = store
        self.encoder = encoder

    def get(self, owner, version):
        cache_key = (str(owner), self.encoder.signature)
        cached = _INDEX_CACHE.get(cache_key)
        if cached is not None and cached[0] == version:
            return cached[1]

        store = self._build(owner)
        if store is None:
            return None
        _INDEX_CACHE[cache_key] = (version, store)
        return store

    def _build(self, owner):
        chunks, vectors = self._ready_chunks(owner)
        if not chunks:
            return None
        documents = [
            Document(page_content=c['content'], metadata={k: v for k, v in c.items() if k != 'content'})
            for c in chunks
        ]
        return vector_store(documents, vectors, self.encoder)

    def _ready_chunks(self, owner) -> tuple[list, list]:
        chunks, vectors = [], []
        for doc in self.store.list(owner, 'document'):
            if doc['status'] == 'ready' and doc['signature'] == self.encoder.signature:
                chunks.extend(doc['chunks'])
                vectors.extend(doc['vectors'])
        return chunks, vectors


class Knowledge:
    """图文知识编排：提取 → 索引 → 检索 → 引用 → 列表。"""

    def __init__(self, store, providers, encoder=None):
        self.store = store
        self.providers = providers
        self.encoder = encoder or EmbeddingEncoder()
        self.extractor = DocumentExtractor(store, providers)
        self.indexer = DocumentIndexer(store, self.encoder)
        self.index_cache = KnowledgeIndexCache(store, self.encoder)

    # ---------- 提取 ----------

    def extract(self, owner, asset_id):
        path, asset = self.store.file(owner, asset_id)
        if asset['purpose'] != 'knowledge':
            raise ValueError('请选择知识资料，不可把患者报告直接放入资料库')
        existing = self._existing_document(owner, asset_id)
        if existing:
            return existing
        pages = self.extractor.extract(owner, asset_id, asset, path)
        return self._persist_document(owner, asset_id, asset, pages)

    def _existing_document(self, owner, asset_id):
        for old in self.store.list(owner, 'document'):
            if old['asset_id'] == asset_id:
                return old
        return None

    def _persist_document(self, owner, asset_id, asset, pages):
        return self.store.save(owner, 'document', {
            'asset_id': asset_id,
            'name': asset['name'],
            'pages': pages,
            'original_pages': pages,
            'status': 'draft',
            'chunks': [],
            'error': '',
            'signature': '',
        })

    # ---------- 索引 ----------

    def index(self, owner, document_id, texts):
        return self.indexer.index(owner, document_id, texts)

    # ---------- 检索 ----------

    def search(self, owner, query):
        if not query.strip():
            return []
        version = self._document_set_version(owner)
        store = self.index_cache.get(owner, version)
        if store is None:
            return []
        return search_vectors(store, query, TOP_K)

    def _document_set_version(self, owner) -> tuple:
        # ready 文档数量 + 最新更新时间：文档集变动即失效缓存
        ready = [
            d for d in self.store.list(owner, 'document')
            if d['status'] == 'ready' and d['signature'] == self.encoder.signature
        ]
        latest = max((d.get('updated_at') or '' for d in ready), default='')
        return len(ready), latest

    def retriever(self, owner):
        return PictureRetriever(service=self, owner=str(owner))

    # ---------- 引用 ----------

    @staticmethod
    def citations(result, references):
        ids = Knowledge._parse_source_ids(result)
        cited = Knowledge._parse_cited_numbers(result['answer'])
        Knowledge._validate_citations(ids, cited, len(references))
        return {**result, 'references': [{**references[i - 1], 'citation_id': i} for i in ids]}

    @staticmethod
    def _parse_source_ids(result) -> list[int]:
        return list(dict.fromkeys(result.pop('source_ids', [])))

    @staticmethod
    def _parse_cited_numbers(answer: str) -> set[int]:
        return {int(i) for i in re.findall(r'\[(\d+)\]', answer)}

    @staticmethod
    def _validate_citations(ids, cited, reference_count):
        out_of_range = any(i < 1 or i > reference_count for i in ids)
        missing = not cited.issubset(set(ids))
        if out_of_range or missing:
            raise ValueError('回答引用未通过校验，请重新提问')

    # ---------- 列表 ----------

    def listing(self, owner):
        return [self._listing_item(d) for d in self.store.list(owner, 'document')]

    def _listing_item(self, doc) -> dict:
        needs_reindex = doc['status'] == 'ready' and doc['signature'] != self.encoder.signature
        excluded = {'vectors', 'chunks', 'original_pages', 'pages'}
        item = {**doc, 'needs_reindex': needs_reindex, 'chunk_count': len(doc['chunks'])}
        return {k: v for k, v in item.items() if k not in excluded}