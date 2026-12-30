/* 在原医院导航中追加多模态入口；重复加载不会重复添加。 */
(() => {
  const nav = document.querySelector(".app-sidebar nav");
  if (!nav || document.querySelector("#mm-nav")) return;
  const inPages = location.pathname.includes("/pages/") || location.pathname.includes("/frontend/pages/");
  const pageUrl = (name) => (inPages ? `./${name}.html` : `pages/${name}.html`);
  const items = [
    ["mm_reports", "报告图像解读", "▧"],
    ["mm_voice", "语音医疗助手", "◉"],
    ["mm_knowledge", "图文知识库", "▤"],
    ["mm_education", "多媒体宣教", "▷"],
  ];
  const current = document.body.dataset.page;
  const active = items.some((item) => item[0] === current);
  const group = document.createElement("section");
  group.className = "nav-group" + (active ? " contains-active" : "");
  group.id = "mm-nav";
  let expanded = active;
  try {
    expanded = active || localStorage.getItem("mm-nav-open") !== "false";
  } catch {}
  group.innerHTML = `<button type="button" class="nav-group-toggle" aria-expanded="${expanded}" aria-controls="mm-nav-items"><span class="nav-icon" aria-hidden="true">◈</span><span class="nav-label">多模态辅助</span><span class="nav-chevron" aria-hidden="true">⌄</span></button><div id="mm-nav-items" class="nav-group-items" ${expanded ? "" : "hidden"}>${items.map(([id, label, icon]) => `<a class="nav-link ${current === id ? "active" : ""}" href="${pageUrl(id)}" ${current === id ? 'aria-current="page"' : ""}><span class="nav-icon" aria-hidden="true">${icon}</span><span>${label}</span></a>`).join("")}</div>`;
  nav.append(group);
  group.querySelector("button").addEventListener("click", (event) => {
    const button = event.currentTarget,
      open = button.getAttribute("aria-expanded") !== "true";
    if (document.body.classList.contains("sidebar-collapsed"))
      document.querySelector("#nav-toggle").click();
    button.setAttribute("aria-expanded", String(open));
    group.querySelector("#mm-nav-items").hidden = !open;
    try {
      localStorage.setItem("mm-nav-open", String(open));
    } catch {}
  });
  if (active)
    document.querySelector(".topbar-title > span").textContent = items.find(
      (item) => item[0] === current,
    )[1];
})();
