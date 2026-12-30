/* 第 16 章：有依据的脚本、版本确认和可恢复的媒体生成任务。 */
(() => {
  const { $, e } = MM;
  let selected = null,
    plans = [],
    edited = false;
  const output = $("#mm-education-status");
  MM.config(["image", "tts", "video"], $("#mm-config"));
  function show(plan) {
    selected = plan;
    edited = false;
    const p = plan.plan;
    $("#mm-plan-title").value = p.title;
    $("#mm-script").value = p.script;
    $("#mm-points").value = (p.points || []).join("\n");
    $("#mm-visual").value = p.visual_prompt;
    $("#mm-plan-editor").hidden = false;
    $("#mm-plan-state").textContent = plan.confirmed
      ? "已确认 · 版本 " + plan.revision
      : "待人工核对";
    const refs = $("#mm-plan-sources");
    refs.replaceChildren();
    MM.sources(plan.references, refs);
  }
  async function refreshPlans() {
    plans = await MM.request("/education/plans");
    const select = $("#mm-plans");
    select.innerHTML =
      '<option value="">选择已有脚本</option>' +
      plans
        .map(
          (p) =>
            `<option value="${p.id}">${e(p.plan.title)} · ${p.confirmed ? "已确认" : "待核对"}</option>`,
        )
        .join("");
    select.value = selected?.id || "";
  }
  $("#mm-plans").onchange = () => {
    const plan = plans.find((p) => p.id === $("#mm-plans").value);
    if (plan) show(plan);
  };
  $("#mm-plan-editor").addEventListener("input", () => {
    edited = true;
    $("#mm-plan-state").textContent = "内容已修改，请重新确认";
  });
  $("#mm-plan-form").onsubmit = (event) => {
    event.preventDefault();
    MM.busy($("#mm-make-plan"), output, async () => {
      show(
        await MM.request("/education/plans", { topic: $("#mm-topic").value }),
      );
      await refreshPlans();
    });
  };
  $("#mm-confirm-plan").onclick = () =>
    MM.busy($("#mm-confirm-plan"), output, async () => {
      if (!selected) throw Error("请先生成或选择脚本");
      const plan = {
        title: $("#mm-plan-title").value,
        script: $("#mm-script").value,
        points: $("#mm-points")
          .value.split("\n")
          .map((p) => p.trim())
          .filter(Boolean),
        visual_prompt: $("#mm-visual").value,
      };
      selected = await MM.request(
        "/education/plans/" + selected.id + "/confirm",
        { plan },
        "PUT",
      );
      show(selected);
      await refreshPlans();
    });
  $("#mm-video-mode").onchange = () => {
    const mode = $("#mm-video-mode").value;
    $("#mm-render-input-label").hidden = ![
      "uploaded",
      "image_generated",
    ].includes(mode);
    $("#mm-render-input").accept =
      mode === "uploaded" ? ".mp4,.webm" : ".png,.jpg,.jpeg,.webp";
    $("#mm-render-input").value = "";
  };
  async function render(kind, button) {
    await MM.busy(button, output, async () => {
      if (!selected?.confirmed || edited) throw Error("请先确认当前脚本");
      const video_mode = $("#mm-video-mode").value;
      let asset_id = null;
      if (
        kind === "video" &&
        ["uploaded", "image_generated"].includes(video_mode)
      ) {
        const asset = await MM.upload(
          $("#mm-render-input").files[0],
          video_mode === "uploaded" ? "video" : "report",
        );
        asset_id = asset.id;
      }
      await MM.request("/education/plans/" + selected.id + "/render", {
        kind,
        video_mode: kind === "video" ? video_mode : "slides",
        asset_id,
      });
      await refreshJobs();
    });
  }
  document
    .querySelectorAll("[data-render]")
    .forEach((b) => (b.onclick = () => render(b.dataset.render, b)));
  async function refreshJobs() {
    const jobs = await MM.request("/education/jobs"),
      list = $("#mm-job-list");
    list.innerHTML = jobs.length
      ? ""
      : '<div class="mm-empty">确认脚本后，选择生成海报、旁白或视频。</div>';
    jobs.forEach((job) => {
      const box = document.createElement("article");
      box.className = "mm-job";
      const labels = {
        poster: "宣教海报",
        audio: "语音旁白",
        video: "宣教视频",
      };
      box.innerHTML = `<h3>${e(job.plan.title)} · ${labels[job.render_kind]}</h3><small>脚本版本 ${job.revision} · ${e(job.video_mode === "slides" && job.render_kind === "video" ? "图文合成视频" : "")}</small><p class="mm-status">${e(job.message)}</p>`;
      if (job.output_asset) {
        const link = MM.url(job.output_asset);
        box.innerHTML +=
          job.render_kind === "poster"
            ? `<img class="mm-media-img" src="${link}" alt="${e(job.plan.title)}">`
            : `<${job.render_kind === "audio" ? "audio" : "video"} controls preload="metadata" src="${link}"></${job.render_kind === "audio" ? "audio" : "video"}>`;
        box.innerHTML += `<a class="mm-btn" href="${link}?download=true">下载文件</a>`;
      }
      if (
        [
          "waiting",
          "queued",
          "running",
          "submitting",
          "checking",
          "composing",
        ].includes(job.status)
      ) {
        const button = document.createElement("button");
        button.className = "mm-btn";
        button.textContent = "刷新进度";
        button.onclick = () =>
          MM.busy(button, output, async () => {
            await MM.request("/education/jobs/" + job.id + "/poll", {});
            await refreshJobs();
          });
        box.append(button);
      }
      list.append(box);
    });
  }
  $("#mm-refresh-jobs").onclick = () =>
    MM.busy($("#mm-refresh-jobs"), output, refreshJobs);
  Promise.all([refreshPlans(), refreshJobs()]).catch((err) =>
    MM.status(output, err.message, true),
  );
})();
