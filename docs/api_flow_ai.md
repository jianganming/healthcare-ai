# ai.py 接口调用流程文档

对应文件：`backend/api/routers/ai.py`，AI 辅助模块，路由前缀 `/api/ai`。

`MedicalAIService` 与 `HospitalRepository` 由 `Depends(...)` 参数注入（图中不画）。
同步接口统一通过 `ai._complete()` 消费事件流取最终结果；流式接口直接把事件流包装成 SSE 响应。

---

## 1. POST /api/ai/triage —— AI 分诊（同步）

```mermaid
flowchart TD
    A["POST /api/ai/triage<br/>triage()"] --> B["ai.triage()"]
    B --> C["_complete()"]
    C --> D["conversation_stream()"]
    D --> E["_require_model()"]
    E --> F{"workflow 合法？"}
    F -- 否 --> F2["raise ValueError<br/>不支持的咨询类型"]
    F -- 是 --> G["_session_slot()"]
    G --> G1{"同一会话<br/>正在回复？"}
    G1 -- 是 --> G2["raise ValueError"]
    G1 -- 否 --> H["_history()"]
    H --> H0["repository.get_session()"]
    H0 --> H1{"能力/患者/医嘱<br/>上下文一致？"}
    H1 -- 否 --> H2["raise ValueError<br/>请开始新对话"]
    H1 -- 是 --> I["make_run_id()<br/>yield run_started 事件"]
    I --> J["_workflow_events()"]
    J --> J1["graph.stream()"]
    J1 --> K["① prepare_context<br/>_prepare_context()"]
    K --> L["② model_consultation<br/>_model_consultation()"]
    L --> L1["_consultation_chain()"]
    L1 --> L2["_build_consultation_inputs()"]
    L2 --> L3["_schema_json()"]
    L2 --> M["_invoke_with_correction()"]
    M --> M1["chain.invoke()"]
    M1 --> N{"输出校验通过？"}
    N -- "否，第一次" --> N1["附加纠正消息后重试"]
    N1 --> M1
    N -- "否，第二次" --> N2["raise → AIServiceError"]
    N -- 是 --> O["返回 result"]
    O --> P["③ confirm_boundaries<br/>_confirm_boundaries()"]
    P --> Q["_normalize_triage()"]
    Q --> R{"急危/急诊？"}
    R -- 是 --> R1["统一高风险+急诊<br/>建议置顶 120"]
    R -- 否 --> R2["不修改"]
    R1 --> T["逐节点 yield progress"]
    R2 --> T
    T --> T1{"还有下一节点？"}
    T1 -- 是 --> J1
    T1 -- 否 --> V["_decorate_result()"]
    V --> W["_persist_run()"]
    W --> W0{"workflow 是 review？"}
    W0 -- 是 --> W01["save_order_review()"]
    W0 -- 否 --> W1["save_ai_run()"]
    W01 --> W1
    W1 --> W2["save_session()<br/>（user 消息）"]
    W2 --> W3["_upsert_session()"]
    W3 --> W4["_insert_chat_message()"]
    W4 --> X["_remember_answer()"]
    X --> X1["save_session()<br/>（assistant 消息）"]
    X1 --> X2["_upsert_session()<br/>_insert_chat_message()"]
    X2 --> Y["yield result 事件"]
    Y --> Y1["生成器关闭<br/>_session_slot 注销"]
    Y1 --> Y2["_complete() 取出 result"]
    Y2 --> Z["ok() 返回分诊完成"]
    D -. "AIServiceError / ValueError" .-> E1["非流式无 SSE 兜底<br/>ValueError→400<br/>其余→500"]
```

**代码运行过程：**

