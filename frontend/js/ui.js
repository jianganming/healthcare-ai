/* Safe, human-readable conversation primitives. Transport JSON is never rendered. */
window.AIUI = (() => {
  function el(tag, className = '', text) {
    const node = document.createElement(tag); node.className = className;
    if (text !== undefined) node.textContent = String(text ?? '');
    return node;
  }
  function prose(text) {
    const container = el('div', 'consult-prose');
    // Minimal formatting, DOM text only: no model HTML, scripts, remote embeds or links.
    for (const line of String(text || '').split('\n')) {
      if (!line.trim()) continue;
      const heading = /^#{1,4}\s+/.test(line), bullet = /^[-*]\s+/.test(line);
      const p = el(heading ? 'h4' : 'p', bullet ? 'consult-bullet' : '');
      const clean = line.replace(/^#{1,4}\s+/, '').replace(/^[-*]\s+/, bullet ? '• ' : '');
      clean.split(/(\*\*[^*]+\*\*)/g).forEach(part => p.append(part.startsWith('**') ? el('strong', '', part.slice(2, -2)) : document.createTextNode(part)));
      container.append(p);
    }
    return container;
  }
  function card(title, text) { const node = el('section', 'consult-card'); node.append(el('h3', '', title), prose(text || '暂未提供')); return node; }
  function errorMessage(body) {
    if (Array.isArray(body.detail)) return body.detail.map(item => item.msg).join('；');
    return body.detail || body.error || body.message || '请求失败，请稍后重试';
  }
  async function json(url, options = {}) {
    const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 90000);
    try {
      const response = await fetch(url, { ...options, signal: controller.signal, headers: { 'Content-Type': 'application/json' } });
      const body = await response.json();
      if (!response.ok || body.success === false) throw new Error(errorMessage(body));
      return body.data;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('等待超时，请刷新记录确认状态后再试。');
      throw error;
    } finally { clearTimeout(timeout); }
  }
  async function stream(url, payload, onEvent, signal) {
    const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' }, body: JSON.stringify(payload), signal });
    if (!response.ok) throw new Error(errorMessage(await response.json()));
    if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('服务未返回事件流');
    const reader = response.body.getReader(), decoder = new TextDecoder();
    let buffer = '', result;
    function frame(text) {
      const data = text.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
      if (!data) return;
      const event = JSON.parse(data);
      if (event.type === 'error') throw new Error(event.message || '执行失败');
      onEvent(event);
      if (event.type === 'result') result = event.data;
    }
    try {
      while (true) {
        const { done, value } = await reader.read(); buffer += decoder.decode(value, { stream: !done });
        let match;
        while ((match = /\r?\n\r?\n/.exec(buffer))) { frame(buffer.slice(0, match.index)); buffer = buffer.slice(match.index + match[0].length); }
        if (done) break;
      }
      if (buffer.trim()) frame(buffer);
      if (!result) throw new Error('连接已结束，但未收到最终结果。请稍后重试。');
      return result;
    } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
  }
  function patientId(form) {
    const value = form.elements.patient_id?.value.trim();
    if (!value) return null;
    const number = Number(value);
    if (!Number.isSafeInteger(number) || number < 1) throw new Error('患者编号须为正整数，或留空');
    return number;
  }
  return { el, prose, card, json, stream, patientId };
})();
