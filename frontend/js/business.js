/* Hospital business workspace: accessible div dialogs, forms, lists and actions. */
window.BusinessWorkspace = (() => {
  const $ = selector => document.querySelector(selector), E = escapeHtml;
  const el = (tag, cls = "", text) => { const n = document.createElement(tag); n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const field = (key, label, type = "text", options = {}) => ({ key, label, type, ...options });
  const gender = ["未说明", "男", "女"];
  const departmentFallback = ["全科医学科", "心内科", "呼吸内科", "消化内科", "内科", "外科", "儿科", "急诊科"];
  const patient = field("patient_id", "患者", "patient", { required: true });
  const admissionPatient = field("patient_id", "患者", "patient", { required: true, excludeStatus: ["住院中", "已出院"] });
  const doctor = field("doctor", "接诊医生", "doctor");
  const areas = (key, label, required = false) => field(key, label, "textarea", { required, max: 3000 });
  const configs = {
    patients: { title: "患者管理", subtitle: "从一份清晰的档案，开始每一次诊疗。", unit: "患者", endpoint: "/api/patients", id: "id", serverPaged: true,
      columns: [["id", "档案编号"], ["name", "患者姓名"], ["gender", "性别"], ["age", "年龄"], ["department", "科室"], ["status", "状态"]],
      fields: [field("name", "姓名", "text", { required: true, max: 50 }), field("gender", "性别", "select", { options: gender }), field("age", "年龄", "number", { required: true, min: 0, max: 150 }), field("department", "科室", "department", { value: "待分诊" })], remove: true },
    staff: { title: "医护人员", subtitle: "管理团队资料，让诊疗协作更有序。", unit: "医护", endpoint: "/api/staff", id: "id", serverPaged: true,
      columns: [["id", "编号"], ["name", "姓名"], ["department", "科室"], ["type", "类型"], ["title", "职称"], ["patients_seen", "接诊量"]],
      fields: [field("name", "姓名", "text", { required: true, max: 50 }), field("gender", "性别", "select", { options: gender }), field("department", "科室", "department", { required: true, value: "全科医学科" }), field("type", "人员类型", "select", { options: ["医生", "护士"] }), field("title", "职称", "text", { value: "医师", max: 50 }), field("level", "级别", "select", { options: ["初级", "中级", "高级"] }), field("role", "岗位", "text", { value: "医生", max: 50 })], remove: true },
    registration: { title: "挂号分诊", subtitle: "选择患者与科室，安排有序候诊。", unit: "挂号", endpoint: "/api/registrations", id: "reg_id", serverPaged: true,
      columns: [["reg_id", "挂号编号"], ["queue_number", "队号"], ["patient_name", "患者"], ["department", "科室"], ["priority", "优先级"], ["status", "状态"], ["reg_date", "日期"]],
      fields: [patient, field("department", "就诊科室", "department", { required: true }), field("priority", "优先级", "select", { options: ["普通", "优先", "急诊"] }), field("symptoms", "主要症状", "textarea", { max: 500 })], editKeys: ["priority", "symptoms"] },
    records: { title: "病历管理", subtitle: "记录诊疗过程，让每次就诊都有据可循。", unit: "病历", endpoint: "/api/records", id: "record_id", serverPaged: true,
      columns: [["record_id", "病历编号"], ["patient_name", "患者"], ["diagnosis", "诊断"], ["doctor", "医生"], ["visit_date", "就诊日期"]],
      fields: [field("patient_id", "患者", "patient", { required: true, status: "就诊中" }), doctor, areas("diagnosis", "诊断 / 主诉", true), areas("examinations", "检查结果"), areas("medications", "用药记录"), areas("treatment", "治疗与随访")], editKeys: ["doctor", "diagnosis", "examinations", "medications", "treatment"] },
    orders: { title: "医嘱管理", subtitle: "清晰开立、人工复核，跟进每一条医嘱。", unit: "医嘱", endpoint: "/api/orders", id: "order_id", serverPaged: true,
      columns: [["order_id", "医嘱编号"], ["patient_name", "患者"], ["order_type", "类型"], ["content", "医嘱内容"], ["doctor", "医生"], ["status", "状态"]],
      fields: [field("patient_id", "患者", "patient", { required: true, status: "已接诊" }), field("order_type", "医嘱类型", "select", { options: ["用药", "检查", "治疗", "护理"] }), doctor, areas("content", "医嘱内容", true)], editKeys: ["order_type", "doctor", "content"] },
    wards: { title: "病区床位", subtitle: "查看床位使用情况，办理入住与出院。", unit: "病区", endpoint: "/api/wards", id: "ward_id",
      fields: [field("name", "病区名称", "text", { required: true, max: 50 }), field("department", "所属科室", "text", { required: true, max: 50 }), field("capacity", "床位数", "number", { required: true, min: 1, max: 500, value: 10 })], remove: true },
    users: { title: "用户管理", subtitle: "维护系统账号与岗位资料。", unit: "账号", endpoint: "/api/system/users", id: "user_id",
      columns: [["user_id", "编号"], ["username", "账号"], ["name", "姓名"], ["role", "角色"]],
      fields: [field("username", "账号", "text", { required: true, max: 50, pattern: "[a-zA-Z0-9_.-]+" }), field("name", "姓名", "text", { required: true, max: 50 }), field("role", "角色", "select", { options: [["doctor", "医生"], ["nurse", "护士"], ["admin", "管理员"], ["user", "普通用户"]] }), field("password", "密码", "password", { required: true, minLength: 6, max: 100 })], editKeys: ["name", "role", "password"], remove: true },
  };
  configs.queue = { ...configs.registration, title: "排队叫号", subtitle: "关注当前候诊，按优先级有序接诊。" };
  const titles = { dashboard: ["医疗工作台", "一览业务动态，开始今天的诊疗工作。"], statistics: ["统计分析", "从患者、科室与医嘱状态，了解当前业务。"], monitor: ["系统监控", "查看服务状态与关键业务操作记录。"], system: ["系统设置", "查看可用模块，快速进入业务。"], patient_detail: ["患者详情", "查看档案与关联诊疗记录。"] };
  const labels = { phone: "联系电话", id_card: "身份证号", id: "编号", name: "姓名", patient_id: "患者编号", patient_name: "患者", gender: "性别", age: "年龄", department: "科室", status: "状态", role: "角色", username: "账号", type: "类型", title: "职称", level: "级别", patients_seen: "接诊量", reg_id: "挂号编号", queue_number: "队号", symptoms: "主要症状", priority: "优先级", reg_date: "挂号日期", record_id: "病历编号", diagnosis: "诊断", medications: "用药", examinations: "检查", treatment: "治疗", doctor: "医生", visit_date: "就诊日期", order_id: "医嘱编号", order_type: "类型", content: "医嘱内容", extra: "补充信息", ward_id: "病区编号", capacity: "总床位", available: "空闲", occupied: "已用", user_id: "账号编号", created_at: "时间", operator: "操作人", action: "操作", bed_no: "床号", patients: "患者档案", staff: "医护人员", registrations: "累计挂号", records: "病历记录", orders: "医嘱总数", wards: "病区数量", pending_queue: "待叫号", pending_orders: "待审核医嘱" };
  const roles = { user: "普通用户", admin: "管理员", doctor: "医生", nurse: "护士" };
  let key, cfg, rows = [], total = 0, pageNumber = 1, activeModal, loading = false, loadWarnings = [];
  const listPreferences = {};
  const registrationSignal = "hospital.registration.updated";
  let queueTimer, queueRefreshPending = false, queueFresh = false;
  let statisticsTimer, statisticsRefreshPending = false;
  const splitFilterKeys = ["patients", "staff", "registration", "queue", "records", "orders"];
  let statusOptions = [], departmentOptions = [...departmentFallback], filterOptionsLoaded = false;
  const pageLink = name => (location.pathname.includes("/pages/") ? "./" : "pages/") + name + ".html";
  const statusTag = value => tag(value, /取消|驳回|急诊/.test(value) ? "red" : /待|优先/.test(value) ? "orange" : "green");
  function button(text, handler, cls = "btn btn-secondary") {
    const b = el("button", cls, text); b.type = "button";
    b.addEventListener("click", () => Promise.resolve().then(handler).catch(showError)); return b;
  }
  function setStatus(message, error = false) {
    const target = $("#business-status"); target.textContent = message; target.className = "business-status" + (error ? " is-error" : "");
  }
  function requery() {
    pageNumber = 1;
    if (cfg?.serverPaged) refresh(); else draw();
  }
  function shell() {
    document.body.classList.add("business-page");
    const [title, subtitle] = cfg ? [cfg.title, cfg.subtitle] : titles[key];
    $(".content").innerHTML = `<section class="page-header"><div><p class="eyebrow">仁心医院 / 业务工作空间</p><h1>${E(title)}</h1><p class="page-intro">${E(subtitle)}</p></div><div id="page-actions" class="action-group"></div></section><div id="business-status" class="business-status" role="status" aria-live="polite">正在读取数据…</div><div id="business-body"></div>`;
    $("#page-actions").append(button("↻ 刷新", refresh));
    if (cfg) $("#page-actions").append(button("＋ 新增" + cfg.unit, () => edit(), "btn btn-primary"));
    if (key === "queue") { const call = button("叫下一位", callNext, "btn btn-success"); call.id = "queue-call"; call.disabled = true; $("#page-actions").append(call); }
    if (cfg) {
      const filterMarkup = splitFilterKeys.includes(key)
        ? `<label class="sr-only" for="business-status-filter">状态</label><select id="business-status-filter"><option value="">全部状态</option></select><label class="sr-only" for="business-department">科室</label><select id="business-department"><option value="">全部科室</option></select>`
        : `<label class="sr-only" for="business-filter">${key === "users" ? "角色" : key === "wards" ? "科室" : "状态或科室"}</label><select id="business-filter"><option value="">${key === "users" ? "全部角色" : key === "wards" ? "全部科室" : "全部状态 / 科室"}</option></select>`;
      $("#business-body").innerHTML = `<div id="business-metrics" class="metric-grid"></div><section class="panel registry-panel"><div class="panel-title"><div><h2>${key === "wards" ? "床位总览" : "全部记录"}</h2><p class="muted" id="result-count"></p></div></div><form id="filters" class="toolbar"><div class="search-box"><label class="sr-only" for="business-search">搜索记录</label><input id="business-search" placeholder="搜索姓名、编号或关键词" autocomplete="off"></div>${filterMarkup}<button class="btn btn-secondary" type="submit">查询</button><button class="btn btn-quiet" type="reset">重置</button></form><div id="business-list"></div><div id="pagination" class="pagination"></div></section>`;
      $("#filters").addEventListener("submit", event => { event.preventDefault(); requery(); });
      $("#filters").addEventListener("reset", () => { setTimeout(requery, 0); });
      if (splitFilterKeys.includes(key)) {
        $("#business-status-filter").addEventListener("change", requery);
        $("#business-department").addEventListener("change", requery);
      } else {
        $("#business-filter").addEventListener("change", requery);
      }
      if (key === "queue") {
        const note=el("div","queue-notice"); note.id="queue-notice"; note.setAttribute("role","status"); note.hidden=true; $("#filters").after(note);
        $(".panel-title h2").textContent="候诊队列";
        $(".page-intro").textContent="每 15 秒更新，切回本页立即同步。按科室和优先级叫号，历史挂号可单独查看。";
      }
    }
  }
  function metric(title, value, note, detailKey) {
    const article = el("article", "metric-card" + (detailKey ? " metric-clickable" : ""));
    article.append(el("span", "metric-label", title), el("strong", "metric-value", String(value ?? 0)), el("span", "metric-note", note));
    if (detailKey) {
      // 统计区域可点击：弹出该指标的明细（分布 + 样例记录）。
      article.tabIndex = 0; article.setAttribute("role", "button");
      article.setAttribute("aria-label", title + "，点击查看明细");
      const open = () => metricDetail(key, title, detailKey);
      article.addEventListener("click", open);
      article.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    }
    return article;
  }
  function metrics(summary) {
    const target = $("#business-metrics"); target.replaceChildren();
    // 指标卡对应的统计明细模块（/api/statistics/detail/{module}），空值表示该卡不可点击。
    const detailModule = { patients: "patients", staff: "staff", registration: "registration", queue: "registration", records: "records", orders: "orders", wards: "wards", users: "users" }[key];
    if (key === "wards") {
      detailModule && [["病区数量", rows.length], ["总床位", rows.reduce((n,r) => n + r.capacity,0)], ["空闲床位", rows.reduce((n,r) => n + r.available,0)], ["住院人数", rows.reduce((n,r) => n + r.occupied,0)]].forEach(([t,v]) => target.append(metric(t,v,"当前病区数据 · 点击查看明细",detailModule)));
    } else if (cfg?.serverPaged && summary) {
      const cards = {
        patients: [["全部患者", summary.patients], ["涉及科室", summary.departments], ["候诊人数", summary.waiting], ["住院人数", summary.inpatients]],
        staff: [["全部医护", summary.staff], ["涉及科室", summary.departments], ["医生", summary.doctors], ["护士", summary.nurses]],
        registration: [["全部挂号", summary.registrations], ["待叫号", summary.waiting], ["就诊中", summary.visiting], ["已完成", summary.completed]],
        queue: [["全部挂号", summary.registrations], ["待叫号", summary.waiting], ["就诊中", summary.visiting], ["已完成", summary.completed]],
        records: [["全部病历", summary.records], ["涉及患者", summary.patients], ["接诊医生", summary.doctors], ["已填写诊断", summary.diagnosed]],
        orders: [["全部医嘱", summary.orders], ["待审核", summary.pending_review], ["待执行", summary.pending_exec], ["已执行", summary.executed]],
      };
      (cards[key] || []).forEach(([title, value]) => target.append(metric(title, value, "按全部档案统计 · 点击查看明细", detailModule)));
    } else {
      target.append(metric("全部" + cfg.unit, rows.length, "当前已登记记录", detailModule));
      const count = (field, value) => rows.filter(r => r[field] === value).length;
      const unique = field => new Set(rows.map(r => r[field]).filter(Boolean)).size;
      const summaries = {
        patients: [["涉及科室", unique("department")], ["候诊人数", count("status", "候诊中")], ["住院人数", count("status", "住院中")]],
        staff: [["涉及科室", unique("department")], ["医生", count("type", "医生")], ["护士", count("type", "护士")]],
        users: [["管理员", count("role", "admin")], ["医生账号", count("role", "doctor")], ["护士账号", count("role", "nurse")]],
        records: [["涉及患者", unique("patient_id")], ["接诊医生", unique("doctor")], ["已填写诊断", rows.filter(r => r.diagnosis?.trim()).length]],
        orders: [["待审核", count("status", "待审核")], ["待执行", count("status", "已审核")], ["已执行", count("status", "已执行")]],
        registration: [["待叫号", count("status", "待叫号")], ["就诊中", count("status", "就诊中")], ["已完成", count("status", "已完成")]],
      };
      (summaries[key === "queue" ? "registration" : key]).forEach(([title, value]) => target.append(metric(title, value, "按当前资料统计 · 点击查看明细", detailModule)));
    }
  }
  async function metricDetail(pageKey, title, module) {
    // 点击指标卡：读取该模块的统计明细并弹窗展示分布与样例记录。
    const m = modal(title + " · 统计明细");
    m.body.append(el("p","muted","正在读取统计明细…"));
    m.footer.append(button("关闭",m.close));
    m.lock(true);
    try {
      const data = await api("/api/statistics/detail/" + module, { cache: "no-store" });
      if (activeModal !== m) return;
      const detail = data.metrics?.[title];
      m.body.replaceChildren();
      if (!detail) {
        m.body.append(el("p","empty","暂无该指标的明细数据。"));
      } else {
        const head = el("div","stat-row"); head.append(el("span","","当前数量"), el("strong","",String(detail.value ?? 0)));
        m.body.append(head);
        m.body.append(el("h3","detail-heading","分布"));
        bars(m.body, Array.isArray(detail.distribution) ? detail.distribution : []);
        m.body.append(el("h3","detail-heading","样例记录（最多 10 条）"));
        const cols = detailSampleColumns(module, title);
        if (cols && Array.isArray(detail.samples) && detail.samples.length) table(m.body, cols, detail.samples);
        else m.body.append(el("p","empty","暂无相关记录。"));
      }
    } catch(error) {
      if (activeModal !== m) return;
      m.error.textContent = "统计明细加载失败：" + error.message; m.error.hidden = false;
    }
    finally { if (activeModal === m) m.lock(false); }
  }
  function detailSampleColumns(module, title) {
    // 与后端 detail 接口各指标的样例列保持一致。
    const cols = {
      patients: { "全部患者": [["id","编号"],["name","姓名"],["gender","性别"],["age","年龄"],["department","科室"],["status","状态"]], "涉及科室": [["id","编号"],["name","姓名"],["department","科室"],["status","状态"]], "候诊人数": [["id","编号"],["name","姓名"],["department","科室"],["status","状态"]], "住院人数": [["id","编号"],["name","姓名"],["department","科室"],["status","状态"]] },
      staff: { "全部医护": [["id","编号"],["name","姓名"],["department","科室"],["type","类型"],["title","职称"]], "涉及科室": [["id","编号"],["name","姓名"],["department","科室"],["type","类型"]], "医生": [["id","编号"],["name","姓名"],["department","科室"],["title","职称"]], "护士": [["id","编号"],["name","姓名"],["department","科室"],["title","职称"]] },
      registration: { "全部挂号": [["reg_id","挂号编号"],["queue_number","队号"],["patient_name","患者"],["department","科室"],["status","状态"],["reg_date","日期"]], "待叫号": [["reg_id","挂号编号"],["queue_number","队号"],["patient_name","患者"],["department","科室"],["priority","优先级"]], "就诊中": [["reg_id","挂号编号"],["patient_name","患者"],["department","科室"],["reg_date","日期"]], "已完成": [["reg_id","挂号编号"],["patient_name","患者"],["department","科室"],["reg_date","日期"]] },
      records: { "全部病历": [["record_id","病历编号"],["patient_name","患者"],["diagnosis","诊断"],["doctor","医生"],["visit_date","就诊日期"]], "涉及患者": [["record_id","病历编号"],["patient_name","患者"],["diagnosis","诊断"],["visit_date","就诊日期"]], "接诊医生": [["record_id","病历编号"],["patient_name","患者"],["doctor","医生"],["visit_date","就诊日期"]], "已填写诊断": [["record_id","病历编号"],["patient_name","患者"],["diagnosis","诊断"],["doctor","医生"]] },
      orders: { "全部医嘱": [["order_id","医嘱编号"],["patient_name","患者"],["order_type","类型"],["content","医嘱内容"],["doctor","医生"],["status","状态"]], "待审核": [["order_id","医嘱编号"],["patient_name","患者"],["content","医嘱内容"],["doctor","医生"]], "待执行": [["order_id","医嘱编号"],["patient_name","患者"],["content","医嘱内容"],["doctor","医生"]], "已执行": [["order_id","医嘱编号"],["patient_name","患者"],["content","医嘱内容"],["doctor","医生"]] },
      wards: { "病区数量": [["ward_id","病区编号"],["name","病区"],["department","科室"],["capacity","总床位"],["occupied","已用"],["available","空闲"]], "总床位": [["bed_no","床号"],["ward","病区"],["department","科室"],["patient_name","患者"]], "空闲床位": [["bed_no","床号"],["ward","病区"],["department","科室"]], "住院人数": [["bed_no","床号"],["ward","病区"],["patient_name","患者"]] },
      users: { "全部账号": [["user_id","编号"],["username","账号"],["name","姓名"],["role","角色"]], "管理员": [["user_id","编号"],["username","账号"],["name","姓名"]], "医生账号": [["user_id","编号"],["username","账号"],["name","姓名"]], "护士账号": [["user_id","编号"],["username","账号"],["name","姓名"]] },
    };
    return (cols[module] || {})[title];
  }
  async function refresh() {
    if (loading) { if(key === "queue") queueRefreshPending=true; if(key === "statistics") statisticsRefreshPending=true; return; }
    loading = true; loadWarnings = []; document.body.dataset.loading = "true"; setStatus("正在读取最新数据…");
    try {
      if (cfg) {
        if (cfg.serverPaged) await refreshServer();
        else {
          const incoming = await api(cfg.endpoint, key === "queue" ? {cache:"no-store"} : {});
          if(key === "queue") {
            if(incoming.some(r => r.status === "待叫号" && !rows.some(old => old.reg_id === r.reg_id))) pageNumber=1;
            queueFresh = true;
            const rank = {"待叫号":0,"就诊中":1};
            incoming.sort((a,b)=>(rank[a.status] ?? 2)-(rank[b.status] ?? 2));
          }
          rows = incoming; metrics();
          populateFilters(); draw();
        }
      } else await overview();
      setStatus(loadWarnings.length ? "部分信息暂不可用：" + loadWarnings.join("；") + "。可点击刷新重试。" : "数据已更新 · " + new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }), loadWarnings.length > 0);
    } catch(error) { setStatus("数据加载失败：" + error.message + "。请点击刷新重试。", true); if(key === "queue") {queueFresh=false;$("#queue-call").disabled=true;} }
    finally { loading = false; document.body.dataset.loading = "false"; if(key === "queue" && queueRefreshPending && !activeModal && !document.hidden) {queueRefreshPending=false;queueMicrotask(refresh);} if(key === "statistics" && statisticsRefreshPending && !document.hidden) {statisticsRefreshPending=false;queueMicrotask(refresh);} }
  }
  async function refreshServer() {
    const params = new URLSearchParams();
    const keyword = ($("#business-search")?.value || "").trim();
    if (keyword) params.set("keyword", keyword);
    const send = { staff: ["department"], records: [], orders: ["status"] }[key] || ["department", "status"];
    if (send.includes("status")) {
      const status = $("#business-status-filter")?.value || "";
      if (status) params.set("status", status);
    }
    if (send.includes("department")) {
      const department = $("#business-department")?.value || "";
      if (department) params.set("department", department);
    }
    params.set("page", String(pageNumber));
    params.set("page_size", "10");
    const data = await api(cfg.endpoint + "?" + params.toString(), { cache: "no-store" });
    rows = data.items; total = data.total;
    if (key === "queue") { queueFresh = true; const call = $("#queue-call"); if (call) call.disabled = !(data.summary?.waiting > 0); }
    metrics(data.summary);
    populateFilters(); draw(data.pages);
  }
  function populateFilters() {
    if (splitFilterKeys.includes(key)) {
      const status = $("#business-status-filter"), department = $("#business-department");
      const prevStatus = status.value, prevDepartment = department.value;
      status.replaceChildren(new Option("全部状态", ""));
      statusOptions.forEach(v => status.add(new Option(v, v)));
      department.replaceChildren(new Option("全部科室", ""));
      departmentOptions.forEach(v => department.add(new Option(v, v)));
      status.value = [...status.options].some(o => o.value === prevStatus) ? prevStatus : "";
      department.value = [...department.options].some(o => o.value === prevDepartment) ? prevDepartment : "";
    } else {
      const filter = $("#business-filter"), previous = filter.value;
      filter.replaceChildren(new Option(key === "users" ? "全部角色" : key === "wards" ? "全部科室" : "全部状态 / 科室", ""));
      if (key === "users") Object.entries(roles).forEach(([value,label]) => filter.add(new Option(label,value)));
      else [...new Set(rows.flatMap(r => [r.status, r.department]).filter(Boolean))].forEach(v => filter.add(new Option(v,v)));
      filter.value = [...filter.options].some(o => o.value === previous) ? previous : "";
    }
  }
  function draw(serverPages) {
    if (cfg?.serverPaged) {
      const pages = Math.max(1, serverPages || 1); pageNumber = Math.min(pageNumber, pages);
      $("#result-count").textContent = `共 ${total} 条`;
      const target = $("#business-list"); target.replaceChildren();
      if (!rows.length) target.append(el("div","empty","没有匹配的记录。可以调整筛选条件，或新增" + cfg.unit + "。"));
      else table(target, cfg.columns, rows, row => actions(row));
      Pagination.render($("#pagination"), { page: pageNumber, pages, total, pageSize: 10, onChange: (p) => { pageNumber = p; refresh(); } });
      return;
    }
    const query = $("#business-search").value.trim().toLowerCase();
    const statusFilter = splitFilterKeys.includes(key) ? $("#business-status-filter").value : "";
    const departmentFilter = splitFilterKeys.includes(key) ? $("#business-department").value : "";
    const roleFilter = key === "users" ? $("#business-filter").value : "";
    const legacyFilter = !splitFilterKeys.includes(key) && key !== "users" ? $("#business-filter").value : "";
    const visible = rows.filter(r => (!statusFilter || r.status === statusFilter) && (!departmentFilter || r.department === departmentFilter) && (!roleFilter || r.role === roleFilter) && (!legacyFilter || r.status === legacyFilter || r.department === legacyFilter) && (!query || Object.entries(r).some(([k,v]) => k !== "beds" && String(k === "role" ? (roles[v] || v) + " " + v : v ?? "").toLowerCase().includes(query))));
    if(key === "queue") {
      const pending=rows.filter(r=>r.status==="待叫号");
      const hidden=pending.filter(r=>!visible.includes(r)).length;
      const notice=$("#queue-notice");notice.replaceChildren();notice.hidden=!hidden;
      if(hidden) {notice.append(el("span","",`还有 ${hidden} 位待叫号患者未显示，当前搜索或筛选条件可能隐藏了新挂号。`),button("显示全部候诊",()=>{$("#business-search").value="";$("#business-status-filter").value="";$("#business-department").value="";pageNumber=1;draw();},"btn btn-secondary"));}
      $("#queue-call").disabled=!queueFresh || !pending.some(r=>!departmentFilter || r.department===departmentFilter);
    }
    const pages = Math.max(1, Math.ceil(visible.length / 10)); pageNumber = Math.min(pageNumber,pages);
    const slice = visible.slice((pageNumber-1)*10,pageNumber*10);
    $("#result-count").textContent = `共 ${rows.length} 条，符合条件 ${visible.length} 条`;
    const target = $("#business-list"); target.replaceChildren();
    if (!slice.length) target.append(el("div","empty",key === "queue" ? "当前条件下没有候诊记录。可以重置筛选、查看全部挂号，或等待新挂号自动同步。" : "没有匹配的记录。可以调整筛选条件，或新增" + cfg.unit + "。"));
    else if (key === "wards") wardCards(target,slice);
    else table(target, cfg.columns, slice, row => actions(row));
    const pager = $("#pagination"); pager.replaceChildren(el("span","muted",`第 ${pageNumber} / ${pages} 页 · 每页 10 条`));
    const previous = button("上一页", () => { pageNumber--; draw(); }), next = button("下一页", () => { pageNumber++; draw(); });
    previous.disabled = pageNumber <= 1; next.disabled = pageNumber >= pages; pager.append(previous,next);
  }
  function table(target, columns, items, actionFactory) {
    if (!items.length) { target.append(el("div","empty","暂无记录")); return; }
    const wrap = el("div","table-scroll"), t = el("table"), head = el("thead"), hr = el("tr");
    columns.forEach(([,label]) => hr.append(el("th","",label)));
    if (actionFactory) hr.append(el("th","actions-heading","操作"));
    head.append(hr); t.append(head);
    const body = el("tbody");
    for (const item of items) {
      const tr = el("tr"); tr.dataset.id = item[cfg?.id] ?? "";
      for (const [name] of columns) {
        const td = el("td"); const val = name === "role" ? roles[item[name]] || item[name] : item[name];
        if (["status","priority"].includes(name)) td.innerHTML = statusTag(val || "—");
        else { const span = el("span","cell-text",String(val ?? "—")); span.title = String(val ?? ""); td.append(span); }
        tr.append(td);
      }
      if (actionFactory) { const td = el("td","row-actions"); td.append(actionFactory(item)); tr.append(td); }
      body.append(tr);
    }
    t.append(body); wrap.append(t); target.append(wrap);
  }
  function actions(row) {
    const wrap = el("div","action-group");
    wrap.append(button("详情", () => details(row), "row-button"));
    const canEdit = !["orders","registration","queue"].includes(key) || (key === "orders" ? row.status === "待审核" : ["待叫号","就诊中"].includes(row.status));
    if (canEdit) wrap.append(button("编辑", () => edit(row), "row-button"));
    if (cfg.remove) wrap.append(button("删除", () => confirmAction("删除" + cfg.unit, "确认删除“" + (row.name || row.username) + "”？删除后无法在列表恢复，关联业务记录将阻止删除。", () => api(cfg.endpoint + "/" + encodeURIComponent(row[cfg.id]), {method:"DELETE"})), "row-button danger"));
    if (["registration","queue"].includes(key)) {
      if (row.status === "就诊中") wrap.append(button("完成", () => transition(row,"已完成"), "row-button"));
      if (["待叫号","就诊中"].includes(row.status)) wrap.append(button("取消", () => transition(row,"已取消"),"row-button danger"));
    }
    if (key === "orders") {
      if (row.status === "待审核") { const a = el("a","row-button","AI 审核"); a.href = pageLink("ai_order_review") + "?order_id=" + encodeURIComponent(row.order_id); wrap.append(a); }
      if (row.status === "已审核") wrap.append(button("执行", () => confirmAction("执行医嘱","确认已核对患者与医嘱内容，执行这条医嘱？",() => api("/api/orders/"+row.order_id+"/execute",{method:"POST"})),"row-button"));
      if (["待审核","已审核","已驳回"].includes(row.status)) wrap.append(button("取消", () => confirmAction("取消医嘱","取消后保留医嘱记录，不能继续执行。",() => api("/api/orders/"+row.order_id+"/cancel",{method:"POST"})),"row-button danger"));
    }
    return wrap;
  }
  function transition(row,status) {
    return confirmAction(status === "已完成" ? "完成接诊" : "取消挂号", `确认将 ${row.patient_name} 的本次挂号标记为“${status}”？`, () => api("/api/registrations/"+row.reg_id,{method:"PUT",body:JSON.stringify({status})}));
  }
  function modal(title) {
    if (activeModal) activeModal.close();
    const before = document.activeElement, shell = $(".app-shell");
    const layer = el("div","modal-layer"), dialog = el("div","business-dialog");
    dialog.setAttribute("role","dialog"); dialog.setAttribute("aria-modal","true"); dialog.setAttribute("aria-labelledby","dialog-title");
    dialog.tabIndex = -1;
    const head = el("div","dialog-header"), heading = el("h2","",title); heading.id = "dialog-title";
    const body = el("div","dialog-body"), footer = el("div","dialog-footer"), error = el("div","dialog-error");
    error.setAttribute("role","alert"); error.hidden = true;
    let saving = false;
    const close = () => {
      if (saving) return;
      layer.remove(); shell.inert = false; document.body.classList.remove("modal-open");
      document.removeEventListener("keydown",keyHandler); activeModal = null;
      if (before?.isConnected) before.focus();
      if(key === "queue" && queueRefreshPending) queueMicrotask(syncQueue);
    };
    const x = button("×", close, "dialog-close"); x.setAttribute("aria-label","关闭弹层");
    head.append(heading,x); dialog.append(head,body,error,footer); layer.append(dialog); document.body.append(layer);
    shell.inert = true; document.body.classList.add("modal-open");
    function keyHandler(event) {
      if (event.key === "Escape") { event.preventDefault(); close(); }
      if (event.key === "Tab") {
        const focusable = Array.from(dialog.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]')).filter(n => !n.hidden);
        const first = focusable[0], last = focusable.at(-1);
        if (!first) { event.preventDefault(); dialog.focus(); }
        else if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    }
    document.addEventListener("keydown",keyHandler);
    // The backdrop does not dismiss unsaved form contents.
    const state = { body, footer, close, error, lock(value) {
      saving = value; dialog.setAttribute("aria-busy",String(value));
      dialog.querySelectorAll("button,input,select,textarea").forEach(n => { if(value) { n.dataset.disabledBefore = String(n.disabled); n.disabled=true; } else { n.disabled=n.dataset.disabledBefore==="true"; delete n.dataset.disabledBefore; } });
    }};
    activeModal = state; dialog.focus(); return state;
  }
  async function saveInModal(m, operation) {
    m.lock(true); m.error.hidden = true;
    try { const result = await operation(); m.lock(false); m.close(); notify(typeof result === "string" ? result : "操作已保存"); if(["queue","registration"].includes(key)) {try {localStorage.setItem(registrationSignal,Date.now()+":"+Math.random());} catch {}} await refresh(); }
    catch(error) { m.error.textContent = error.message; m.error.hidden = false; m.lock(false); }
  }
  function confirmAction(title, message, operation) {
    const m = modal(title); m.body.append(el("p","confirm-copy",message));
    m.footer.append(button("返回",m.close),button("确认"+title,() => saveInModal(m,operation),"btn btn-danger"));
  }
  async function formDialog(title, fields, data, operation) {
    const m = modal(title), form = el("form","dialog-form"); form.id = "business-form"; m.body.append(form);
    let patients = [], doctors = [];
    const patientField = fields.find(f => f.type === "patient");
    const doctorField = fields.find(f => f.type === "doctor");
    if (patientField || doctorField) {
      m.lock(true); form.append(el("p","muted","正在载入选项…"));
      try {
        if (patientField) {
          const params = new URLSearchParams({ page: "1", page_size: "100" });
          if (patientField.status) params.set("status", patientField.status);
          patients = (await api("/api/patients?" + params.toString())).items;
          if (patientField.excludeStatus) patients = patients.filter(p => !patientField.excludeStatus.includes(p.status));
        }
        if (doctorField) doctors = await api("/api/staff/doctors");
      }
      catch(error) { m.error.textContent = "选项加载失败："+error.message; m.error.hidden=false; m.lock(false); m.footer.append(button("关闭",m.close)); return; }
      if(activeModal !== m) return; form.replaceChildren(); m.lock(false);
    }
    for (const f of fields) {
      const wrap = el("div","field" + (f.type === "textarea" ? " full" : "")), label = el("label","",f.label + (f.required ? " *" : ""));
      const input = el(f.type === "textarea" ? "textarea" : ["select","patient","department","doctor"].includes(f.type) ? "select" : "input");
      input.name=f.key; input.id="edit-"+f.key; label.htmlFor=input.id; input.required=!!f.required;
      if (input.tagName === "INPUT") input.type=f.type;
      if(f.type === "number") { input.min = f.min ?? 0; input.max=f.max ?? 999999; input.step="1"; }
      else { if(f.max) input.maxLength=f.max; if(f.minLength) input.minLength=f.minLength; }
      if(f.pattern) input.pattern=f.pattern;
      if(f.type === "patient") {
        input.add(new Option(patients.length ? "请选择患者" : "暂无患者，请先建档",""));
        patients.forEach(p => input.add(new Option(p.name+" · #"+p.id+" · "+p.age+"岁",p.id)));
      } else if(f.type === "doctor") {
        input.add(new Option(doctors.length ? "请选择医生" : "暂无医生，请先在医护人员中登记",""));
        doctors.forEach(d => input.add(new Option(d.name + (d.title ? " · " + d.title : ""), d.name)));
      } else if(f.type === "select") (f.options||[]).forEach(o => input.add(new Option(Array.isArray(o)?o[1]:o,Array.isArray(o)?o[0]:o)));
      else if(f.type === "department") departmentOptions.forEach(d => input.add(new Option(d,d)));
      const value = data[f.key] ?? f.value;
      if (["select","department","doctor"].includes(f.type) && value != null && value !== "" && ![...input.options].some(o => o.value === value)) input.add(new Option(value,value));
      input.value = value ?? (["select","department","doctor"].includes(f.type) ? input.options[0]?.value : "");
      if(f.placeholder) input.placeholder=f.placeholder;
      if(f.type === "password") input.autocomplete="new-password";
      wrap.append(label,input); form.append(wrap);
    }
    const submit = el("button","btn btn-primary","保存"); submit.type="submit"; submit.setAttribute("form",form.id);
    m.footer.append(button("取消",m.close),submit);
    form.addEventListener("submit",event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(form));
      for(const f of fields) {
        data[f.key] = data[f.key].trim();
        if(f.required && !data[f.key]) { m.error.textContent="请填写"+f.label; m.error.hidden=false; return; }
        if(f.type === "number" || f.type === "patient") data[f.key] = Number(data[f.key]);
        if(f.type === "password" && !f.required && !data[f.key]) delete data[f.key];
      }
      saveInModal(m,() => operation(data));
    });
    form.querySelector("input,select,textarea")?.focus();
  }
  async function edit(row) {
    let fields = cfg.fields.filter(f => !row || !cfg.editKeys || cfg.editKeys.includes(f.key)).map(f => ({...f}));
    if (["patients", "registration", "queue"].includes(key)) {
      const contract = await api("/api/system/data-contract");
      if(key === "patients") {
        for(const name of contract.patient_contact_fields) fields.push(field(name, name === "phone" ? "联系电话" : "身份证号", "text", {max:30}));
        if(row) row = await api("/api/patients/" + row.id);
      } else fields = fields.map(f => f.key === "symptoms" ? {...f,max:contract.symptoms_max_length,label:`主要症状（最多 ${contract.symptoms_max_length} 字）`} : f);
    }
    if (row && key === "users") fields = fields.map(f => f.key === "password" ? {...f,required:false,label:"新密码（留空保持原密码）"} : f);
    return formDialog((row?"编辑":"新增")+cfg.unit,fields,row || {},data => api(cfg.endpoint+(row?"/"+encodeURIComponent(row[cfg.id]):""),{method:row?"PUT":"POST",body:JSON.stringify(data)}));
  }
  function detailGrid(target, row) {
    const grid = el("dl","detail-grid");
    for(const [name,value] of Object.entries(row)) {
      if(!labels[name] || value === null || typeof value === "object") continue;
      const cell = el("div",["content","diagnosis","symptoms","medications","examinations","treatment"].includes(name)?"full":"");
      cell.append(el("dt","",labels[name]),el("dd","",String(name==="role"?roles[value] || value:value === "" ? "—" : value))); grid.append(cell);
    }
    target.append(grid);
  }
  async function details(row) {
    const m = modal(cfg.unit+"详情"); m.body.append(el("p","muted","正在读取详情…")); m.footer.append(button("关闭",m.close)); m.lock(true);
    try {
      let data = row;
      if(key === "patients") data = await api("/api/patients/"+row.id+"/profile");
      else if(["staff","records","orders"].includes(key)) data = await api(cfg.endpoint+"/"+row[cfg.id]);
      if(activeModal !== m) return;
      m.body.replaceChildren(); detailGrid(m.body,data);
      if(key === "patients") profileSections(m.body,data);
    } catch(error) { m.error.textContent=error.message; m.error.hidden=false; }
    finally { m.lock(false); }
  }
  function profileSections(target,data) {
    for(const [name,title,cols] of [["registrations","挂号记录",[["department","科室"],["symptoms","症状"],["status","状态"]]],["records","就诊病历",[["diagnosis","诊断"],["doctor","医生"],["visit_date","日期"]]],["orders","医嘱记录",[["content","内容"],["status","状态"]]]]) {
      target.append(el("h3","detail-heading",title)); table(target,cols,data[name] || []);
    }
  }
  function wardCards(target,items) {
    const grid = el("div","ward-cards");
    for(const ward of items) {
      const card = el("article","ward-card"), head = el("div","panel-title"), title = el("div");
      title.append(el("p","eyebrow",ward.department),el("h3","",ward.name)); head.append(title,el("span","tag green","空闲 "+ward.available+" / "+ward.capacity)); card.append(head);
      const tools = actions(ward); card.append(tools);
      const beds = el("div","bed-grid");
      (ward.beds || []).forEach(bed => {
        const occupied = bed.status === "occupied";
        const b = button("",() => occupied ? confirmAction("办理出院",`确认 ${bed.patient_name} 从 ${bed.bed_no} 床办理出院？`,() => api("/api/wards/"+ward.ward_id+"/release",{method:"POST",body:JSON.stringify({patient_id:bed.patient_id})})) : formDialog("安排入住 · "+bed.bed_no,[admissionPatient],{},data => api("/api/wards/"+ward.ward_id+"/occupy",{method:"POST",body:JSON.stringify({...data,bed_no:bed.bed_no})})), "bed "+bed.status);
        b.append(el("span","bed-icon","▱"),el("strong","",bed.bed_no),el("span","",occupied?bed.patient_name:"空闲 · 安排入住"));
        b.setAttribute("aria-label",bed.bed_no+" "+(occupied?"办理出院":"安排入住")); beds.append(b);
      });
      card.append(beds); grid.append(card);
    }
    target.append(grid);
  }
  function callNext() {
    const dept = $("#business-department")?.value || "";
    return confirmAction("叫下一位",(dept ? "按优先级呼叫 "+dept+" 的下一位患者？" : "按优先级呼叫所有科室中的下一位患者？") + " 搜索文字与状态筛选不会改变叫号顺序。",async () => {
      const result = await api("/api/queue/call?department="+encodeURIComponent(dept),{method:"POST"});
      return "请 "+result.patient_name+" 前往 "+result.department;
    });
  }
  function panel(target,title) { const p=el("section","panel"); p.append(el("h2","detail-heading",title)); target.append(p); return p; }
  function bars(target,items) {
    if(!items.length) {target.append(el("p","empty","暂无统计数据"));return;}
    const max=Math.max(1,...items.map(r=>r.value));
    items.forEach(r=>{const item=el("div","bar-item"), caption=el("div","stat-row"); caption.append(el("span","",r.name),el("strong","",r.value));
      const track=el("div","bar-track"),fill=el("span");fill.style.width=(r.value/max*100)+"%";track.append(fill);item.append(caption,track);target.append(item);});
  }
  async function sections(requests) {
    const entries = Object.entries(requests), results = await Promise.allSettled(entries.map(([,path]) => api(path)));
    return Object.fromEntries(results.map((result,i) => {
      const name = entries[i][0];
      if(result.status === "fulfilled") return [name, result.value];
      loadWarnings.push(name);
      return [name, null];
    }));
  }
  function unavailable(target, message) { target.append(el("p","section-warning",message + "，请点击页面右上角刷新重试。")); }
  function readOnlyDetail(title, row) {
    const m = modal(title);
    const names = {...labels, task_id:"任务编号", name:"名称", description:"说明", message:"说明", detail:"业务明细", result:"处理结果", error:"错误提示", workflow:"能力", model:"模型", architecture:"架构", memory:"会话范围", reviewed_at:"审核时间", reviewer:"审核人", comment:"审核意见", decision:"审核决定", run_id:"运行编号", review_id:"审核编号", session_id:"会话编号", updated_at:"更新时间"};
    const show = (target, value, depth=0) => {
      const grid = el("dl","detail-grid");
      for(const [name,item] of Object.entries(value || {})) {
        if(name === "_id" || item === undefined || item === null) continue;
        const cell = el("div", "full"); cell.append(el("dt","", names[name] || name));
        if(typeof item === "object") { if(depth < 4) show(cell,item,depth+1); else cell.append(el("dd","","内容层级较深")); }
        else cell.append(el("dd","", typeof item === "boolean" ? (item ? "是" : "否") : String(item)));
        grid.append(cell);
      }
      target.append(grid);
    };
    show(m.body,row); m.footer.append(button("关闭",m.close));
  }
  function inspectionList(target, id, items, columns, filterField, filterTitle) {
    const pref = listPreferences[id] ||= {query:"",filter:"",page:1};
    const form = el("form","toolbar inspection-toolbar"), search = el("input"), select = el("select");
    search.type="search"; search.placeholder="搜索记录"; search.setAttribute("aria-label","搜索"+id); search.value=pref.query;
    select.setAttribute("aria-label",filterTitle); select.add(new Option(filterTitle,""));
    [...new Set(items.map(r=>r[filterField]).filter(Boolean))].forEach(v=>select.add(new Option(v,v))); select.value=pref.filter;
    if(select.selectedIndex < 0) select.value=pref.filter="";
    const submit=el("button","btn btn-secondary","查询"); submit.type="submit";
    const body=el("div"),pager=el("div","pagination"), count=el("p","muted");
    const drawList=()=>{
      const matches=items.filter(r=>(!pref.filter || r[filterField]===pref.filter) && columns.some(([name])=>String(r[name] ?? "").toLowerCase().includes(pref.query.toLowerCase())));
      const pages=Math.max(1,Math.ceil(matches.length/8)); pref.page=Math.min(pref.page,pages);
      count.textContent=`已读取 ${items.length} 条，符合条件 ${matches.length} 条`;
      body.replaceChildren(); table(body,columns,matches.slice((pref.page-1)*8,pref.page*8),row=>button("查看详情",()=>readOnlyDetail(id+"详情",row),"row-button"));
      const back=button("上一页",()=>{pref.page--;drawList();}),next=button("下一页",()=>{pref.page++;drawList();});
      back.disabled=pref.page<=1;next.disabled=pref.page>=pages;pager.replaceChildren(el("span","muted",`第 ${pref.page} / ${pages} 页`),back,next);
    };
    form.append(search,select,submit,button("重置",()=>{search.value=select.value="";pref.query=pref.filter="";pref.page=1;drawList();},"btn btn-quiet"));
    form.addEventListener("submit",event=>{event.preventDefault();pref.query=search.value.trim();pref.filter=select.value;pref.page=1;drawList();});
    select.addEventListener("change",()=>form.requestSubmit());
    target.append(form,count,body,pager);drawList();
  }
  async function statisticsPage(target) {
    const metricFields=[["patients","患者档案"],["registrations","累计挂号"],["records","病历记录"],["orders","医嘱总数"]];
    if(!target.children.length) {
      const placeholder=el("div","metric-grid");
      metricFields.forEach(([,title])=>placeholder.append(metric(title,"—","正在读取统计数据…")));
      target.append(placeholder);
    }
    target.setAttribute("aria-busy","true");
    const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),12000);
    let data;
    try {
      data=await api("/api/statistics/overview",{cache:"no-store",signal:controller.signal});
      if(!data || typeof data !== "object" || Array.isArray(data)) throw new Error("统计接口返回格式异常");
    } catch(error) {
      $("#statistics-error")?.remove();
      const message=controller.signal.aborted ? "统计请求超时，请检查服务连接" : error.message;
      const failure=el("section","panel statistics-error");failure.id="statistics-error";failure.setAttribute("role","alert");
      failure.append(el("h2","detail-heading","统计数据暂时无法加载"),el("p","",message),el("p","muted",target.dataset.loaded === "true" ? "下方保留上次成功读取的数据，尚未更新。" : "暂未取得统计结果，“—”表示未读取，不代表数量为零。"),button("重新加载统计",refresh,"btn btn-primary"));
      target.prepend(failure);
      target.querySelectorAll(".metric-note").forEach(n=>{n.textContent=target.dataset.loaded === "true" ? "上次读取 · 更新失败" : "读取失败 · 请重试";});
      throw new Error(message);
    } finally { clearTimeout(timeout);target.setAttribute("aria-busy","false"); }
    target.replaceChildren();target.dataset.loaded="true";
    const count=value=>typeof value === "number" && Number.isFinite(value) && value>=0;
    const value=(name,title)=>{const n=data.summary?.[name];if(!count(n))loadWarnings.push(title);return count(n)?n:"—";};
    const banner=el("div","scope-banner"); banner.append(el("strong","","全量业务概览"),el("span","","统计全部已保存记录；挂号包含已完成和已取消记录。每 30 秒更新，切回本页立即同步。"));target.append(banner);
    const grid=el("div","metric-grid");
    metricFields.forEach(([k,t])=>{const n=value(k,t);grid.append(metric(t,n,n === "—" ? "该项数据暂不可用" : "全量累计 · 非今日新增"));});target.append(grid);
    const split=el("div","split-grid");target.append(split);
    const chart=(title,items,url)=>{
      const section=panel(split,title);
      if(!Array.isArray(items) || items.some(r=>!r || !count(r.value))) {loadWarnings.push(title);unavailable(section,"该分布数据暂不可用");return;}
      const total=items.reduce((n,r)=>n+r.value,0);
      section.append(el("p","muted",`合计 ${total} 条 · ${items.length} 类`));
      bars(section,[...items].sort((a,b)=>b.value-a.value));
      const a=el("a","report-link","查看相关记录 →");a.href=pageLink(url);section.append(a);
    };
    chart("患者科室分布",Array.isArray(data.patients?.by_department) ? data.patients.by_department.map(r=>({name:r?.department || "未分类",value:r?.total})) : null,"patients");
    chart("挂号科室分布",data.queue_by_department,"registration");
    chart("医嘱状态分布",data.orders_by_status,"order");
    const todo=panel(split,"待处理事项");
    for(const [title,name,url] of [["待叫号患者","pending_queue","queue"],["待审核医嘱","pending_orders","ai_order_review"],["医护人员","staff","staff"],["病区数量","wards","ward"]]) {
      const a=el("a","work-item");a.href=pageLink(url);a.append(el("span","",title),el("strong","",String(value(name,title))+" →"));todo.append(a);
    }
  }
  async function monitorPage(target) {
    const data=await sections({"运行状态":"/api/monitor/runtime","操作审计":"/api/monitor/audits?limit=200","任务记录":"/api/monitor/tasks"});
    target.replaceChildren(); const runtime=data["运行状态"];
    const grid=el("div","metric-grid");target.append(grid);
    if(runtime) {
      window.updateHeaderHealth?.(runtime.database);
      grid.append(metric("应用服务","运行中","进程 "+runtime.pid),metric("业务数据库",runtime.database.mysql.ok?"连接正常":"连接异常","MySQL"),metric("过程数据库",runtime.database.mongodb.ok?"连接正常":"连接异常","MongoDB"),metric("检查时间",runtime.time?runtime.time.split("T")[1]:"—",runtime.time?runtime.time.split("T")[0]:"—"));
      if(!runtime.database.ok) loadWarnings.push("数据库健康检查异常");
      const service=panel(target,"服务检查");service.append(el("p","muted","点击刷新重新检查服务连接；本页展示当前检查结果。"));
      for(const [name,state] of Object.entries(runtime.database).filter(([k])=>k!=="ok")) {
        const line=el("div","work-item");line.append(el("span","",name==="mysql"?"业务数据库 · MySQL":"过程数据库 · MongoDB"),el("span","tag "+(state.ok?"green":"red"),state.ok?"连接正常":"连接失败"));service.append(line);
        if(!state.ok) service.append(el("p","section-warning","连接失败，请检查数据库服务与连接配置。"));
      }
    } else {window.updateHeaderHealth?.(null);unavailable(panel(target,"服务检查"),"运行状态读取失败");}
    const audit=panel(target,"操作审计");audit.id="audit-panel";audit.append(el("p","muted","最近最多 200 条关键业务事件；筛选只作用于本次读取的记录。"));
    const actionNames={"registration.created":"创建挂号","registration.called":"叫号接诊","record.created":"保存病历","order.created":"创建医嘱","ward.occupied":"安排入住","ward.released":"办理出院"};
    if(data["操作审计"]) inspectionList(audit,"审计",data["操作审计"].map(r=>({...r,action:actionNames[r.action]||r.action})),[["created_at","时间"],["action","操作"],["operator","操作人"]],"action","全部操作");
    else unavailable(audit,"审计记录读取失败");
    const tasks=panel(target,"任务记录");tasks.id="tasks-panel";tasks.append(el("p","muted","展示已保存的任务记录；当前页面提供查询，不执行或重试任务。"));
    if(data["任务记录"]) inspectionList(tasks,"任务",data["任务记录"].map(r=>({...r,name:r.name||r.title||r.task_id||"未命名任务"})),[["name","任务"],["status","状态"],["created_at","创建时间"]],"status","全部状态");
    else unavailable(tasks,"任务记录读取失败");
  }
  async function systemPage(target) {
    const data=await sections({"模块目录":"/api/system/modules","AI 配置":"/api/ai/agent/info"});target.replaceChildren();
    const info=data["AI 配置"], modules=data["模块目录"];
    const intro=el("div","scope-banner");intro.append(el("strong","","系统服务与模块"),el("span","","管理账号、查看模块入口与 AI 配置状态。"));target.append(intro);
    const grid=el("div","metric-grid");grid.append(metric("业务模块",modules ? modules.length : "—","已登记的页面入口"),metric("已启用",modules ? modules.filter(m=>m.enabled).length : "—","可进入的模块"),metric("AI 模型",info ? (info.llm_enabled?"已配置":"未启用") : "未知","实际可用性以对话请求为准"),metric("助手工具",info ? (info.tools || []).length : "—","当前可用的工具定义"));target.append(grid);
    if(modules) {
      const allowed=new Set(["patients","staff","registration","queue","record","order","ward","statistics","monitor","users","system","ai_triage","ai_record","ai_order_review","ai_knowledge","ai_agent"]);
      for(const group of [...new Set(modules.map(m=>m.group||"业务"))]) {
        const p=panel(target,group),cards=el("div","module-grid");p.append(cards);
        modules.filter(m=>(m.group||"业务")===group).forEach(item=>{
          const valid=item.page==="dashboard" || allowed.has(item.page),a=el(item.enabled&&valid?"a":"div","quick-link module-card");
          if(item.enabled&&valid) a.href=item.page==="dashboard" ? (location.pathname.startsWith("/frontend/")?"../index.html":"/") : pageLink(item.page);
          else a.setAttribute("aria-disabled","true");
          a.append(el("strong","",item.name),el("span","",item.description || "模块入口"),el("span","module-state",item.enabled&&valid?"进入模块 ↗":"暂不可用"));cards.append(a);
        });
      }
    } else unavailable(panel(target,"模块目录"),"模块目录读取失败");
    const model=panel(target,"AI 配置与工具");model.id="system-model";
    if(info) {
      model.append(el("p","model-name",info.llm_enabled?info.model:"模型未启用"),el("p","muted","配置状态来自服务端。模型连接参数由后端环境配置管理，页面不保存密钥。"));
      model.append(button("查看配置说明",()=>readOnlyDetail("AI 配置说明",{model:info.model,architecture:info.architecture,memory:info.memory})));
      const tools=el("div","tool-directory");(info.tools || []).forEach(tool=>{const card=el("article","tool-card");card.append(el("strong","",tool.name),el("p","muted",tool.description));tools.append(card);});model.append(tools);
    } else unavailable(model,"AI 配置信息读取失败，其他模块仍可使用");
  }
  async function overview() {
    const target=$("#business-body"); let data;
    if(key==="dashboard") {
      data=await api("/api/dashboard/summary"); target.replaceChildren();
      const grid=el("div","metric-grid");
      [["patients","患者档案"],["registrations","累计挂号"],["pending_queue","待叫号"],["pending_orders","待审核医嘱"]].forEach(([name,label])=>grid.append(metric(label,data.summary[name],"当前业务概览"))); target.append(grid);
      const shortcuts=panel(target,"常用操作"), links=el("div","quick-links");
      [["patients","患者建档","维护基础档案"],["registration","挂号分诊","安排科室候诊"],["record","就诊病历","记录诊疗过程"],["ward","床位管理","办理入住出院"],["ai_triage","AI 辅助","多轮咨询与建议"]].forEach(([url,title,note])=>{const a=el("a","quick-link");a.href=pageLink(url);a.append(el("strong","",title+" ↗"),el("span","",note));links.append(a);});shortcuts.append(links);
      const split=el("div","split-grid");target.append(split);
      table(panel(split,"当前候诊"),[["queue_number","队号"],["patient_name","患者"],["department","科室"],["priority","优先级"]],data.queue);
      table(panel(split,"病区床位"),[["name","病区"],["occupied","已用"],["available","空闲"]],data.wards);
    } else if(key==="statistics") {
      await statisticsPage(target);
    } else if(key==="monitor") {
      await monitorPage(target);
    } else if(key==="system") {
      await systemPage(target);
    } else if(key==="patient_detail") {
      const id=new URLSearchParams(location.search).get("id");
      if(!id || !/^\d+$/.test(id)){target.replaceChildren(el("p","empty","缺少有效患者编号，请从患者管理打开详情。"));return;}
      data=await api("/api/patients/"+id+"/profile");target.replaceChildren(); const p=panel(target,data.name+" · 患者档案");detailGrid(p,data);profileSections(p,data);
    }
  }
  async function init(name) {
    key={record:"records",order:"orders",ward:"wards"}[name] || name; cfg=configs[key];
    if(!cfg && !titles[key]) return;
    shell(); await ensureFilterOptions(); await refresh();
    if(key === "queue") {
      window.addEventListener("focus",syncQueue);
      document.addEventListener("visibilitychange",()=>{if(!document.hidden)syncQueue();});
      window.addEventListener("storage",event=>{if(event.key===registrationSignal)syncQueue();});
      const start=()=>{clearInterval(queueTimer);queueTimer=setInterval(syncQueue,15000);};
      window.addEventListener("pageshow",()=>{start();syncQueue();});
      window.addEventListener("pagehide",()=>clearInterval(queueTimer));start();
    }
    if(key === "statistics") {
      const sync=()=>{if(document.hidden)return;if(loading){statisticsRefreshPending=true;return;}statisticsRefreshPending=false;refresh();};
      window.addEventListener("focus",sync);
      document.addEventListener("visibilitychange",()=>{if(!document.hidden)sync();});
      const start=()=>{clearInterval(statisticsTimer);statisticsTimer=setInterval(sync,30000);};
      window.addEventListener("pageshow",()=>{start();sync();});
      window.addEventListener("pagehide",()=>clearInterval(statisticsTimer));start();
    }
  }
  function syncQueue() {
    if(document.hidden || activeModal || loading) {queueRefreshPending=true;return;}
    queueRefreshPending=false;refresh();
  }
  async function ensureFilterOptions() {
    if (filterOptionsLoaded) return;
    filterOptionsLoaded = true;
    try {
      const [departments, statuses] = await Promise.all([api("/api/monitor/department"), api("/api/monitor/status")]);
      if (Array.isArray(departments) && departments.length) departmentOptions = departments;
      if (Array.isArray(statuses) && statuses.length) statusOptions = statuses;
    } catch { /* 保留内置兜底选项，页面仍可正常打开 */ }
  }
  return { init };
})();