1. **入口**：前端提交症状描述（可带患者编号），接口函数 `triage()` 收到请求后校验请求格式，取得分诊服务的依赖实例，直接把参数交给服务的分诊方法，由统一成功响应包装返回。
2. **同步消费事件流**：服务的分诊方法转调内部的通用完成方法 `_complete()`。由于本次没有指定会话编号，完成方法先临时生成一个一次性会话号，然后逐条读取对话流程产生的事件；前面的进度事件都被跳过，只保留最终结果事件并立即返回。
3. **前置校验与串行**：对话流程 `conversation_stream()` 先检查大模型是否已启用，未启用直接报「大模型尚未启用」；再检查咨询类型是否合法，不合法报「不支持的咨询类型」。随后进入会话槽位 `_session_slot()`：在锁的保护下查看该会话是否已有请求在执行，若是则提示「当前对话正在回复」；否则登记该会话，并在流程结束时自动注销，保证同一会话串行执行。
4. **恢复历史**：`_history()` 通过仓储门面 `repository.get_session()` 读取该会话的历史消息。若已有历史记录，会先核对本次的咨询能力、患者和医嘱是否与上次一致，不一致就要求用户开始新对话，避免上下文混用；核对通过（或没有历史）后，只取最近十二条消息，把用户和助手的消息还原成对话消息对象供模型使用。
5. **组织图状态**：接下来生成本次运行编号并先向页面推送一条「运行开始」事件；由于分诊流程不涉及医嘱审核，不会调用读取医嘱的方法。随后把咨询能力、用户问题、历史消息、患者编号、医嘱编号和医嘱内容组装成初始状态，交给工作流事件函数。
6. **三节点工作流**：`_workflow_events()` 先推送一条「正在读取本次问题与对话上下文」的进度，然后驱动预先编译好的三节点工作流，按「准备上下文 → 模型咨询 → 整理边界」的顺序执行。每完成一个节点，就把节点输出合并回状态、记录一条执行轨迹并推送进度事件：
   - **准备上下文**：分诊流程不注入额外资料，直接返回空的上下文和引用列表。
   - **模型咨询**：先取得分诊对应的结构化输出链（按能力缓存，首次使用时才构建，配置为正则化 JSON 输出），再组装提示词输入（系统规则、分诊任务卡、上下文、输出格式说明、历史消息和本次问题），最后交给带格式纠正的调用方法。该方法最多调用模型两次：第一次输出格式不合格时，追加一条「请按格式重新输出」的纠正消息再试一次；第二次仍不合格则报错，由外层统一包装成 AI 服务异常。成功时把模型结果转成业务字典（包含答复、风险等级、就诊优先级、推荐科室、依据和建议动作）。
   - **整理边界**：复制一份结果后调用分诊结果归一方法。若风险等级为高风险或就诊优先级为急诊，就统一这两个字段，并把「立即联系急诊医护或拨打 120」去重后放在建议列表最前面；否则保持原样。节点结束后把结果返回给工作流。
   所有节点执行完毕后，事件函数返回累积好的最终结果。
7. **运行收尾**：`_decorate_result()` 给结果补上运行元信息，包括模式标记、模型名、咨询能力、运行编号、会话编号、患者编号和生成时间，方便页面展示和问题追溯。
8. **落库**：`_persist_run()` 执行持久化：分诊不是医嘱审核流程，跳过保存审核建议这一步；随后把本次输入、结果和运行轨迹写入 AI 运行记录；再把会话上下文与用户消息写入会话存储（会话记录做更新插入，消息窗口只保留最近十二条），同时把消息归档到全局消息集合；最后由 `_remember_answer()` 把答复和需要追问的问题拼成助手消息再保存一次，流程与上面相同。
9. **返回**：流程最后推送最终结果事件，生成器随之关闭并注销会话槽位；`_complete()` 取到该结果返回给接口函数，再由 `ok()` 包装成统一成功响应，提示「分诊完成」。若过程中出现参数类错误，走全局异常处理返回 400；若出现 AI 服务异常（模型未启用、模型生成无效等），非流式接口没有流式兜底，按服务器错误 500 返回。

---

## 2. POST /api/ai/triage/stream 与 /conversations/stream —— 流式接口（SSE）

