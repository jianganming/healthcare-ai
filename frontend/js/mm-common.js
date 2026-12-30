/* 多模态页面共用的请求、弹层、来源卡片和多轮对话。 */
window.MM = (() => {
  const e = window.escapeHtml;
  const $ = (selector, root = document) => root.querySelector(selector);
  const url = (id) => "/api/mm/assets/" + encodeURIComponent(id);
  function status(target, text, error = false) {
    target.textContent = text;
    target.classList.toggle("error", error);
  }
  async function request(path, payload, method = "POST") {
    return api(
      "/api/mm" + path,
      payload === undefined ? {} : { method, body: JSON.stringify(payload) },
    );
  }
  async function busy(button, output, action) {
    if (button.disabled) return;
    const old = button.textContent;
    button.disabled = true;
    button.textContent = "处理中…";
    status(output, "正在处理，请稍候");
    try {
      const result = await action();
      status(output, "操作已完成");
      return result;
    } catch (error) {
      status(output, error.message, true);
      return null;
    } finally {
      button.disabled = false;
      button.textContent = old;
    }
  }
  async function upload(file, purpose) {
    if (!file) throw Error("请先选择文件");
    if (file.size > 20 * 1024 * 1024) throw Error("单个文件不能超过 20 MB");
    const form = new FormData();
    form.append("file", file);
    form.append("purpose", purpose);
    const response = await fetch("/api/mm/assets", {
      method: "POST",
      body: form,
    });
    const body = await response.json();
    if (!response.ok)
      throw Error(body.message || body.detail || "文件上传失败");
    return body.data;
  }
  function dialog(title, html) {
    const node = document.createElement("dialog");
    node.className = "mm-dialog mm-page";
    node.innerHTML = `<div class="mm-dialog-head"><h2>${e(title)}</h2><button class="mm-btn" type="button" aria-label="关闭弹层">关闭 ×</button></div><div class="mm-dialog-body">${html}</div>`;
    node.querySelector("button").onclick = () => node.close();
    node.addEventListener("close", () => node.remove());
    document.body.append(node);
    node.showModal();
    return node;
  }
  function image(id, title = "原始页面") {
    dialog(
      title,
      `<img class="mm-full-image" src="${url(id)}" alt="${e(title)}">`,
    );
  }
  function previews(ids, target) {
    target.replaceChildren();
    ids.forEach((id, i) => {
      const button = document.createElement("button");
      button.className = "mm-btn";
      button.type = "button";
      button.innerHTML = `<img class="mm-preview" src="${url(id)}" alt="第 ${i + 1} 页，点击放大">`;
      button.onclick = () => image(id, `第 ${i + 1} 页`);
      target.append(button);
    });
  }
  function sources(rows, target) {
    rows.forEach((row) => {
      const box = document.createElement("div");
      box.className = "mm-source";
      box.innerHTML = `<strong>${row.citation_id ? "[" + e(row.citation_id) + "] " : ""}${e(row.source)} · 第 ${e(row.page)} 页</strong><p>${e(row.content)}</p><small>向量相似度 ${Number(row.score || row.similarity || 0).toFixed(3)}</small>`;
      if (row.preview_id) {
        const b = document.createElement("button");
        b.className = "mm-btn";
        b.textContent = "查看原页";
        b.onclick = () => image(row.preview_id, row.source);
        box.append(b);
      }
      target.append(box);
    });
  }
  async function patients(select) {
    const rows = (await api("/api/patients?page=1&page_size=100")).items;
    select.innerHTML =
      '<option value="">不关联患者</option>' +
      rows
        .map(
          (p) =>
            `<option value="${Number(p.id)}">${e(p.name)} · ${Number(p.id)}</option>`,
        )
        .join("");
  }
  async function speak(text, target, button) {
    const output = document.createElement("div");
    output.className = "mm-status";
    target.append(output);
    await busy(button, output, async () => {
      if (text.length > 3000)
        throw Error("本次回答超过 3000 字，请选取较短文字朗读");
      const asset = await request("/speech/speak", { text });
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.src = url(asset.id);
      target.append(audio);
      try {
        await audio.play();
      } catch {}
    });
  }
  async function saveRecord(result, patientId) {
    const section = result.sections || {};
    const node = dialog(
      "核对并保存到现有病历",
      `<p class="mm-sub">请由医生核对内容后保存。诊断和治疗不自动从模型答复写入。</p><form id="mm-record-form"><label>关联患者<select name="patient_id" required></select></label><div class="mm-inline"><label>医生确认的诊断<textarea name="diagnosis" maxlength="3000"></textarea></label><label>医生确认的治疗意见<textarea name="treatment" maxlength="3000"></textarea></label><label>检查记录<textarea name="examinations" maxlength="3000">${e(section["检查"] || "")}</textarea></label><label>已有用药记录<textarea name="medications" maxlength="3000">${e(section["用药"] || "")}</textarea></label></div><label>经治医生<input name="doctor" maxlength="50" required></label><button class="mm-btn primary">确认保存病历</button><div class="mm-status" role="status"></div></form>`,
    );
    const form = $("form", node),
      output = $(".mm-status", node);
    try {
      await patients($("select", form));
      if (patientId) $("select", form).value = patientId;
      const user = await api("/api/auth/me");
      form.elements.doctor.value = user.name || user.username;
    } catch (err) {
      status(output, err.message, true);
    }
    form.onsubmit = (event) => {
      event.preventDefault();
      busy($("button", form), output, async () => {
        const data = Object.fromEntries(new FormData(form));
        if (!data.patient_id) throw Error("请选择患者");
        data.patient_id = Number(data.patient_id);
        const record = await api("/api/records", {
          method: "POST",
          body: JSON.stringify(data),
        });
        form.innerHTML = `<p>病历已保存，编号 ${e(record.record_id)}。</p><a class="mm-btn" href="./record.html">打开病历管理</a>`;
      });
    };
  }
  async function stream(payload, onEvent) {
    const response = await fetch("/api/mm/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      let b = await response.json();
      throw Error(
        typeof b.detail === "string" ? b.detail : b.message || "无法开始咨询",
      );
    }
    const reader = response.body.getReader(),
      decoder = new TextDecoder();
    let buffer = "",
      finished = false;
    // 网络块并不等于事件；保留未完整的 UTF-8 文本和 SSE 帧。
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      buffer = buffer.replace(/\r\n/g, "\n");
      let end;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        const data = frame
          .split("\n")
          .filter((l) => l.startsWith("data:"))
          .map((l) => l.slice(5).trimStart())
          .join("\n");
        if (!data) continue;
        const item = JSON.parse(data);
        if (item.type === "error") throw Error(item.message);
        if (item.type === "result") finished = true;
        onEvent(item);
      }
      if (done) break;
    }
    if (!finished) throw Error("连接中断，本次未获得完整答复，请重试");
  }
  function chat(target, context) {
    target.innerHTML = `<div class="mm-actions"><select class="mm-history" aria-label="历史对话"><option value="">新对话</option></select><button type="button" class="mm-btn mm-new">新对话</button></div><div class="mm-thread" aria-live="polite"><div class="mm-empty">先准备资料，再开始交流。<br>回答会保留在当前账号的对话记录里。</div></div><div class="mm-trace"></div><form class="mm-chat-form"><label>继续交流<textarea name="message" maxlength="6000" required placeholder="输入问题，也可以补充说明…"></textarea></label><button class="mm-btn primary">发送问题</button><div class="mm-status" role="status"></div></form>`;
    let sessionId = null,
      pending = false;
    const thread = $(".mm-thread", target),
      trace = $(".mm-trace", target),
      history = $(".mm-history", target),
      form = $("form", target),
      output = $(".mm-status", target);
    function bubble(text, user = false) {
      $(".mm-empty", thread)?.remove();
      const div = document.createElement("div");
      div.className = "mm-bubble" + (user ? " user" : "");
      const label = document.createElement("strong");
      label.textContent = user ? "你" : "医疗助手";
      div.append(label, document.createTextNode(text));
      thread.append(div);
      thread.scrollTop = thread.scrollHeight;
      return div;
    }
    function answer(result) {
      const box = bubble(result.answer);
      if (result.risk_level) {
        const line = document.createElement("p");
        line.textContent = `${result.risk_level} · ${result.department || ""} ${result.priority || ""}`;
        box.append(line);
      }
      if (result.summary) {
        const p = document.createElement("p");
        p.textContent = "草稿摘要：" + result.summary;
        box.append(p);
      }
      if (result.sections) {
        Object.entries(result.sections).forEach(([k, v]) => {
          const p = document.createElement("p");
          p.textContent = k + "：" + (v || "未提供");
          box.append(p);
        });
      }
      if (result.follow_up_questions?.length) {
        const p = document.createElement("p");
        p.textContent = "可补充：" + result.follow_up_questions.join("；");
        box.append(p);
      }
      sources(result.references || [], box);
      const actions = document.createElement("div");
      actions.className = "mm-answer-actions";
      const read = document.createElement("button");
      read.className = "mm-btn";
      read.textContent = "朗读回答";
      read.onclick = () => speak(result.answer, box, read);
      actions.append(read);
      if (result.draft_only) {
        const save = document.createElement("button");
        save.className = "mm-btn";
        save.textContent = "核对并保存病历";
        save.onclick = () => saveRecord(result, result.patient_id);
        actions.append(save);
      }
      box.append(actions);
      thread.scrollTop = thread.scrollHeight;
    }
    async function refresh() {
      try {
        const c = context(),
          rows = await request("/sessions");
        // 历史按能力、患者与报告过滤；版本(revision)不一致也允许查看，
        // 续聊时后端会校验完整 scope，旧版本会提示开始新对话。
        const filtered = rows.filter(
          (r) =>
            r.scope[0] === c.mode &&
            r.scope[1] === (c.patient_id || null) &&
            r.scope[2] === (c.report_id || null),
        );
        history.innerHTML =
          '<option value="">新对话</option>' +
          filtered
            .map((s) => `<option value="${e(s.id)}">${e(s.title)}</option>`)
            .join("");
        history.value = sessionId || "";
        history.onchange = () => {
          const s = filtered.find((s) => s.id === history.value);
          sessionId = s?.id || null;
          thread.replaceChildren();
          trace.replaceChildren();
          s?.messages.forEach((m) =>
            m.result ? answer(m.result) : bubble(m.content, m.role === "user"),
          );
        };
      } catch (err) {
        status(output, err.message, true);
      }
    }
    function reset() {
      if (pending) return;
      sessionId = null;
      thread.replaceChildren();
      trace.replaceChildren();
      refresh();
    }
    $(".mm-new", target).onclick = reset;
    form.onsubmit = (event) => {
      event.preventDefault();
      send(form.elements.message.value);
    };
    async function send(message) {
      if (pending) return;
      const data = context();
      if (data.disabled) {
        status(output, data.disabled, true);
        return;
      }
      if (!message.trim()) {
        status(output, "请填写问题", true);
        return;
      }
      pending = true;
      // 当前回答固定关联本次患者与能力，防止请求中途切换造成误关联。
      document
        .querySelectorAll("#mm-patient, #mm-mode")
        .forEach((node) => (node.disabled = true));
      history.disabled = true;
      $(".mm-new", target).disabled = true;
      trace.replaceChildren();
      bubble(message, true);
      const button = $("button", form);
      await busy(button, output, async () => {
        await stream(
          {
            ...data,
            revision: undefined,
            disabled: undefined,
            message,
            session_id: sessionId,
          },
          (event) => {
            if (event.type === "progress") {
              const p = document.createElement("div");
              p.textContent = event.message;
              trace.append(p);
            }
            if (event.type === "result") {
              sessionId = event.data.session_id;
              answer(event.data);
            }
          },
        );
        form.elements.message.value = "";
      });
      pending = false;
      document
        .querySelectorAll("#mm-patient, #mm-mode")
        .forEach((node) => (node.disabled = false));
      history.disabled = false;
      $(".mm-new", target).disabled = false;
      refresh();
    }
    refresh();
    return { send, reset, refresh, isPending: () => pending };
  }
  async function config(roles, target) {
    try {
      const info = await request("/info");
      target.textContent =
        roles
          .map(
            (r) =>
              `${info[r].configured ? "已配置" : "未配置"} · ${info[r].model}`,
          )
          .join(" / ") + "（调用结果以实际响应为准）";
    } catch (err) {
      target.textContent = err.message;
    }
  }
  return {
    $,
    e,
    url,
    status,
    request,
    busy,
    upload,
    dialog,
    image,
    previews,
    sources,
    patients,
    speak,
    chat,
    config,
  };
})();
