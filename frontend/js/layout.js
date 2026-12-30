(function setupLayout() {
  // Covers normal fetch, uploads and streamed AI calls when a session expires.
  const loginUrl = () => (location.pathname.includes("/pages/") ? "./login.html" : "pages/login.html");
  const originalFetch=window.fetch.bind(window);
  window.fetch=async (...args)=>{
    const response=await originalFetch(...args);
    if(response.status===401 && new URL(response.url || String(args[0]),location.href).origin===location.origin) {
      document.body.style.visibility='hidden';
      location.replace(loginUrl()+'?next='+encodeURIComponent(location.pathname+location.search+location.hash));
    }
    return response;
  };
  const page = document.body.dataset.page === "patient_detail" ? "patients" : document.body.dataset.page || "dashboard";
  const root = document.querySelector(".page-root");
  if (!root) return;

  // Pages can be served under /frontend/pages or the shorter /pages alias.
  const inPages = location.pathname.includes("/frontend/pages/") || location.pathname.includes("/pages/");
  const pageUrl = (name) => inPages ? `./${name}.html` : `pages/${name}.html`;
  const homeUrl = inPages ? (location.pathname.startsWith("/frontend/") ? "../index.html" : "/") : "./";
  const links = [
    ["业务", "dashboard", "工作台", homeUrl],
    ["业务", "patients", "患者管理", pageUrl("patients")],
    ["业务", "staff", "医护人员", pageUrl("staff")],
    ["业务", "registration", "挂号分诊", pageUrl("registration")],
    ["业务", "queue", "排队叫号", pageUrl("queue")],
    ["业务", "records", "病历管理", pageUrl("record")],
    ["业务", "orders", "医嘱管理", pageUrl("order")],
    ["业务", "wards", "病区床位", pageUrl("ward")],
    ["分析", "statistics", "统计分析", pageUrl("statistics")],
    ["运维", "monitor", "系统监控", pageUrl("monitor")],
    ["运维", "users", "用户管理", pageUrl("users")],
    ["AI 辅助", "ai_triage", "AI 智能分诊", pageUrl("ai_triage")],
    ["AI 辅助", "ai_record", "AI 病历分析", pageUrl("ai_record")],
    ["AI 辅助", "ai_order_review", "AI 医嘱审核", pageUrl("ai_order_review")],
    ["AI 辅助", "ai_knowledge", "医疗知识库", pageUrl("ai_knowledge")],
    ["AI 辅助", "ai_agent", "医疗助手 Agent", pageUrl("ai_agent")],
    ["系统", "system", "系统设置", pageUrl("system")],
  ];
  const grouped = {};
  links.forEach(([group, key, label, href]) => (grouped[group] ||= []).push({ key, label, href }));
  const title = links.find((item) => item[1] === page)?.[2] || "医疗工作台";
  const storageKey = "hospital.navigation.v2";
  let preferences = {};
  try { preferences = JSON.parse(localStorage.getItem(storageKey)) || {}; } catch {}
  if (typeof preferences !== "object" || Array.isArray(preferences)) preferences = {};
  if (!preferences.groups || typeof preferences.groups !== "object") preferences.groups = {};
  const persist = () => { try { localStorage.setItem(storageKey, JSON.stringify(preferences)); } catch {} };
  const paths = ["M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z", "M4 20V10m8 10V4m8 16v-7", "M3 12h4l3-8 4 16 3-8h4", "m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z", "M4 7h16M4 17h16M8 4v6m8 4v6"];
  const nav = Object.entries(grouped).map(([group, items], index) => {
    const active = items.some(item => item.key === page);
    const expanded = active || preferences.groups[group] === true;
    return `<section class="nav-group ${active ? "contains-active" : ""}"><button type="button" class="nav-group-toggle" data-group="${group}" title="${group}" aria-expanded="${expanded}" aria-controls="nav-group-${index}"><svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[index]}"/></svg><span class="nav-label">${group}</span><span class="nav-chevron" aria-hidden="true">⌄</span></button><div id="nav-group-${index}" class="nav-group-items" ${expanded ? "" : "hidden"}>${items.map(item => `<a class="nav-link ${item.key === page ? "active" : ""}" ${item.key === page ? 'aria-current="page"' : ''} href="${item.href}"><span class="nav-item-marker" aria-hidden="true"></span>${item.label}</a>`).join("")}</div></section>`;
  }).join("");

  const pageContent = root.innerHTML;
  root.innerHTML = `
    <div class="app-shell">
      <aside class="app-sidebar" id="app-navigation" aria-label="主导航">
        <a class="brand" href="${homeUrl}">
          <span class="brand-mark">仁</span>
          <span class="brand-copy"><h1>仁心医院</h1><p>智慧医疗运营平台</p></span>
        </a>
        <nav>${nav}</nav><div class="sidebar-caption">诊疗有序 · 协作有方</div>
      </aside>
      <button class="nav-backdrop" type="button" aria-label="关闭导航" tabindex="-1" hidden></button>
      <section class="app-main">
        <header class="app-topbar">
          <div class="topbar-title"><button id="nav-toggle" class="nav-toggle" type="button" aria-label="收起导航" aria-controls="app-navigation" aria-expanded="true">☰</button><span>${title}</span></div>
          <div class="topbar-meta"><span id="health-state"><span class="status-dot"></span>正在连接数据服务</span><div id="user-profile" class="user-profile" aria-label="当前登录用户"><span id="user-avatar" class="user-avatar" aria-hidden="true">人</span><div class="user-identity"><strong id="current-user">正在读取账号</strong><span id="current-user-meta"></span></div></div><button id="logout-button" class="quiet-button" type="button">退出登录</button></div>
        </header>
        <main class="content">${pageContent}</main>
      </section>
    </div>`;

  const mobile = matchMedia("(max-width:780px)"), toggle = document.querySelector("#nav-toggle");
  const backdrop = document.querySelector(".nav-backdrop");
  function syncNavigation() {
    const expanded = mobile.matches ? document.body.classList.contains("nav-expanded") : !preferences.collapsed;
    document.body.classList.toggle("sidebar-collapsed", !mobile.matches && !!preferences.collapsed);
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.setAttribute("aria-label", expanded ? "收起导航" : "展开导航");
    toggle.title = expanded ? "收起导航" : "展开导航";
    backdrop.hidden = !mobile.matches || !expanded;
  }
  toggle.addEventListener("click", () => {
    if (mobile.matches) document.body.classList.toggle("nav-expanded");
    else { preferences.collapsed = !preferences.collapsed; persist(); }
    syncNavigation();
  });
  const closeMobile = () => { document.body.classList.remove("nav-expanded"); syncNavigation(); toggle.focus(); };
  backdrop.addEventListener("click", closeMobile);
  document.addEventListener("keydown", event => { if (event.key === "Escape" && mobile.matches && document.body.classList.contains("nav-expanded") && !document.querySelector('[aria-modal="true"]')) closeMobile(); });
  mobile.addEventListener("change", () => { document.body.classList.remove("nav-expanded"); syncNavigation(); });
  document.querySelectorAll(".nav-group-toggle").forEach(button => button.addEventListener("click", () => {
    const fromRail = document.body.classList.contains("sidebar-collapsed");
    if (fromRail) { preferences.collapsed = false; syncNavigation(); }
    const expanded = fromRail || button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(expanded));
    document.getElementById(button.getAttribute("aria-controls")).hidden = !expanded;
    preferences.groups[button.dataset.group] = expanded; persist();
  }));
  syncNavigation();

  async function currentUser() {
    const name=document.querySelector('#current-user'),meta=document.querySelector('#current-user-meta'),avatar=document.querySelector('#user-avatar'),profile=document.querySelector('#user-profile');
    const unavailable=()=>{name.textContent='账号状态暂不可用';meta.textContent='';avatar.textContent='人';profile.removeAttribute('title');};
    try {
      const response=await fetch('/api/auth/me',{cache:'no-store'}),body=await response.json();
      if(response.ok) {
        const user=body.data,roles={admin:'管理员',doctor:'医生',nurse:'护士',user:'普通用户'};
        name.textContent=user.name || user.username;
        meta.textContent=user.username+' · '+(roles[user.role] || user.role || '未设置角色');
        avatar.textContent=Array.from(name.textContent)[0] || '人';
        profile.title=name.textContent+'（'+meta.textContent+'）';
      } else if(response.status!==401)unavailable();
    } catch {unavailable();}
  }
  currentUser();
  window.addEventListener('pageshow',event=>{if(event.persisted)currentUser();});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)currentUser();});
  document.querySelector('#logout-button').addEventListener('click',async event=>{
    const button=event.currentTarget;button.disabled=true;
    try {
      const response=await fetch('/api/auth/logout',{method:'POST'});
      if(!response.ok && response.status!==401)throw Error('退出失败');
      try {sessionStorage.clear();localStorage.removeItem('hospital_token');} catch {}
      location.replace(loginUrl());
    } catch {button.textContent='退出失败，点击重试';button.disabled=false;}
  });

  window.updateHeaderHealth = function (health) {
    const target = document.querySelector("#health-state");
    if (!target) return;
    target.replaceChildren();
    const dot = document.createElement("span"); dot.className = "status-dot" + (health?.ok ? "" : " unhealthy");
    target.append(dot, document.createTextNode(health ? (health.ok ? "数据服务正常" : "数据库需要检查") : "服务连接失败"));
  };
  window.addEventListener("load", async () => {
    // Monitor refresh owns the header state so a slower initial ping cannot overwrite it.
    if (page === "monitor") return;
    try { window.updateHeaderHealth(await api("/api/monitor/health")); }
    catch { window.updateHeaderHealth(null); }
  });
})();