```mermaid
flowchart TD
    A["POST /api/ai/triage/stream<br/>triage_stream()<br/>流式分诊接口入口"] --> B["make_run_id('session')<br/>生成独立会话编号"]
    A --> C["ai.triage_stream()<br/>转调 conversation_stream<br/>('triage', symptoms, session_id, patient_id)"]
    C --> D["ai.conversation_stream()<br/>运行对话流程<br/>产出事件序列"]
    D --> E["_require_model()<br/>校验模型已启用"]
    D --> F{"workflow 是否合法？<br/>在 TASKS 与 assistant 中"}
    F -- "否" --> G["raise ValueError<br/>不支持的咨询类型"]
    F -- "是" --> H["_session_slot()<br/>同一会话加锁串行执行"]
    H --> I["_history()<br/>repository.get_session()<br/>读取历史消息<br/>校验能力/患者/医嘱一致<br/>恢复最近12条消息"]
    I --> J{"workflow<br/>类型？"}
    J -- "review" --> K["_load_review_order()<br/>repository.get_order()<br/>校验医嘱存在<br/>且状态为待审核"]
    J -- "assistant" --> L["_agent_events()<br/>消费 Agent 事件"]
    J -- "其他<br/>(triage/record/<br/>knowledge)" --> M["_workflow_events()<br/>消费图工作流事件"]
    L --> N["_build_agent()<br/>双重检查锁<br/>缓存编译 Agent 图"]
    N --> O["agent.stream()<br/>create_agent<br/>模型—工具循环"]
    O --> P{"消息类型？"}
    P -- "ToolMessage" --> Q["_handle_tool_message()<br/>校验工具产物<br/>推送进度"]
    P -- "AIMessage 有 tool_calls<br/>继续循环" --> Y["_handle_ai_message()<br/>推送进度"]
    P -- "AIMessage 最终答复<br/>结束循环" --> Z["输出 agent_result 事件"]
    M --> R["graph.stream()<br/>三节点工作流<br/>逐节点推进"]
    R --> S["prepare_context 节点<br/>review→_build_review_context()<br/>knowledge→_build_knowledge_context()<br/>检索知识库文档"]
    R --> T["model_consultation 节点<br/>_consultation_chain() 结构化输出链<br/>_invoke_with_correction()<br/>格式失败附加纠正重试一次"]
    R --> U["confirm_boundaries 节点<br/>triage→_normalize_triage()<br/>review→_finalize_review()<br/>knowledge→_validate_citations()"]
    U --> V["_decorate_result()<br/>补充运行元信息"]
    U --> W["_persist_run()<br/>review→save_order_review()<br/>save_ai_run() 记录运行轨迹<br/>save_session() → _remember_answer()"]
    W --> X["yield result 事件<br/>最终结果"]
    A --> AA["event_response()<br/>把事件序列包装<br/>为 SSE 响应"]
    AA --> AB["encode()<br/>逐条 json.dumps<br/>成 data:{...} SSE 数据帧"]
    E --> AB
    I --> AB
    X --> AB
    AB --> AC{"生成过程中的异常"}
    AC -- "AIServiceError / ValueError" --> AD["输出 error 事件<br/>带具体错误信息"]
    AC -- "其他未知异常" --> AE["输出通用 error 事件<br/>不暴露内部细节"]
    AC -- "正常结束" --> AF["StreamingResponse<br/>text/event-stream<br/>持续推送给前端"]
```

> 字体渲染提示：如节点文字显示偏小，可在 markdown 查看器中缩放（mermaid 支持通过主题变量 `fontSize` 调整，部分渲染器提供缩放按钮）。

**代码运行过程：**

1. **入口与会话准备**：`triage_stream()` 用 `make_run_id('session')` 生成独立会话编号，转调 `ai.triage_stream()` → `conversation_stream('triage', ...)`；对话流接口则直接调 `ai.conversation_stream(**payload.model_dump())`。入口先 `_require_model()` 校验模型已启用、校验 `workflow` 合法，再 `_session_slot()` 对同一会话加锁串行执行。
2. **恢复历史**：`_history()` 调 `repository.get_session()` 读取历史消息，校验本次的咨询能力/患者/医嘱与上次一致（不一致提示开新对话），只恢复最近 12 条消息作为上下文。
3. **按类型分流**：`workflow == 'review'` 时先 `_load_review_order()` 从数据库读医嘱并校验状态为「待审核」；`assistant` 类型走 `_agent_events()`（LangChain `create_agent` 的模型—工具循环，Agent 图经 `_build_agent()` 双重检查锁缓存编译）；triage/record/knowledge 走 `_workflow_events()`（LangGraph 三节点固定工作流 `graph.stream()`）。
4. **三节点工作流**：`prepare_context` 准备上下文（review 用医嘱原文、knowledge 用知识库检索）；`model_consultation` 经缓存的提示词模板|结构化输出链调用模型，格式不合格时 `_invoke_with_correction()` 附加纠正消息重试一次；`confirm_boundaries` 做边界处理——triage 的 `_normalize_triage()` 统一急危等级、review 的 `_finalize_review()` 标记待人工审核并保存医嘱快照、knowledge 的 `_validate_citations()` 校验引用编号，不合格直接抛错。
5. **收尾与落库**：`_decorate_result()` 补充模式、模型、会话等元信息；`_persist_run()` 落库——review 流程先 `save_order_review()` 保存建议等待人工决定，然后 `save_ai_run()` 记录输入/结果/轨迹，`save_session()`（含 `_remember_answer()` 把答复和追问写入对话记忆）。
6. **SSE 输出**：路由层 `event_response()` 把事件迭代器包成 `StreamingResponse`，`encode()` 逐条 `json.dumps` 成 `data: {...}\n\n` 帧；生成中出现 `AIServiceError`/`ValueError` 推送具体 error 事件，未知异常推送脱敏通用提示，响应头禁用缓存。

---

## 3. GET /api/ai/sessions/{session_id} —— 会话历史

```mermaid
flowchart TD
    A["GET /api/ai/sessions/{session_id}<br/>session()<br/>会话历史接口入口"] --> B["repository.get_session()<br/>按会话编号读取历史消息"]
    A --> C["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.get_session()` 读取该会话的历史对话消息，由 `ok()` 包装返回。

---

## 4. GET /api/ai/agent/info —— Agent 配置信息

