# knowledge_documents.py 接口调用流程文档

对应文件：`backend/api/routers/knowledge_documents.py`，知识库文档模块，路由前缀 `/api/ai/knowledge`。

`MedicalAIService` 由 `Depends(get_ai_service)` 参数注入（图中不画）；
实际数据操作在 `KnowledgeDocuments` 服务类（`ai.knowledge.uploaded`，SQLite 存文档与分段 + FAISS 向量索引），不经过数据库仓储层。

---

## 1. GET /api/ai/knowledge/documents —— 文档列表与配置

```mermaid
flowchart TD
    A["GET /api/ai/knowledge/documents<br/>documents()<br/>文档列表接口入口"] --> B["store.list()<br/>KnowledgeDocuments.list()"]
    B --> C["connection() 打开 SQLite"]
    C --> D["SELECT 文档字段 + COUNT(chunks)<br/>LEFT JOIN chunks<br/>GROUP BY id ORDER BY created_at 倒序"]
    D --> E["逐行计算派生状态<br/>needs_reindex：签名不一致<br/>can_retry：非 processing<br/>或租约超 900 秒"]
    A --> F["store.settings()<br/>KnowledgeDocuments.settings()"]
    F --> G["返回上传格式 / 大小上限<br/>分段参数 / 向量模型配置"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `store.list()` 用 SQLite 一条 `LEFT JOIN + GROUP BY` 查询读出全部文档并聚合分段数量，再逐条算出派生状态（`needs_reindex` 表示模型签名变化需重建索引，`can_retry` 表示可重试）。
2. `store.settings()` 返回允许的文件格式、大小上限、分段参数范围和向量模型配置，供页面上传区展示。
3. 两路数据由 `ok()` 包装返回。

---

## 2. POST /api/ai/knowledge/documents —— 上传文档

```mermaid
flowchart TD
    A["POST /api/ai/knowledge/documents<br/>upload_document(file, chunk_size, chunk_overlap)<br/>上传文档接口入口"] --> B["_read_upload(file)<br/>读取上传内容"]
    B --> C{"超过 10 MB？"}
    C -- 是 --> D["raise HTTPException(413)<br/>文件不能超过 10 MB"]
    C -- 否 --> E["_run_upload()<br/>run_in_threadpool 包一层<br/>线程池执行避免阻塞事件循环"]
    E --> F["store.upload(filename, data,chunk_size, chunk_overlap)<br/>KnowledgeDocuments.upload()"]
    F --> G["_normalize_upload_name()<br/>取路径末段文件名"]
    G --> H{"文件名合法且后缀<br/>在 TXT/MD/PDF/DOCX 内？"}
    H -- 否 --> I["raise ValueError<br/>→ HTTPException(400)<br/>文件名/格式不符"]
    H -- 是 --> J["_validate_upload_limits()<br/>校验文件非空 ≤10MB<br/>分段 200~500、重叠 0~150"]
    J --> K{"参数合法？"}
    K -- 否 --> L["raise ValueError<br/>→ HTTPException(400)"]
    K -- 是 --> M["extract(filename, data)<br/>按格式提取正文"]
    M --> M1["PDF → _extract_pdf()<br/>DOCX → _extract_docx()<br/>纯文本直接读"]
    M1 --> M2["_clean_text() 清洗文本"]
    M2 --> N["sha256(data) 计算数字摘要<br/>uuid4 生成文档编号"]
    N --> O["_insert_or_reuse()<br/>SQLite 事务内按摘要查重"]
    O --> P{"摘要已存在？"}
    P -- 是 --> Q["复用原文档编号<br/>返回 {**get(), duplicate: True}<br/>提示「文件已存在」"]
    P -- 否 --> R["INSERT INTO documents<br/>status=pending"]
    R --> S["暂存解析文本<br/>_extract_cache 文档编号→正文"]
    S --> T["self.process(document_id)<br/>复用下方的索引处理流程"]
    T --> U["finally: 清掉暂存文本"]
    Q --> V["result 决定提示语<br/>_duplicate_message()"]
    A --> W["file.close()<br/>finally 中必定关闭上传文件"]
    V --> X["ok(result, 提示语)<br/>统一成功响应包装 201"]
