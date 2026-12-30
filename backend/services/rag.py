import json
from hashlib import sha256
from threading import Lock

from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter

#已构建索引的模块级缓存：键为数据指纹，避免相同数据反复全量重建 FAISS。
_STORE_CACHE = {}
_STORE_CACHE_LOCK = Lock()
_STORE_CACHE_LIMIT = 8

def _store_cache_key(documents, vectors) -> str:
    """以正文、向量和元数据的哈希作为数据标识，相同输入命中同一索引。"""
    digest = sha256()
    for doc, vector in zip(documents, vectors):
        digest.update(doc.page_content.encode('utf-8'))
        digest.update(json.dumps(doc.metadata, sort_keys=True, ensure_ascii=False).encode('utf-8'))
        digest.update(json.dumps(vector).encode('ascii'))
    return digest.hexdigest()

def text_splitter(size: int = 500, overlap: int = 80):
    """按段落、换行和中文句末递归切分，最后用字符保证长度上限。"""
    return RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap,
        separators=['\n\n', '\n', '。', '！', '？', '. ', ' ', ''],
        keep_separator='end', length_function=len,
    )

def cosine_relevance(squared_distance: float) -> float:
    return max(0.0, min(1.0, 1.0 - float(squared_distance) / 2.0))

#构建一个向量模型
def vector_store(documents, vectors, embeddings):
    """从已保存的单位向量恢复 FAISS，不再次向量化原文。

    允许缓存副作用：相同（正文、向量、元数据）组合直接复用已建索引，
    返回的索引内容语义与每次全量重建完全一致。
    """
    documents = list(documents)
    vectors = list(vectors)
    key = _store_cache_key(documents, vectors)
    with _STORE_CACHE_LOCK:
        cached = _STORE_CACHE.get(key)
    # 命中缓存时直接复用已构建索引，省去全量重建。
    if cached is not None:
        return cached
    store = FAISS.from_embeddings(
        text_embeddings=list(zip([doc.page_content for doc in documents], vectors)),
        embedding=embeddings,
        metadatas=[doc.metadata for doc in documents],
        relevance_score_fn=cosine_relevance,
    )
    with _STORE_CACHE_LOCK:
        # 简单上限控制，防止长期运行时缓存无限增长。
        if len(_STORE_CACHE) >= _STORE_CACHE_LIMIT:
            _STORE_CACHE.pop(next(iter(_STORE_CACHE)))
        _STORE_CACHE[key] = store
    return store

#检索用户的问题
def search_vectors(store, query: str, limit: int = 5) -> list[dict]:
    # 使用带分数的标准检索接口，为页面保留相似度和来源信息。
    matches = store.similarity_search_with_relevance_scores(
        query, k=limit, score_threshold=0.35,
    )
    return [
        {**doc.metadata, 'content': doc.page_content,
         'score': score, 'similarity': score, 'retrieval': 'vector'}
        for doc, score in matches
    ]