```mermaid
flowchart TD
    A["GET /api/ai/agent/info<br/>agent_info()<br/>Agent 信息接口入口"] --> B["ai.agent_info()<br/>读取工具、模型配置和记忆范围"]
    A --> C["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `ai.agent_info()` 返回医疗助手 Agent 的工具列表、模型配置和记忆范围等信息，由 `ok()` 包装返回。

---

## 5. POST /api/ai/records/analyze —— AI 病历分析

```mermaid
flowchart TD
    A["POST /api/ai/records/analyze<br/>record_analysis()<br/>病历分析接口入口"] --> B["ai._complete('record', ...)<br/>消费事件流提取结果"]
    B --> C["ai.conversation_stream()<br/>运行对话流程产生事件"]
    C --> D["_require_model()<br/>校验模型已启用"]
    C --> E["_session_slot()<br/>同一会话串行执行"]
    C --> F["_workflow_events() → graph.stream()<br/>'record' 三节点工作流"]
    C --> G["_decorate_result()<br/>补充运行元信息"]
    C --> H["_persist_run()<br/>save_ai_run() 落库运行轨迹"]
    A --> I["ok()<br/>统一成功响应包装<br/>提示「病历分析完成」"]
```

**代码运行过程：**

1. 请求体解析为 `RecordAnalysisRequest`（病历内容、可选患者编号）。
2. 内部链路与 `/triage` 相同：`_complete('record', ...)` → `conversation_stream()` → `_require_model()` / `_session_slot()` / `_workflow_events()` 走 `record` 工作流，最后 `_persist_run()` 用 `save_ai_run()` 保存运行轨迹。
3. 最终结果由 `ok()` 包装，提示「病历分析完成」。

---

## 6. POST /api/ai/orders/{order_id}/review —— AI 医嘱审核

```mermaid
flowchart TD
    A["POST /api/ai/orders/{order_id}/review<br/>order_review()<br/>医嘱审核接口入口"] --> B["repository.get_order()<br/>读取医嘱原文与状态"]
    B --> C{"查到医嘱？"}
    C -- 否 --> D["raise HTTPException(404)<br/>医嘱不存在"]
    C -- 是 --> E["ai.review_order()<br/>_complete('review', order_id)"]
    E --> F["ai.conversation_stream()<br/>运行 review 工作流"]
    F --> G["_require_model() + _session_slot()<br/>模型校验与会话锁"]
    F --> H["_load_review_order()<br/>校验医嘱待审核状态"]
    F --> I["_workflow_events() → graph.stream()<br/>'review' 三节点工作流"]
    F --> J["_decorate_result() + _persist_run()<br/>→ save_order_review()<br/>保存审核建议等待人工决定"]
    A --> K["ok()<br/>统一成功响应包装<br/>提示「医嘱审核完成」"]
```

**代码运行过程：**

1. 接口先用 `repository.get_order()` 从数据库取医嘱原文，查不到直接 404。
2. `ai.review_order()` 即 `_complete('review', ...)`，在 `conversation_stream()` 内会先校验模型与会话锁，再 `_load_review_order()` 校验医嘱存在且状态为「待审核」（医嘱已处理会报错），然后走 `review` 工作流。
3. `_persist_run()` 中 review 工作流额外调用 `save_order_review()` 保存模型审核建议，等待人工决定（下两个接口）。
4. 结果由 `ok()` 包装，提示「医嘱审核完成」。

---

## 7. GET /api/ai/order-reviews —— 审核建议列表

```mermaid
flowchart TD
    A["GET /api/ai/order-reviews<br/>order_reviews()<br/>审核列表接口入口"] --> B["repository.list_order_reviews()<br/>按状态读取历史审核建议"]
    A --> C["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 按状态（可空 = 全部）调用 `repository.list_order_reviews()` 读取 AI 审核建议历史，由 `ok()` 包装返回。

---

## 8. POST /api/ai/order-reviews/{review_id}/decision —— 人工决定

```mermaid
flowchart TD
    A["POST /api/ai/order-reviews/{review_id}/decision<br/>order_review_decision()<br/>人工决定接口入口"] --> B["repository.decide_order_review()<br/>校验快照后记录人工决定<br/>联动更新医嘱"]
    B --> C{"查到审核记录？"}
    C -- 否 --> D["raise HTTPException(404)<br/>审核记录不存在"]
    C -- 是 --> E["ok()<br/>统一成功响应包装<br/>提示「审核决定已保存」"]
```

**代码运行过程：**

1. 请求体解析为 `OrderDecision`（采纳/驳回等决定）。
2. 调用 `repository.decide_order_review()`：仓库层按快照校验医嘱未被改动后，记录人工决定并联动更新医嘱状态。
3. 记录不存在抛 404；成功由 `ok()` 包装，提示「审核决定已保存」。
