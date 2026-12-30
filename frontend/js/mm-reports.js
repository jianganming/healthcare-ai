/* 第 13 章：报告读取、人工核对和关联患者咨询。 */
(() => {
  const { $, e } = MM;
  let selected = null,
    rows = [];
  const patient = $("#mm-patient"),
    result = $("#mm-report-result"),
    output = $("#mm-report-status");
  const chat = MM.chat($("#mm-chat"), () => ({
    mode: "report",
    patient_id: Number(patient.value) || null,
    report_id: selected?.id,
    revision: selected?.revision,
    disabled: !selected?.confirmed ? "请先上传、核对并确认报告" : null,
  }));
  patient.onchange = () => chat.reset();
  MM.patients(patient).catch((err) => MM.status(output, err.message, true));
  MM.config(["vision", "chat"], $("#mm-config"));
  async function refresh() {
    rows = await MM.request("/reports");
    if (rows.length && !selected) {
      selected = rows[0]; // 默认选中最近一份报告，历史对话才有可对应的范围
      show();
      chat.refresh(); // 拉取该报告下的历史会话填入下拉框
    }
    const list = $("#mm-report-list");
    list.innerHTML = rows.length
      ? ""
      : '<div class="mm-empty">还没有报告，上传第一份资料开始。</div>';
    rows.forEach((row) => {
      const b = document.createElement("button");
      b.className = "mm-item";
      b.innerHTML = `${e(row.name)}<small>${row.confirmed ? "已核对" : "待核对"} · 版本 ${row.revision}</small>`;
      b.onclick = () => {
        if (chat.isPending()) return;
        selected = row;
        show();
        chat.reset();
      };
      list.append(b);
    });
  }
  function show() {
    if (!selected) return;
    const r = selected.reading;
    result.innerHTML = `<div class="mm-actions"><h3>${e(r.title)}</h3><span class="mm-pill ${selected.confirmed ? "" : "warn"}">${selected.confirmed ? "已人工核对" : "待人工核对"}</span></div><div class="mm-previews"></div><p class="mm-sub">${e(r.date || "报告日期待确认")}</p><div class="mm-scroll"><table><thead><tr><th>项目</th><th>结果</th><th>单位</th><th>参考范围</th><th>原始标记</th></tr></thead><tbody>${(r.rows || []).map((row) => `<tr>${["name", "value", "unit", "reference", "flag"].map((k) => `<td>${e(row[k])}</td>`).join("")}</tr>`).join("")}</tbody></table></div><p class="mm-reading">${e(r.text)}</p><p class="mm-status">${e((r.uncertainties || []).join("；"))}</p><button id="mm-correct" class="mm-btn primary">核对 / 修改识别结果</button>`;
    MM.previews(selected.previews, $(".mm-previews", result));
    $("#mm-correct").onclick = edit;
  }
  function edit() {
    const current = selected,
      r = current.reading;
    const node = MM.dialog(
      "逐项核对报告",
      `<p class="mm-sub">请对照原图检查数字、单位和参考范围。可修改或删除项目，也可补充遗漏行。</p><div class="mm-previews"></div><form><label>报告标题<input name="title" value="${e(r.title)}" maxlength="100" required></label><label>报告日期<input name="date" value="${e(r.date)}" maxlength="50"></label><div class="mm-scroll"><table><thead><tr><th>项目</th><th>结果</th><th>单位</th><th>参考范围</th><th>标记</th><th>操作</th></tr></thead><tbody></tbody></table></div><button type="button" class="mm-btn mm-add">添加一行</button><label>完整正文<textarea name="text" rows="7" maxlength="18000">${e(r.text)}</textarea></label><label>仍需核对的内容（每行一项）<textarea name="uncertainties">${e((r.uncertainties || []).join("\n"))}</textarea></label><button class="mm-btn primary" type="submit">确认核对结果</button><div class="mm-status" role="status"></div></form>`,
    );
    MM.previews(current.previews, $(".mm-previews", node));
    const body = $("tbody", node),
      form = $("form", node);
    function add(row = {}) {
      const tr = document.createElement("tr");
      tr.innerHTML =
        ["name", "value", "unit", "reference", "flag"]
          .map(
            (k) =>
              `<td><input data-key="${k}" aria-label="${{ name: "项目", value: "结果", unit: "单位", reference: "参考范围", flag: "标记" }[k]}" value="${e(row[k] || "")}" maxlength="${["unit", "flag"].includes(k) ? 50 : 100}"></td>`,
          )
          .join("") +
        '<td><button type="button" class="mm-btn">删除</button></td>';
      $("button", tr).onclick = () => tr.remove();
      body.append(tr);
    }
    (r.rows || []).forEach(add);
    $(".mm-add", node).onclick = () => add();
    form.onsubmit = (event) => {
      event.preventDefault();
      MM.busy($("[type=submit]", form), $(".mm-status", form), async () => {
        if (chat.isPending()) throw Error("请等待当前咨询完成后再修改报告");
        const reading = {
          title: form.elements.title.value,
          date: form.elements.date.value,
          text: form.elements.text.value,
          rows: [...body.rows].map((tr) =>
            Object.fromEntries(
              [...tr.querySelectorAll("input")].map((input) => [
                input.dataset.key,
                input.value,
              ]),
            ),
          ),
          uncertainties: form.elements.uncertainties.value
            .split("\n")
            .filter(Boolean),
        };
        selected = await MM.request(
          "/reports/" + current.id + "/confirm",
          { reading },
          "PUT",
        );
        show();
        chat.reset();
        await refresh();
        node.close();
      });
    };
  }
  $("#mm-report-upload").onsubmit = (event) => {
    event.preventDefault();
    MM.busy($("#mm-read"), output, async () => {
      if (chat.isPending()) throw Error("请先等待当前咨询完成");
      const asset = await MM.upload($("#mm-file").files[0], "report");
      selected = await MM.request("/reports", { asset_id: asset.id });
      show();
      chat.reset();
      await refresh();
    });
  };
  refresh().catch((err) => MM.status(output, err.message, true));
})();
