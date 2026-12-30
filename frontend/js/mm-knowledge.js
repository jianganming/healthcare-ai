/* 第 15 章：文件 → 逐页核对 → 向量片段 → 带原页引用的问答。 */
(() => {
  const { $, e } = MM,
    output = $("#mm-knowledge-status");
  MM.chat($("#mm-chat"), () => ({ mode: "knowledge" }));
  MM.config(["vision", "chat"], $("#mm-config"));
  const names = {
    draft: "待核对",
    processing: "向量化中",
    ready: "可检索",
    failed: "需要重试",
  };
  async function refresh() {
    const rows = await MM.request("/knowledge"),
      list = $("#mm-document-list");
    list.innerHTML = rows.length
      ? ""
      : '<div class="mm-empty">上传图片、扫描 PDF 或文字资料，建立自己的图文知识库。</div>';
    rows.forEach((row) => {
      const b = document.createElement("button");
      b.className = "mm-item";
      b.innerHTML = `${e(row.name)}<small>${e(names[row.status] || row.status)} · ${row.chunk_count} 个片段 ${row.needs_reindex ? "· 模型改变，请重新向量化" : ""}</small>`;
      b.onclick = async () => {
        await MM.busy(b, output, async () =>
          open(await MM.request("/knowledge/" + row.id)),
        );
      };
      list.append(b);
    });
  }
  function open(doc) {
    const node = MM.dialog(
      doc.name,
      `<p class="mm-sub">对照原页检查内容后再向量化。更新正文会重新生成全部片段。</p><form><div class="mm-pages"></div><div class="mm-actions"><button type="submit" class="mm-btn primary">确认正文并向量化</button></div><div class="mm-status" role="status">${e(doc.error || "")}</div></form><h3>已切分的内容（${(doc.chunks || []).length}）</h3><div class="mm-chunks"></div>`,
    );
    const form = $("form", node),
      pages = $(".mm-pages", node);
    (doc.pages || []).forEach((p) => {
      const section = document.createElement("section");
      section.className = "mm-source";
      section.innerHTML = `<h3>第 ${p.page} 页</h3>${p.preview_id ? '<button class="mm-btn" type="button">查看原页</button>' : ""}<label>核对后的正文<textarea rows="8" maxlength="100000" required>${e(p.text)}</textarea></label>`;
      if (p.preview_id)
        $("button", section).onclick = () =>
          MM.image(p.preview_id, doc.name + " 第" + p.page + "页");
      pages.append(section);
    });
    (doc.chunks || []).forEach((c, i) => {
      const box = document.createElement("div");
      box.className = "mm-source";
      box.innerHTML = `<strong>片段 ${i + 1} · 第 ${c.page} 页 · ${c.content.length} 字</strong><p>${e(c.content)}</p>`;
      $(".mm-chunks", node).append(box);
    });
    form.onsubmit = (event) => {
      event.preventDefault();
      MM.busy($("[type=submit]", form), $(".mm-status", form), async () => {
        const updated = await MM.request(
          "/knowledge/" + doc.id + "/index",
          {
            pages: [...pages.querySelectorAll("textarea")].map((t) => t.value),
          },
          "PUT",
        );
        await refresh();
        node.close();
        open(updated);
      });
    };
  }
  $("#mm-knowledge-upload").onsubmit = (event) => {
    event.preventDefault();
    MM.busy($("#mm-extract"), output, async () => {
      const asset = await MM.upload($("#mm-file").files[0], "knowledge");
      const doc = await MM.request("/knowledge", { asset_id: asset.id });
      await refresh();
      open(doc);
    });
  };
  $("#mm-refresh").onclick = () => MM.busy($("#mm-refresh"), output, refresh);
  refresh().catch((err) => MM.status(output, err.message, true));
})();
