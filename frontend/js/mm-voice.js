/* 第 14 章：录音或文件 → ASR → 人工确认 → 原医疗咨询能力。 */
(() => {
  const { $ } = MM;
  const output = $("#mm-voice-status"),
    patient = $("#mm-patient"),
    mode = $("#mm-mode"),
    text = $("#mm-transcript");
  let recorder = null,
    stream = null,
    recording = null,
    timer = null,
    previewUrl = null;
  const chat = MM.chat($("#mm-chat"), () => ({
    mode: mode.value,
    patient_id: Number(patient.value) || null,
  }));
  patient.onchange = mode.onchange = () => chat.reset();
  MM.patients(patient).catch((err) => MM.status(output, err.message, true));
  MM.config(["asr", "tts"], $("#mm-config"));
  async function transcribe(file) {
    const asset = await MM.upload(file, "audio");
    const data = await MM.request("/speech/transcribe", { asset_id: asset.id });
    text.value = data.text;
    $("#mm-confirmed").checked = false;
  }
  $("#mm-asr").onclick = () =>
    MM.busy($("#mm-asr"), output, () =>
      transcribe(recording || $("#mm-audio-file").files[0]),
    );
  $("#mm-audio-file").onchange = () => {
    recording = null;
    $("#mm-audio-preview").hidden = true;
  };
  text.oninput = () => {
    $("#mm-confirmed").checked = false;
  };
  $("#mm-record").onclick = async () => {
    if (recorder?.state === "recording") {
      recorder.stop();
      return;
    }
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
        throw Error(
          "当前浏览器不能录音，请使用音频文件上传；录音需 localhost 或 HTTPS",
        );
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = [
        "audio/webm;codecs=opus",
        "audio/ogg;codecs=opus",
        "audio/mp4",
      ].find((type) => MediaRecorder.isTypeSupported(type));
      recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : {});
      const chunks = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onstop = () => {
        clearTimeout(timer);
        stream.getTracks().forEach((t) => t.stop());
        const suffix = recorder.mimeType.includes("ogg")
          ? "ogg"
          : recorder.mimeType.includes("mp4")
            ? "m4a"
            : "webm";
        recording = new File(chunks, "现场录音." + suffix, {
          type: recorder.mimeType,
        });
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = URL.createObjectURL(recording);
        const audio = $("#mm-audio-preview");
        audio.src = previewUrl;
        audio.hidden = false;
        $("#mm-record").textContent = "开始录音";
        $("#mm-asr").disabled = false;
        MM.status(output, "录音已保存到当前页面，可以先播放，再点击转写");
      };
      recorder.start();
      $("#mm-record").textContent = "停止录音";
      $("#mm-asr").disabled = true;
      MM.status(output, "正在录音，最长 3 分钟");
      timer = setTimeout(() => {
        if (recorder.state === "recording") recorder.stop();
      }, 180000);
    } catch (err) {
      stream?.getTracks().forEach((t) => t.stop());
      MM.status(output, err.message, true);
    }
  };
  $("#mm-send-transcript").onclick = () => {
    if (!$("#mm-confirmed").checked) {
      MM.status(output, "请核对转写内容，并勾选确认后发送", true);
      return;
    }
    chat.send(text.value);
  };
  $("#mm-read-transcript").onclick = () => {
    if (!text.value.trim()) {
      MM.status(output, "请先填写或转写文字", true);
      return;
    }
    MM.speak(text.value, $("#mm-transcript-player"), $("#mm-read-transcript"));
  };
  window.addEventListener("pagehide", () => {
    clearTimeout(timer);
    stream?.getTracks().forEach((t) => t.stop());
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  });
})();
