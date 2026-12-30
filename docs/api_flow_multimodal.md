# multimodal/api.py 接口调用流程文档

对应文件：`backend/multimodal/api.py`，多模态医疗辅助模块，路由前缀 `/api/mm`。

**模块结构与公共约定：**

- 入口 `context(request)`：从 `app.state.multimodal` 取 `MultimodalService`、从 `request.state.user`（由中间件核验）取当前账号编号——每个接口都是先 `context()` 再干活，图中有体现；身份只认服务端核验结果，不接受客户端传入。
- 出口 `ok(value)`：multimodal 自己的响应包装，内部调 `public()` 递归剔除 `vectors`、`file` 等内部字段后返回 `{success, data}`。作为最后一个并行分支画出。
- `MultimodalService`（service.py）下挂六个业务对象：`Store`（私有 SQLite `objects` 表 + media 目录文件，线程本地连接）、`Providers`（大模型/语音/图像/视频提供方）、`Reports`、`Speech`、`Knowledge`、`Conversations`、`Education`。
- 业务代码抛 `ValueError` 由 main.py 的全局异常处理器统一转 400；`ProviderError` 是提供方调用失败的自定义异常。

---

## 1. GET /api/mm/info —— 模型配置信息

```mermaid
flowchart TD
    A["GET /api/mm/info<br/>info(request)<br/>模型配置接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.providers.info()<br/>Providers.info()"]
    C --> D["逐个模型返回<br/>模型名 + configured 是否配齐"]
    A --> E["ok(value)<br/>public() 剔除内部字段<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `providers.info()` 只查内存里的模型配置表，不发起任何网络请求，逐个模型返回名称和配置是否齐全。
2. 由 `ok()` 包装返回。

---

## 2. POST /api/mm/assets —— 上传媒体文件

```mermaid
flowchart TD
    A["POST /api/mm/assets<br/>upload(file, purpose)<br/>上传媒体接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["await file.read(MAX_BYTES + 1)<br/>最多读 20MB+1 字节"]
    C --> D["run_in_threadpool(media.accept, …)<br/>线程池执行媒体校验入库"]
    D --> E{"purpose 在白名单？<br/>扩展名在白名单？<br/>非空且 ≤20MB？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 文件格式不支持/为空/超限"]
    E -- 是 --> G["按 MIME 类型分发校验"]
    G --> H["图片 → validate_image()<br/>media.png() 解码/转向/≤2500万像素"]
    G --> I["PDF → validate_pdf()<br/>fitz 打开校验未加密 1~12 页"]
    G --> J["txt/md → validate_text()<br/>UTF-8 非空 ≤10万字符"]
    G --> K["音视频 → validate_av()<br/>落临时文件 ffmpeg 试解码"]
    H --> L["store.add_file()<br/>uuid 命名写 media 目录<br/>store.save() 记 asset 记录"]
    I --> L
    J --> L
    K --> L
    A --> M["ok(asset)<br/>统一成功响应包装"]
    A --> N["file.close()<br/>finally 必定关闭上传句柄"]
```

**代码运行过程：**

1. 先限流：`file.read(MAX_BYTES + 1)` 读到超过上限就注定失败，避免大文件浪费资源。
2. `media.accept()` 校验 purpose / 扩展名 / 大小三重白名单，再按真实类型分发：`validate_image()`（PIL 解码并统一转 PNG）、`validate_pdf()`（fitz 校验页数与加密）、`validate_text()`（UTF-8 与长度）、`validate_av()`（FFmpeg 试解码 1 秒）——校验真实内容而非只看扩展名。
3. 校验通过后 `store.add_file()` 把原件以随机文件名写入 media 目录，并在 SQLite objects 表里保存一条 asset 记录。
4. 由 `ok()` 包装返回资产信息；`finally` 中关闭上传文件。

---

## 3. GET /api/mm/assets/{asset_id} —— 下载/预览媒体

```mermaid
flowchart TD
    A["GET /api/mm/assets/{asset_id}<br/>asset(asset_id, download)<br/>媒体下载接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.file(owner, asset_id)<br/>Store.file()"]
    C --> D["store.get(owner, asset_id, 'asset')<br/>按编号+归属查询"]
    D --> E{"记录存在且<br/>归属当前账号？"}
    E -- 否 --> F["raise KeyError<br/>记录不存在"]
    E -- 是 --> G["解析媒体路径并校验<br/>路径未越出 media 目录且文件存在"]
    G --> H["FileResponse(path)<br/>按 download 决定 inline/attachment<br/>加 nosniff 与 no-store 头"]
```

**代码运行过程：**

1. `Store.file()` 先按「编号 + 归属账号」查 asset 记录——查不到或不是本账号的都视为不存在，再解析服务端文件路径并确认没有越出 media 目录。
2. 用 `FileResponse` 返回文件，`download=true` 时浏览器执行下载，否则内联预览；无论哪种都带防嗅探与禁缓存响应头。此接口直接返回文件流，不走 `ok()` 包装。

---

## 4. GET /api/mm/reports —— 报告列表

```mermaid
flowchart TD
    A["GET /api/mm/reports<br/>reports(request)<br/>报告列表接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.list(owner, 'report')<br/>SQLite 查本账号报告<br/>按创建时间倒序"]
    A --> D["ok(value)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Store.list()` 一条 SQL 按归属账号 + kind 读取全部报告记录，逐条解析 payload JSON。
2. 由 `ok()` 包装返回。

---

## 5. POST /api/mm/reports —— 识别报告

```mermaid
flowchart TD
    A["POST /api/mm/reports<br/>read_report(payload)<br/>报告识别接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.reports.read(owner, asset_id)<br/>Reports.read()"]
    C --> D["_load_report_asset()<br/>store.file() 校验归属"]
    D --> E{"purpose == 'report'？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 请选择报告图片或 PDF"]
    E -- 是 --> G["_validated_pages()<br/>media.pages() 逐页渲染<br/>PDF 逐页出预览图+文字"]
    G --> H{"页数 ≤ 12？"}
    H -- 否 --> I["raise ValueError<br/>→ 400 一次最多 12 页"]
    H -- 是 --> J["_recognize(pages)<br/>providers.structured(ReportReading, …)<br/>ChatPromptTemplate → ChatOpenAI<br/>json_mode 结构化输出<br/>视觉模型逐项抄录报告"]
    J --> K["_save_previews()<br/>逐页 store.add_file()<br/>保存预览图资产"]
    K --> L["_save_report()<br/>store.save('report')<br/>reading + original_reading<br/>confirmed=False, revision=1"]
    A --> M["ok(report)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `_load_report_asset()` 校验归属与用途，非 report 资产直接拒绝。
2. `_validated_pages()` → `media.pages()`：图片直接转 PNG；PDF 用 fitz 逐页渲染出预览图并抽取文字，校验未加密且 ≤12 页。
3. `_recognize()` 调 `providers.structured()`：把每页预览图转 base64 Data URL 组装成多模态消息，视觉模型按 `ReportReading` schema 结构化抄录，模糊处标待核对。
4. 逐页保存预览图资产，再把识别结果连同原始结果（`original_reading`，供确认时对照）存为 report 记录，`confirmed=False` 待人工核对。
5. 由 `ok()` 包装返回。

---

## 6. PUT /api/mm/reports/{report_id}/confirm —— 确认报告

```mermaid
flowchart TD
    A["PUT .../reports/{report_id}/confirm<br/>confirm_report(report_id, payload)<br/>报告确认接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.reports.confirm(owner, report_id, reading)<br/>Reports.confirm()"]
    C --> D["store.get(owner, report_id, 'report')<br/>先查旧记录"]
    D --> E["store.update()<br/>写入用户核对的 reading<br/>confirmed=True, revision+1"]
    E --> F["ok(report)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Reports.confirm()` 读取旧报告后 `store.update()` 保存人工核对的表格和正文，`confirmed=True` 并递增 revision。
2. 版本号递增的用意：旧对话绑定旧版本报告，确认后的新内容不会混进已有对话上下文。由 `ok()` 包装返回。

---

## 7. GET /api/mm/sessions —— 会话列表

```mermaid
flowchart TD
    A["GET /api/mm/sessions<br/>sessions(request)<br/>会话列表接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.list(owner, 'session')<br/>SQLite 查本账号会话<br/>按创建时间倒序"]
    A --> D["ok(value)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Store.list()` 按归属账号读取 session 记录，前端再按能力（分诊/病历/报告/知识/助手）和患者筛选展示。由 `ok()` 包装返回。

---

## 8. POST /api/mm/chat/stream —— 多模态咨询（SSE 流式）

```mermaid
flowchart TD
    A["POST /api/mm/chat/stream<br/>chat(request, payload)<br/>多模态咨询接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["return StreamingResponse(events(),<br/>media_type='text/event-stream'<br/>no-store + 不缓冲头)"]
    C --> D["events() 同步生成器<br/>Starlette 在线程池中驱动"]
    D --> E["service.chat.stream(owner, payload)<br/>Conversations.stream()"]
    E --> F["_scope(owner, payload)<br/>读取已选报告存到 _last_report<br/>组装范围标识 = 模式/患者/报告/版本"]
    F --> G["_claim_session()<br/>store.lock 锁内认领会话"]
    G --> H{"带了 session_id？"}
    H -- 是 --> I["store.get(session)<br/>比对 scope 是否一致"]
    H -- 否 --> J["store.save('session')<br/>新建会话, 取前40字做标题"]
    I --> K{"scope 一致且<br/>会话不在回答中？"}
    J --> K
    K -- 否 --> L["raise ValueError<br/>→ error 事件：范围已变/正在回答"]
    K -- 是 --> M["登记 active, 取历史消息<br/>最后12条转 Human/AIMessage"]
    M --> N["yield progress 事件<br/>正在准备资料与对话上下文"]
    N --> O{"payload.mode ==<br/>'assistant'？"}
    O -- 是（走原Agent） --> P["prepare(state)<br/>复用图准备的上下文"]
    P --> Q["legacy_ai._agent_stream(message, history)<br/>复用原有 Agent 工具调用<br/>agent_result 事件留作结果<br/>其余事件原样转发"]
    O -- 否（走本图） --> R["graph_stream(state)<br/>LangGraph StateGraph 流式<br/>prepare → answer → verify"]
    R --> R1["prepare 节点<br/>_patient_context() 校验患者<br/>_report_context() 校验报告已确认<br/>_knowledge_context() → knowledge.retriever()<br/>invoke → PictureRetriever →Knowledge.search()<br/>向库检索 5 条片段"]
    R --> R2["answer 节点<br/>knowledge 无检索结果直接兜底答复<br/>按模式选 schema：Triage/Record/<br/>Cited/DialogueAnswer<br/>providers.structured() 调大模型"]
    R --> R3["verify 节点<br/>knowledge 模式 → citations() 校验引用编号<br/>report/record 模式 → 标记 draft_only"]
    Q --> S["result.update(session_id, patient_id, mode)"]
    R3 --> S
    S --> T["store.update(sid, messages=…)<br/>追加本轮一问一答<br/>截断到最近12条"]
    T --> U["yield result 事件"]
    C -.异常转事件.-> V{"except 分支<br/>ValueError/ProviderError → 原消息<br/>KeyError → 资料或对话不存在<br/>其他 → 请检查模型服务后重试"}
    V --> W["yield error 事件<br/>保证前端拿到可读提示"]
    U --> X["finally: store.lock<br/>active.discard(sid) 释放会话"]
```

**代码运行过程：**

1. 路由函数本身不写回复：组装 `events()` 生成器交给 `StreamingResponse`，由 Starlette 在线程池中驱动，SSE 格式为 `data: {json}\n\n`。
2. `Conversations.stream()` 先 `_scope()` 组装会话范围（模式、患者、报告、报告版本），`_claim_session()` 在锁内原子地复用/新建会话并登记「回答中」标记，范围变更或并发提问直接以 error 事件拒绝。
3. 两条执行路径：`assistant` 模式复用已有的 `MedicalAIService._agent_stream()` 真实工具调用，工具过程事件逐条透传；其余模式走本模块的 LangGraph 三节点图——`prepare`（患者/报告/知识检索上下文，检索经 `PictureRetriever` 回到 `Knowledge.search()`，按 owner 文档集版本复用 FAISS 索引缓存）→ `answer`（按模式选 schema 调 `providers.structured()`）→ `verify`（校验引用编号合法性、给病历/report 结果打草稿标记），每个节点切换时推送 progress 事件。
4. 得到结果后补会话编号等字段，会话消息按 12 条上限截断后写回存储，推送最终 `result` 事件。
5. 三层异常兜底全部转为 `type: error` 的 SSE 事件而不是断流；无论成败 `finally` 都释放会话的「回答中」标记。

---

## 9. POST /api/mm/speech/transcribe —— 录音转写

```mermaid
flowchart TD
    A["POST /api/mm/speech/transcribe<br/>transcribe(payload)<br/>语音转写接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.speech.transcribe(owner, asset_id)<br/>Speech.transcribe()"]
    C --> D["store.file(owner, asset_id)<br/>校验归属并解析文件路径"]
    D --> E{"purpose == 'audio'？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 请选择录音文件"]
    E -- 是 --> G["media.audio_wav(path)<br/>ffmpeg 转 16kHz 单声道 WAV<br/>时长须 1~300 秒"]
    G --> H["providers.transcribe(wav)<br/>POST /audio/transcriptions<br/>ASR 模型返回原始转写"]
    H --> I["转写文本为空？"]
    I -- 是 --> J["raise ProviderError<br/>没有识别到语音"]
    I -- 否 --> K["store.save('transcript')<br/>保存转写记录 待人工确认"]
    A --> L["ok(transcript)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Speech.transcribe()` 校验资产归属与用途后，`media.audio_wav()` 用 FFmpeg 把录音统一转成 16kHz 单声道 WAV，并用 wave 读取真实时长，1~300 秒之外拒绝。
2. `providers.transcribe()` 以文件上传方式调 ASR 接口，返回空转写则抛 `ProviderError`。
3. 转写结果存为 transcript 记录，仅供页面展示编辑，不自动进入咨询上下文。由 `ok()` 包装返回。

---

## 10. POST /api/mm/speech/speak —— 文字转语音

```mermaid
flowchart TD
    A["POST /api/mm/speech/speak<br/>speak(payload)<br/>语音合成接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.speech.speak(owner, text, speed)<br/>Speech.speak()"]
    C --> D{"文字为空？"}
    D -- 是 --> E["raise ValueError<br/>→ 400 没有可以朗读的文字"]
    D -- 否 --> F["audio_key(text, speed)<br/>sha256(模型+声音+语速+文字)<br/>生成内容指纹"]
    F --> G["_find_cached(owner, key)<br/>进程内指纹索引 + 回查资产"]
    G --> H{"命中缓存且<br/>资产仍有效？"}
    H -- 是 --> I["直接返回已生成音频资产<br/>不再调用 TTS"]
    H -- 否 --> J["_synthesize(owner, text, speed)<br/>providers.speech()<br/>POST /audio/speech 生成 MP3"]
    J --> K["store.add_file('generated_audio')<br/>落盘并登记指纹索引"]
    A --> L["ok(asset)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 空文字直接拒绝；`audio_key()` 用「TTS 模型 + 声音 + 语速 + 文字」拼出指纹。
2. `_find_cached()` 先查进程内索引，命中后回查存储确认资产仍在（purpose 与指纹都匹配才算有效）。
3. 未命中才调 `providers.speech()` 生成 MP3，经 `store.add_file()` 落盘并登记指纹，下次同样内容直接复用，避免重复消耗 TTS 调用。由 `ok()` 包装返回。

---

## 11. GET /api/mm/knowledge —— 图文知识列表

```mermaid
flowchart TD
    A["GET /api/mm/knowledge<br/>documents(request)<br/>知识列表接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.knowledge.listing(owner)<br/>Knowledge.listing()"]
    C --> D["store.list(owner, 'document')<br/>逐条计算 needs_reindex<br/>与 chunk_count 并剔除<br/>pages/vectors 等大字段"]
    A --> E["ok(value)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Knowledge.listing()` 读取本账号全部 document 记录，逐条附上 `needs_reindex`（模型签名变化需重建）与分段数量，并剥掉 pages、vectors 等大字段。由 `ok()` 包装返回。

---

## 12. POST /api/mm/knowledge —— 提取图文资料

```mermaid
flowchart TD
    A["POST /api/mm/knowledge<br/>extract_document(payload)<br/>资料提取接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.knowledge.extract(owner, asset_id)<br/>Knowledge.extract()"]
    C --> D["store.file(owner, asset_id)<br/>校验归属并解析路径"]
    D --> E{"purpose == 'knowledge'？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 不可把报告放入资料库"]
    E -- 是 --> G["_existing_document()<br/>遍历已有文档比对 asset_id"]
    G --> H{"该资产已提取过？"}
    H -- 是 --> I["幂等返回旧文档"]
    H -- 否 --> J["_document_pages(owner, path)<br/>按文件类型分发"]
    J --> K["txt/md → _text_pages()<br/>整份作为单页直读"]
    J --> L["图片 → media.pages()<br/>单页预览图"]
    J --> M["PDF → fitz 只打开一次<br/>探测图形页码 + 逐页渲染/抽文字"]
    K --> N["_page_entry(每页)<br/>store.add_file() 存预览图"]
    L --> N
    M --> N
    N --> O{"文字 < 40 字<br/>或该页含图形？"}
    O -- 是 --> P["providers.structured(PageReading, …)<br/>视觉模型补全文字与图示说明"]
    O -- 否 --> Q["直接用提取到的原文"]
    P --> R["_persist_document()<br/>store.save('document')<br/>status=draft, original_pages 留底"]
    Q --> R
    A --> S["ok(document)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Knowledge.extract()` 校验归属与用途（明确禁止把患者报告放进资料库），同资产重复调用直接返回旧文档（幂等）。
2. `_document_pages()` 按类型分发：纯文本整份单页；图片单页；PDF 只打开一次，先探测哪些页带图片/矢量图形，再逐页渲染预览图与抽取文字。
3. 每页经 `_page_entry()`：保存预览图资产；文字过少（<40 字）或属于图形页时调视觉模型补全正文与图示说明。
4. 汇总为 draft 状态的文档记录落库，`original_pages` 保留模型原始识别供对照，待人工核对后再向量化。由 `ok()` 包装返回。

---

## 13. GET /api/mm/knowledge/{document_id} —— 资料详情

```mermaid
flowchart TD
    A["GET /api/mm/knowledge/{document_id}<br/>document(request, document_id)<br/>资料详情接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.get(owner, document_id, 'document')<br/>按编号+归属查询<br/>(kind 不符同样视为不存在)"]
    C --> D["ok(document)<br/>统一成功响应包装<br/>public() 剔除 vectors/file"]
```

**代码运行过程：**

1. `Store.get()` 按「编号 + 归属账号」查询并校验 kind，其他账号的编号一律视为不存在；返回原页、核对文本与实际切分片段。
2. 由 `ok()` 包装，`public()` 会剔除大向量等内部字段。

---

## 14. PUT /api/mm/knowledge/{document_id}/index —— 核对后向量化

```mermaid
flowchart TD
    A["PUT .../knowledge/{document_id}/index<br/>index_document(document_id, payload)<br/>向量化接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.knowledge.index(owner, document_id, pages)<br/>Knowledge.index()"]
    C --> D["store.lock 锁内<br/>store.get(document)"]
    D --> E{"正在 processing？"}
    E -- 是 --> F["raise ValueError<br/>→ 400 该资料正在向量化"]
    E -- 否 --> G{"页数与上传一致？<br/>每页非空 ≤10万字符？"}
    G -- 否 --> H["raise ValueError<br/>→ 400 请逐页填写核对内容"]
    G -- 是 --> I["store.update(status=processing, pages=…)<br/>先落核对后的正文"]
    I --> J["text_splitter().split_text()<br/>逐页切分带页码/预览的 chunks"]
    J --> K["encoder.embed_documents(chunks)<br/>EmbeddingEncoder 批量生成向量"]
    K --> L{"向量数量与分段一致？"}
    L -- 否 --> M["raise ValueError"]
    L -- 是 --> N["store.update(status='ready',<br/>chunks+vectors+signature)"]
    M --> O["异常分支: store.update(status='failed')<br/>核对正文已保留 可重试<br/>再抛 ValueError → 400"]
    N --> P["ready 后才可被检索"]
    A --> Q["ok(document)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Knowledge.index()` 在 Store 锁内先读文档：处理中直接拒绝；逐页核对文本的数量、非空、长度校验不符也拒绝。
2. 通过后先把核对后的正文和 `processing` 状态落库，再在锁外切分（带来源页码与预览图编号）、`EmbeddingEncoder.embed_documents()` 批量向量化。
3. 向量数量校验一致才整批写入并把状态置 `ready`——只有全部成功才进入可检索状态；任何异常把状态置 `failed`，核对正文保留，可重新提交。由 `ok()` 包装返回最新文档。

---

## 15. GET /api/mm/education/plans —— 宣教脚本列表

```mermaid
flowchart TD
    A["GET /api/mm/education/plans<br/>plans(request)<br/>宣教脚本列表接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.list(owner, 'plan')<br/>SQLite 查本账号脚本<br/>按创建时间倒序"]
    A --> D["ok(value)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Store.list()` 读取本账号全部 plan 记录，含脚本内容、检索依据、确认状态与版本号。由 `ok()` 包装返回。

---

## 16. POST /api/mm/education/plans —— 生成宣教草稿

```mermaid
flowchart TD
    A["POST /api/mm/education/plans<br/>create_plan(payload)<br/>宣教草稿接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.education.plan(owner, topic)<br/>Education.plan()"]
    C --> D["knowledge.search(owner, topic)<br/>图文知识库检索依据片段"]
    D --> E{"检索到资料？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 请先上传并向量化相关资料"]
    E -- 是 --> G["拼接检索片段为依据文本"]
    G --> H["providers.structured(EducationPlan, …)<br/>语言模型只依据资料编写宣教<br/>不新增诊断与剂量"]
    H --> I["store.save('plan')<br/>plans 记录含 references<br/>confirmed=False, revision=1"]
    A --> J["ok(plan)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Education.plan()` 先用 `Knowledge.search()` 在本账号已向量化的资料里检索主题片段，一条都查不到直接拒绝。
2. 把检索片段拼进提示词，调 `providers.structured()` 按 `EducationPlan` schema 生成通俗宣教脚本，落库为 `confirmed=False` 的草稿。
3. 由 `ok()` 包装返回。

---

## 17. PUT /api/mm/education/plans/{plan_id}/confirm —— 确认宣教脚本

```mermaid
flowchart TD
    A["PUT .../plans/{plan_id}/confirm<br/>confirm_plan(plan_id, payload)<br/>脚本确认接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.education.confirm(owner, plan_id, plan)<br/>Education.confirm()"]
    C --> D["store.get(owner, plan_id, 'plan')<br/>查旧版本"]
    D --> E["store.update(plan=…, confirmed=True, revision+1)"]
    E --> F["ok(plan)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Education.confirm()` 保存用户核对的脚本并递增版本号；已有媒体保留其原版本，新版本需重新生成媒体。由 `ok()` 包装返回。

---

## 18. POST /api/mm/education/plans/{plan_id}/render —— 提交媒体生成

```mermaid
flowchart TD
    A["POST .../plans/{plan_id}/render<br/>render_plan(plan_id, payload)<br/>媒体生成接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.education.render(owner, plan_id, payload)<br/>Education.render()"]
    C --> D["store.lock 锁内 store.get(plan)"]
    D --> E{"脚本已确认？"}
    E -- 否 --> F["raise ValueError<br/>→ 400 请先核对并确认脚本"]
    E -- 是 --> G{"视频需要素材？<br/>uploaded / image_generated 模式"}
    G -- 是 --> H["store.file() 校验素材<br/>purpose 与格式匹配？"]
    G -- 否 --> I["组装幂等 key =<br/>plan_id+版本+类型+视频模式+素材"]
    H -- 否 --> J["raise ValueError<br/>→ 400 请选择正确类型素材"]
    H -- 是 --> I
    I --> K{"同 key 任务已存在<br/>且未失败？"}
    K -- 是 --> L["直接返回已有任务<br/>不重复提交"]
    K -- 否 --> M["store.save('job')<br/>status=queued, message=等待生成"]
    M --> N["pool.submit(work, owner, job_id)<br/>提交后台线程池（4 workers）<br/>接口立即返回"]
    A --> O["ok(job)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Education.render()` 在锁内核验：脚本必须已确认；视频的 uploaded / image_generated 模式还要校验素材类型。
2. 以「脚本+版本+媒体类型+视频模式+素材」作为幂等 key，扫已有任务命中且未失败即直接复用，避免重复付费提交。
3. 新任务以 `queued` 落库后 `pool.submit()` 丢进后台线程池，接口立即返回任务编号；真正生成在后台异步执行，页面靠下面两个接口追踪。由 `ok()` 包装返回。

---

## 19. GET /api/mm/education/jobs —— 生成任务列表

```mermaid
flowchart TD
    A["GET /api/mm/education/jobs<br/>jobs(request)<br/>任务列表接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.store.list(owner, 'job')<br/>SQLite 查本账号任务<br/>按创建时间倒序"]
    A --> D["ok(value)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Store.list()` 读取本账号全部 job 记录——任务状态全部持久化在 SQLite，页面重开仍能看到；服务重启后 `MultimodalService.recover()` 还会把中断任务恢复成 waiting/uncertain/failed 等明确状态。由 `ok()` 包装返回。

---

## 20. POST /api/mm/education/jobs/{job_id}/poll —— 轮询视频任务

```mermaid
flowchart TD
    A["POST .../jobs/{job_id}/poll<br/>poll_job(job_id)<br/>轮询任务接口入口"] --> B["context(request)<br/>取 service 与当前账号"]
    B --> C["service.education.poll(owner, job_id)<br/>Education.poll()"]
    C --> D["store.lock 内 store.get(job)"]
    D --> E{"任务处于 waiting？"}
    E -- 否 --> F["直接返回当前任务<br/>不重复提交远端查询"]
    E -- 是 --> G["store.update(status=checking)<br/>占位防止并发重复查询"]
    G --> H["providers.video_status(request_id)<br/>POST /video/status 查远端任务"]
    H --> I{"远端状态？"}
    I -- Succeed --> J["store.update(composing)<br/>pool.submit(finish_remote)<br/>后台认领合成"]
    J --> K["finish_remote()<br/>providers.download(url)<br/>https/非内网/≤80MB 校验下载"]
    K --> L["compose(owner, job_id, audio, source)<br/>media.compose_video()<br/>FFmpeg 拼接旁白+海报/短片"]
    L --> M["complete()<br/>store.add_file('generated')<br/>status=completed"]
    I -- Failed/Canceled --> N["store.update(status='failed')<br/>提供方未能生成"]
    I -- 其他（生成中） --> O["store.update(status='waiting')<br/>稍后再刷新"]
    H -- 查询异常 --> P["store.update(status='waiting')<br/>远端编号已保留 可继续查询"]
    A --> Q["ok(job)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `Education.poll()` 只在 `waiting` 状态才发起远端查询，先把状态占位为 `checking` 并加锁，避免并发重复查询——永远不会重新提交生成任务，只会查询已有 request_id。
2. `providers.video_status()` 查远端：成功则后台线程认领 `finish_remote()`（先经安全校验下载 80MB 以内视频，再 `media.compose_video()` 用 FFmpeg 与完整旁白合成）；失败/取消置 `failed`；仍在生成或查询异常都恢复 `waiting`，后续可继续刷新。
3. 合成成功经 `complete()` 落盘媒体并置 `completed`。由 `ok()` 包装返回最新任务状态。
