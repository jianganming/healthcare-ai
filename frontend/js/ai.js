/* Five capabilities share one conversational interaction model. */
window.AIWorkspace = (() => {
  const U = AIUI, $ = selector => document.querySelector(selector);
  const post = payload => ({ method: "POST", body: JSON.stringify(payload) });
  const capabilities = {
    ai_triage: { workflow: "triage", name: "智能分诊", welcome: "哪里不舒服？我们从这里开始。", intro: "告诉我症状、持续时间和年龄。我会结合你的补充，提供就诊方向，并询问还需要了解的信息。", placeholder: "例如：我今年28岁，咳嗽两天，没有胸痛，需要看哪个科？", examples: ["咳嗽两天，没有胸痛，需要看哪个科？", "今天突然胸痛，还伴有呼吸困难", "胃痛反复三天，吃完饭更明显"], side: "本次就诊建议" },
    ai_record: { workflow: "record", name: "病历分析", welcome: "把病历交给我，一起补全它。", intro: "粘贴病历或口述就诊信息。我会整理成草稿，指出缺失项；你可以继续补充、纠正。", placeholder: "粘贴病历，或补充上一次整理中缺失的信息…", examples: ["28岁患者发热三天，伴干咳，尚未检查和服药。请整理病历。", "帮我整理病历，需要提供哪些信息？"], side: "病历草稿" },
    ai_order_review: { workflow: "review", name: "医嘱审核", welcome: "先选一条医嘱，再一起核对。", intro: "选择待审核医嘱，我会指出潜在风险并追问关键信息。你可以补充过敏史、剂量等，最后由医生批准或驳回。", placeholder: "请分析这条医嘱的风险，或补充患者情况…", examples: ["请分析这条医嘱，需要补充哪些信息？", "审核这条医嘱前，哪些事项必须由医生核实？"], side: "审核建议与人工决定" },
    ai_knowledge: { workflow: "knowledge", name: "知识问答", welcome: "你的问题，从可靠的资料开始。", intro: "提出医疗知识问题，回答会附上本地知识库的引用资料。也可以继续追问，或让我换一种方式解释。", placeholder: "例如：高血压患者日常如何管理？", examples: ["高血压患者日常如何管理？", "儿童用药需要核对哪些信息？", "出现胸痛时应该如何处理？"], side: "本次引用资料" },
    ai_agent: { workflow: "assistant", name: "医疗助手", welcome: "今天，有什么可以帮你？", intro: "告诉我想查询什么。我可以查询指定患者、候诊队列和病区床位，并结合查询结果回答你的后续问题。", placeholder: "例如：内科现在还有多少空床？", examples: ["内科现在还有多少空床？", "现在有哪些患者在排队？", "我想查询一位患者，需要提供什么？"], side: "本次查询依据" },
  };
  let config, page, session, busy = false, controller, orders = [], reviews = [], selectedReview, modelReady = false, requestUncertain = false;
  const storageKey = () => "medical-conversation-v3-" + page;
  const status = (text, state = "idle") => { $("#ai-status").textContent = text; $("#ai-status").dataset.state = state; };
  const saveSession = () => sessionStorage.setItem(storageKey(), JSON.stringify(session));
  function lock(value) {
    busy = value; $("#ai-workspace").setAttribute("aria-busy", String(value));
    document.querySelectorAll("#ai-workspace button, #ai-workspace input, #ai-workspace select, #ai-workspace textarea").forEach(node => {
      node.disabled = value;
    });
    $("#ai-cancel").hidden = !value; $("#ai-cancel").disabled = false;
    if (!value) {
      $("#ai-send").disabled = !modelReady || requestUncertain;
      $("#ai-input").disabled = requestUncertain;
      $("#ai-reload").hidden = !requestUncertain;
    }
  }
  function welcome() {
    const box = U.el("div", "consult-welcome");
    box.append(U.el("div", "consult-symbol", "✦"), U.el("h2", "", config.welcome), U.el("p", "", config.intro));
    const examples = U.el("div", "consult-examples");
    for (const text of config.examples) {
      const b = U.el("button", "consult-example", text); b.type = "button";
      b.addEventListener("click", () => { if (!busy) { $("#ai-input").value = text; $("#ai-input").focus(); } });
      examples.append(b);
    }
    box.append(examples); $("#ai-chat").replaceChildren(box);
  }
  function fresh() {
    session = { id: crypto.randomUUID(), patient: $("#patient-id")?.value || "", order: $("#order-select")?.value || "" };
    saveSession(); requestUncertain = false; selectedReview = null;
    welcome(); $("#ai-result").replaceChildren(U.el("p", "consult-note", "开始对话后，这里会整理本次重点。"));
    $("#review-decision").replaceChildren(); $("#ai-input").value = ""; lock(false);
    status("新对话已就绪。切换咨询对象会开始独立对话。");
  }
  function bubble(role, text) {
    $("#ai-chat .consult-welcome")?.remove();
    const box = U.el("article", "consult-bubble " + role);
    box.append(U.el("span", "bubble-author", role === "user" ? "你" : "仁心医疗助手"));
    const body = U.el("div", "bubble-body"); body.append(U.prose(text)); box.append(body);
    $("#ai-chat").append(box); scrollChat(); return body;
  }
  function scrollChat() { const chat = $("#ai-chat"); chat.scrollTop = chat.scrollHeight; }
  function renderReply(body, result) {
    body.replaceChildren(U.prose(result.answer || "这条历史记录未保存回答正文。"));
    if (result.follow_up_questions?.length) {
      const followups = U.el("div", "followups");
      followups.append(U.el("strong", "", "还想请你补充"));
      result.follow_up_questions.forEach(text => followups.append(U.el("p", "", text)));
      body.append(followups);
    }
  }
  function addList(target, title, items) {
    if (items?.length) target.append(U.card(title, items.map(item => "• " + item).join("\n")));
  }
  function link(target, label, href) { const a = U.el("a", "consult-link", label + " →"); a.href = href; target.append(a); }
  function showTools(target, toolResults) {
    const columns = {
      query_queue: [["patient_name", "患者"], ["department", "科室"], ["queue_number", "队号"], ["status", "状态"]],
      query_wards: [["name", "病区"], ["department", "科室"], ["available", "空床"], ["occupied", "已用"]],
      search_patients: [["id", "编号"], ["name", "姓名"], ["department", "科室"], ["status", "状态"]],
    };
    for (const result of toolResults || []) {
      const cols = columns[result.tool]; if (!cols) continue;
      const labels = { query_queue: "候诊队列", query_wards: "病区床位", search_patients: "患者查询" };
      target.append(U.el("h3", "", labels[result.tool]));
      const data = result.data;
      if (!data?.items?.length) { target.append(U.el("p", "consult-note", "本次查询没有找到记录。")); continue; }
      const wrap = U.el("div", "consult-table-wrap"), table = U.el("table", "consult-table");
      const head = U.el("thead"), row = U.el("tr");
      cols.forEach(([, title]) => row.append(U.el("th", "", title))); head.append(row); table.append(head);
      const body = U.el("tbody");
      data.items.forEach(item => { const tr = U.el("tr"); cols.forEach(([key]) => tr.append(U.el("td", "", item[key] ?? "—"))); body.append(tr); });
      table.append(body); wrap.append(table); target.append(wrap);
      target.append(U.el("p", "consult-note", data.limited ? "显示前20条记录，请缩小查询范围。" : "数据为本次查询时的快照。"));
    }
  }
  function resultPanel(result) {
    const target = $("#ai-result"); target.replaceChildren(); $("#review-decision").replaceChildren();
    if (config.workflow === "triage") {
      const risk = U.card(result.risk_level + " · " + result.priority, result.reason);
      risk.classList.add(result.risk_level === "高风险" ? "high" : "caution");
      target.append(risk, U.card("推荐科室", result.department)); addList(target, "下一步", result.suggested_actions);
      link(target, "确认后前往挂号", "./registration.html");
    } else if (config.workflow === "record") {
      target.append(U.card("完整度与复核", result.risk_hint));
      for (const key of ["主诉", "症状", "检查", "用药"]) target.append(U.card(key, result.sections?.[key] || "尚未提供，可在对话中补充"));
      addList(target, "待补充", result.missing_information);
      const copy = U.el("button", "quiet-button", "复制病历草稿"); copy.type = "button";
      copy.addEventListener("click", async () => {
        const text = ["病历草稿（需医生核对）", ...Object.entries(result.sections || {}).map(([key, value]) => key + "：" + (value || "未提供"))].join("\n");
        try { await navigator.clipboard.writeText(text); status("病历草稿已复制，请核对后保存。"); }
        catch { status("浏览器未允许复制，请直接选择卡片文字复制。", "error"); }
      });
      target.append(copy); link(target, "前往病历管理", "./record.html");
    } else if (config.workflow === "knowledge") {
      if (!result.references?.length) target.append(U.el("p", "consult-note", "本次没有可引用的知识库资料。可以换一种问法或补充问题背景。"));
      for (const ref of result.references || []) target.append(U.card("[" + ref.citation_id + "] " + ref.source, ref.content));
    } else if (config.workflow === "review") {
      selectedReview = result;
      const risk = U.card(result.risk_level + " · " + result.status, result.reason); risk.classList.add(result.risk_level === "高风险" ? "high" : "caution");
      target.append(risk, U.card("医嘱 #" + result.order_id + " · 分析时原文", result.content));
      addList(target, "需核对的风险", result.concerns || result.matched_rules); addList(target, "待补充", result.missing_information);
      decisionPanel(result);
    } else {
      showTools(target, result.tool_results);
      if (!result.tool_results?.length) target.append(U.el("p", "consult-note", "本轮为模型直接答复，未进行业务数据查询。"));
    }
  }
  function orderPreview() {
    const order = orders.find(item => String(item.order_id) === $("#order-select").value);
    $("#order-preview").textContent = order ? order.patient_name + " · " + order.order_type + "\n" + order.content : "请选择一条待审核医嘱。";
  }
  function historyList() {
    const target = $("#review-history"); target.replaceChildren();
    if (!reviews.length) target.append(U.el("p", "consult-note", "暂无审核记录。"));
    [...reviews].sort((a,b) => (b.created_at || "").localeCompare(a.created_at || "")).forEach(review => {
      const button = U.el("button", "review-item");
      button.append(U.el("strong", "", "医嘱 #" + review.order_id + " · " + review.status), U.el("span", "", review.content), U.el("span", "", review.created_at));
      button.addEventListener("click", () => {
        if (busy) return;
        resultPanel(review); status("正在查看历史审核建议；对话仍属于上方选中的医嘱。"); lock(false);
      }); target.append(button);
    });
  }
  async function refreshReviews() {
    const [ordersRes, reviews] = await Promise.all([U.json("/api/orders?status=" + encodeURIComponent("待审核") + "&page=1&page_size=100"), U.json("/api/ai/order-reviews")]);
    orders = ordersRes.items;
    const urlOrderId = new URLSearchParams(location.search).get("order_id");
    const select = $("#order-select"), previous = select.value || (/^\d+$/.test(urlOrderId || "") ? urlOrderId : "") || session?.order;
    select.replaceChildren(U.el("option", "", orders.length ? "请选择待审核医嘱" : "暂无待审核医嘱")); select.firstChild.value = "";
    for (const order of orders) {
      const option = U.el("option", "", "#" + order.order_id + " · " + order.patient_name + " · " + order.content.slice(0, 35));
      option.value = order.order_id; select.append(option);
    }
    select.value = orders.some(order => String(order.order_id) === previous) ? previous : "";
    orderPreview(); historyList();
  }
  function decisionPanel(result) {
    const target = $("#review-decision");
    if (["已通过", "已驳回"].includes(result.status)) {
      target.append(U.card("人工决定", result.status + " · " + (result.reviewer || "值班医生") + "\n" + (result.comment || ""))); return;
    }
    if (!orders.some(order => order.order_id === result.order_id)) {
      target.append(U.el("p", "consult-note", "这条医嘱已不在待审核列表，请刷新查看最新状态。")); return;
    }
    const form = U.el("form", "review-actions"); form.id = "decision-form";
      const name = U.el("input"); name.id = "reviewer"; name.required = true; name.maxLength = 50; name.value = "值班医生";
    const comment = U.el("textarea"); comment.id = "review-comment"; comment.maxLength = 500; comment.placeholder = "驳回时必须填写原因";
    const nl = U.el("label", "", "审核人"); nl.htmlFor = name.id;
    const cl = U.el("label", "", "人工审核意见"); cl.htmlFor = comment.id;
    const actions = U.el("div", "form-actions");
    for (const [value, label, cls] of [["approved", "批准医嘱", "btn-success"], ["rejected", "驳回医嘱", "btn-danger"]]) {
      const b = U.el("button", "btn " + cls, label); b.type = "submit"; b.value = value; actions.append(b);
    }
    form.append(nl, name, cl, comment, actions); target.append(form);
    comment.addEventListener("input", () => comment.setCustomValidity(""));
    form.addEventListener("submit", async event => {
      event.preventDefault(); if (busy) return;
      const decision = event.submitter?.value; if (!decision) return;
      if (decision === "rejected" && !comment.value.trim()) { comment.setCustomValidity("请填写驳回原因"); comment.reportValidity(); return; }
      lock(true); status("正在保存人工审核决定…", "loading");
      try {
        const updated = await U.json("/api/ai/order-reviews/" + encodeURIComponent(result.review_id) + "/decision", post({ decision, reviewer: name.value.trim(), comment: comment.value.trim() }));
        orders = orders.filter(order => order.order_id !== updated.order_id);
        resultPanel(updated); status("人工决定已保存：" + updated.status + "。医嘱状态已更新。");
        try { await refreshReviews(); } catch { status("决定已保存，列表刷新失败，请刷新记录核对。", "error"); }
      } catch (error) { status(error.message + "；请刷新记录核对后再操作。", "error"); }
      finally { lock(false); }
    });
  }
  async function restore() {
    const history = await U.json("/api/ai/sessions/" + encodeURIComponent(session.id));
    welcome(); let latest;
    for (const item of history.messages || []) {
      const body = bubble(item.role, item.content);
      if (item.role === "assistant" && item.result) { renderReply(body, item.result); latest = item.result; }
    }
    if (latest) {
      if (config.workflow === "review") latest = reviews.find(r => r.review_id === latest.review_id) || latest;
      resultPanel(latest);
    } else $("#ai-result").replaceChildren(U.el("p", "consult-note", "开始对话后，这里会整理本次重点。"));
    scrollChat();
  }
  async function submit(event) {
    event.preventDefault(); if (busy || !modelReady || requestUncertain) return;
    const message = $("#ai-input").value.trim(); if (!message) { status("请先输入问题或补充信息。", "error"); return; }
    let patientId;
    try { patientId = U.patientId($("#context-form")); }
    catch (error) { status(error.message, "error"); return; }
    const orderId = $("#order-select")?.value;
    if (config.workflow === "review" && !orderId) { status("请先选择一条待审核医嘱。", "error"); $("#order-select").focus(); return; }
    bubble("user", message); const reply = bubble("assistant", "正在阅读你的问题…");
    lock(true); controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), 240000);
    status("正在连接模型…", "loading");
    try {
      const result = await U.stream("/api/ai/conversations/stream", { workflow: config.workflow, message, session_id: session.id, patient_id: patientId, order_id: orderId ? Number(orderId) : null }, event => {
        if (event.type === "progress") { status(event.message, "loading"); reply.replaceChildren(U.prose(event.message + "…")); }
      }, controller.signal);
      renderReply(reply, result); resultPanel(result);
      $("#ai-mode").textContent = result.model + " · 本轮已回复"; $("#ai-mode").className = "model-badge connected";
      $("#ai-input").value = ""; status("答复已保存。可以继续补充，或提出下一个问题。");
      if (config.workflow === "review") {
        reviews.unshift(result); historyList();
      }
    } catch (error) {
      requestUncertain = error.name === "AbortError" || error instanceof TypeError || /保存|中断|完整结果|最终结果/.test(error.message);
      const note = error.name === "AbortError" ? "已停止等待。服务端可能仍在处理；稍后恢复记录，或开始新对话。" : error.message;
      reply.replaceChildren(U.prose("本次未获得完整答复。" + note)); status(note, "error");
      $("#ai-mode").textContent = "本轮未完成 · 请查看提示"; $("#ai-mode").className = "model-badge unavailable";
    } finally { clearTimeout(timeout); controller = null; lock(false); scrollChat(); }
  }
  async function init(name) {
    page = name; config = capabilities[name];
    // Only static markup is assigned to innerHTML. All user/model/database content uses text nodes.
    $("#ai-workspace").innerHTML = `
      <nav class="consult-nav" aria-label="AI 辅助能力"></nav>
      <div class="consult-layout">
        <section class="consult-panel">
          <div class="consult-top"><div><strong>与你一起，梳理问题</strong><div class="consult-subtitle">支持连续追问 · 本次对话保留上下文</div></div><button id="new-session" class="quiet-button" type="button">新对话</button></div>
          <div id="ai-chat" class="consult-chat" role="log" aria-label="咨询对话"></div>
          <div id="ai-status" class="consult-status" role="status" aria-live="polite">准备就绪</div>
          <form id="ai-form" class="consult-composer"><label class="sr-only" for="ai-input">输入问题或补充信息</label><textarea id="ai-input" name="message" required maxlength="6000"></textarea>
            <div class="composer-footer"><span class="composer-hint">Enter 换行 · Ctrl / ⌘ + Enter 发送</span><div><button id="ai-reload" class="quiet-button" type="button" hidden>恢复记录</button><button id="ai-cancel" class="quiet-button" type="button" hidden>停止等待</button><button id="ai-send" class="send-button" type="submit">发送 ↑</button></div></div>
          </form>
        </section>
        <aside class="consult-side">
          <section class="consult-panel side-section"><h2>咨询对象</h2><form id="context-form"><label for="patient-id">患者编号 · 可选</label><input id="patient-id" name="patient_id" type="number" min="1" step="1" placeholder="留空可直接咨询"></form><p class="consult-note">编号用于区分对话，不会自动载入病史。切换对象会开始新对话。</p><div id="order-context" hidden><label for="order-select">待审核医嘱</label><select id="order-select"></select><p id="order-preview" class="consult-note"></p><button id="review-refresh" class="quiet-button" type="button">刷新医嘱与记录</button></div></section>
          <section class="consult-panel side-section"><h2 id="result-title"></h2><div id="ai-result"></div><div id="review-decision"></div><p class="consult-note">AI 提供辅助建议；就诊、病历保存和医嘱决定请由医护人员确认。</p></section>
          <section id="review-history-section" class="consult-panel side-section" hidden><h2>审核历史</h2><div id="review-history" class="review-history"></div></section>
        </aside>
      </div>`;
    for (const [key, value] of Object.entries(capabilities)) {
      const a = U.el("a", "", value.name); a.href = "./" + key + ".html"; if (key === page) a.setAttribute("aria-current", "page"); $(".consult-nav").append(a);
    }
    $("#result-title").textContent = config.side; $("#ai-input").placeholder = config.placeholder;
    $("#context-form").addEventListener("submit", event => event.preventDefault());
    $("#ai-form").addEventListener("submit", submit);
    $("#ai-input").addEventListener("keydown", event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) { event.preventDefault(); $("#ai-form").requestSubmit(); } });
    $("#ai-cancel").addEventListener("click", () => controller?.abort());
    $("#new-session").addEventListener("click", () => { if (!busy) fresh(); });
    $("#patient-id").addEventListener("change", () => { if (!busy) fresh(); });
    $("#order-select").addEventListener("change", () => { if (!busy) { orderPreview(); fresh(); } });
    $("#ai-reload").addEventListener("click", async () => {
      lock(true);
      try { if (config.workflow === "review") await refreshReviews(); await restore(); requestUncertain = false; status("已重新读取记录。若回复仍在生成，请稍后再恢复，避免重复发送。"); }
      catch (error) { status(error.message, "error"); }
      finally { lock(false); }
    });
    $("#review-refresh").addEventListener("click", async () => {
      if (busy) return; lock(true);
      try { await refreshReviews(); if (selectedReview) resultPanel(reviews.find(r => r.review_id === selectedReview.review_id) || selectedReview); status("医嘱与审核记录已刷新。"); }
      catch (error) { status(error.message, "error"); }
      finally { lock(false); }
    });
    try { session = JSON.parse(sessionStorage.getItem(storageKey())); } catch { session = null; }
    if (!session?.id) fresh();
    else { $("#patient-id").value = session.patient || ""; welcome(); $("#ai-result").append(U.el("p", "consult-note", "正在恢复上次对话…")); }
    lock(true);
    try {
      if (config.workflow === "review") { $("#order-context").hidden = false; $("#context-form").hidden = true; $("#context-form").nextElementSibling.textContent = "选择待审核医嘱，补充患者情况后讨论风险。"; $("#review-history-section").hidden = false; await refreshReviews(); }
      await restore();
      const info = await U.json("/api/ai/agent/info"); modelReady = info.llm_enabled;
      $("#ai-mode").textContent = modelReady ? info.model + " · 已配置" : "大模型未启用";
      $("#ai-mode").className = "model-badge " + (modelReady ? "connected" : "unavailable");
      status(modelReady ? "模型已配置，发送后会真实调用。可随时开始新对话。" : "请启用大模型并重启后端，刷新页面后再使用。", modelReady ? "idle" : "error");
    } catch (error) { status("初始化未完成：" + error.message + "。请刷新页面重试。", "error"); }
    finally { lock(false); }
  }
  return { init };
})();