```

**代码运行过程：**

1. `_read_upload()` 最多读 `MAX_FILE_BYTES + 1` 字节，超限直接抛 413，不落盘。
2. `_run_upload()` 用 `run_in_threadpool` 把同步的 `store.upload()` 丢进线程池，避免阻塞异步接口。
3. `upload()` 内先 `_normalize_upload_name()` 校验文件名与后缀，再 `_validate_upload_limits()` 校验文件大小与分段参数，非法抛 `ValueError` 转 400。
4. `extract()` 按格式分发到 `_extract_pdf()` / `_extract_docx()` 或直接读纯文本，经 `_clean_text()` 清洗；`sha256` 算摘要用于查重。
5. `_insert_or_reuse()` 在 SQLite 事务内按摘要查重：已存在就复用原文档编号并返回 `duplicate: True`（提示「文件已存在」）；新文档 INSERT 后 status 置 `pending`。
6. 新文档把解析文本暂存到 `_extract_cache` 后立即调用 `self.process()` 做向量化索引（见第 4 节），完成后清缓存。
7. 无论成功与否 `finally` 中 `await file.close()` 关闭上传句柄；结果由 `_duplicate_message()` 决定提示语后 `ok()` 包装返回 201。

---

## 3. GET /api/ai/knowledge/documents/{document_id}/chunks —— 分段分页阅读

```mermaid
flowchart TD
    A["GET .../documents/{document_id}/chunks<br/>document_chunks(document_id, page, page_size)<br/>分段阅读接口入口"] --> B["store.chunks(document_id, page, page_size)<br/>KnowledgeDocuments.chunks()"]
    B --> C["self.get(document_id)<br/>单表查询文档 + COUNT 分段数"]
    C --> D{"文档存在？"}
    D -- 否 --> E["raise KeyError<br/>→ HTTPException(404)<br/>文档不存在"]
    D -- 是 --> F["SELECT chunk_index, content<br/>ORDER BY chunk_index<br/>LIMIT ? OFFSET ? 分页"]
    F --> G["逐条附加 characters 字数<br/>组装 document+分页结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `chunks()` 先 `get()` 单行查文档（带分段数统计），查不到抛 `KeyError`，路由层捕获转为 404「文档不存在」。
2. 分段查询用 `LIMIT/OFFSET` 按页返回，每条附加 `characters` 字数；组装成文档信息 + 分页结构后由 `ok()` 包装返回。

---

## 4. POST /api/ai/knowledge/documents/{document_id}/reindex —— 重建索引

```mermaid
flowchart TD
    A["POST .../documents/{document_id}/reindex<br/>reindex_document(document_id)<br/>重建索引接口入口"] --> B["store.process(document_id)<br/>KnowledgeDocuments.process()"]
    B --> C["_claim_lease(document_id, now)<br/>领取处理租约"]
    C --> D{"文档存在？"}
    D -- 否 --> E["raise KeyError<br/>→ HTTPException(404)<br/>文档不存在"]
    D -- 是 --> F{"processing 且<br/>租约未超 900 秒？"}
    F -- 是 --> G["raise ValueError<br/>→ HTTPException(400)<br/>文档正在处理，请稍后刷新"]
    F -- 否 --> H["UPDATE status=processing<br/>乐观锁按 updated_at 抢占"]
    H --> I{"抢占成功？"}
    I -- 否 --> G
    I -- 是 --> J{"缓存中有暂存文本？"}
    J -- 是 --> K["直接复用 upload 暂存<br/>免去重复解析"]
    J -- 否 --> L["extract(filename, original)<br/>重新从原文件解析正文"]
    K --> M["split(text, chunk_size, chunk_overlap)<br/>按字符上限、句末边界<br/>和重叠区切分分段"]
    L --> M
    M --> N["_store_plain_chunks()<br/>DELETE 旧分段<br/>INSERT 纯文本分段"]
    N --> O["encoder.embed_documents(chunks)<br/>EmbeddingEncoder 调向量模型<br/>批量生成向量"]
    O --> P["normalize(vectors, len(chunks))<br/>校验数量/维度/数值后归一化"]
    P --> Q{"向量化成功？"}
    Q -- 否 --> R["_mark_failed()<br/>status=failed + 错误信息<br/>原文件保留可重试"]
    Q -- 是 --> S["_store_vector_chunks()<br/>DELETE 旧分段 + INSERT 带向量分段<br/>status=ready + 模型签名/维度"]
    R --> T["self.get(document_id)<br/>回读最新状态"]
    S --> T
    T --> U["ok(文档状态)<br/>提示「文档处理已结束」"]
```

**代码运行过程：**

1. `process()` 先 `_claim_lease()` 领处理租约：文档不存在抛 `KeyError` 转 404；正在处理中且租约未超过 900 秒则拒绝，转 400。
2. 抢占采用乐观锁（`UPDATE ... WHERE updated_at=?`），失败同样判为冲突。
3. 核心流程：取正文（upload 暂存的直接复用，reindex 单独调用时重新 `extract()`）→ `split()` 切分 → `_store_plain_chunks()` 先落纯文本分段 → `encoder.embed_documents()` 批量向量化 → `normalize()` 校验归一化 → 成功则 `_store_vector_chunks()` 写入带向量分段并把状态置 `ready`。
4. 任意一步异常都会 `_mark_failed()` 把状态置 `failed` 并记录错误信息，原文件保留，之后可再次点重建重试。
5. 最后 `self.get()` 回读最新状态，由 `ok()` 包装返回，提示「文档处理已结束」。
