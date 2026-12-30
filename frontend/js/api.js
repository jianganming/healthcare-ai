window.api = async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let body;
  try {
    body = await response.json();
  } catch {
    throw new Error(`服务暂时无法处理请求（${response.status}），请稍后重试`);
  }
  if (!response.ok || body.success === false) {
    const detail = Array.isArray(body.detail) ? body.detail.map(item => item.msg).join("；") : body.detail;
    throw new Error(detail || body.error || body.message || "请求失败");
  }
  return body.data;
};

window.escapeHtml = function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
};

window.formObject = function formObject(form) {
  return Object.fromEntries(new FormData(form).entries());
};

window.renderTable = function renderTable(target, columns, rows, emptyText = "暂无数据") {
  const element = typeof target === "string" ? document.querySelector(target) : target;
  if (!element) return;
  if (!rows || !rows.length) {
    element.innerHTML = `<div class="empty">${emptyText}</div>`;
    return;
  }
  const head = columns.map((column) => `<th>${column.label}</th>`).join("");
  const body = rows.map((row) => `<tr>${columns.map((column) => {
    const value = column.render ? column.render(row) : escapeHtml(row[column.key]);
    return `<td>${value}</td>`;
  }).join("")}</tr>`).join("");
  element.innerHTML = `<div class="table-scroll"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
};

window.tag = function tag(value, kind = "") {
  return `<span class="tag ${kind}">${escapeHtml(value || "-")}</span>`;
};

window.notify = function notify(message) {
  const old = document.querySelector(".toast");
  if (old) old.remove();
  const item = document.createElement("div");
  item.className = "toast";
  item.setAttribute("role", "status");
  item.textContent = message;
  document.body.appendChild(item);
  setTimeout(() => item.remove(), 2600);
};

window.showError = function showError(error) {
  notify(error.message || String(error));
};
