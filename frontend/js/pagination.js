/* Reusable pagination bar: page info + previous/next buttons, wired to a page-change callback. */
window.Pagination = (() => {
  const el = (tag, cls = "", text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const button = (label, disabled, onClick) => {
    const b = el("button", "btn btn-secondary", label);
    b.type = "button";
    b.disabled = !!disabled;
    b.addEventListener("click", () => Promise.resolve().then(onClick).catch(showError));
    return b;
  };
  function render(target, { page = 1, pages = 1, total = 0, pageSize = 10, onChange = () => {} }) {
    const safePages = Math.max(1, pages);
    target.replaceChildren();
    target.append(el("span", "muted", `第 ${page} / ${safePages} 页 · 每页 ${pageSize} 条 · 共 ${total} 条`));
    target.append(button("上一页", page <= 1, () => onChange(page - 1)));
    target.append(button("下一页", page >= safePages, () => onChange(page + 1)));
  }
  return { render };
})();
