/* Uploaded knowledge library; independent of the chat model and session state. */
window.KnowledgeLibrary = (() => {
  const E = AIUI.el;
  let root, items = [], page = 1, loading = false, operating = false, request = 0;
  const $ = selector => root.querySelector(selector);
  const statusNames = {pending:'待处理',processing:'正在分段与向量化',ready:'已向量化',failed:'处理失败'};
  function button(text, action, cls='quiet-button') {
    const b=E('button',cls,text);b.type='button';b.addEventListener('click',action);return b;
  }
  function status(message,error=false) {$('#knowledge-status').textContent=message;$('#knowledge-status').classList.toggle('error',error);}
  async function json(url, options={}) {
    const response=await fetch(url,{cache:'no-store',...options});
    let body;try {body=await response.json();} catch {throw Error(`服务返回异常（${response.status}），请刷新文件列表核对。`);}
    if(!response.ok || body.success===false)throw Error(AIUI.errorMessage(body));
    return body.data;
  }
  function draw() {
    const query=$('#knowledge-search').value.trim().toLowerCase(), matches=items.filter(i=>i.filename.toLowerCase().includes(query));
    const total=Math.max(1,Math.ceil(matches.length/10));page=Math.min(page,total);
    const list=$('#knowledge-files');list.replaceChildren();
    $('#knowledge-count').textContent=`已上传 ${items.length} 个文件 · 符合条件 ${matches.length} 个`;
    if(!matches.length)list.append(E('p','consult-note',items.length?'没有找到匹配的文件。':'还没有上传文档。上传成功后，可以点击文件名查看分段。'));
    for(const item of matches.slice((page-1)*10,page*10)) {
      const card=E('article','knowledge-file');card.dataset.id=item.id;
      const info=E('div','knowledge-file-info'),open=button(item.filename,()=>detail(item),'knowledge-filename');
      info.append(open,E('p','consult-note',`${(item.size/1024).toFixed(1)} KB · ${item.chunk_count} 段 · ${new Date(item.created_at).toLocaleString('zh-CN')}`));
      if(item.error)info.append(E('p','knowledge-error',item.error));
      if(item.needs_reindex)info.append(E('p','knowledge-error','当前模型已变更，请重新索引后参与检索。'));
      const actions=E('div','knowledge-file-actions');actions.append(E('span','knowledge-state '+item.status,statusNames[item.status] || item.status));
      if(item.can_retry) {const retry=button(item.status==='ready'?'重新索引':'重试处理',()=>operate(()=>json(`/api/ai/knowledge/documents/${item.id}/reindex`,{method:'POST'})));retry.disabled=operating;actions.append(retry);}
      card.append(info,actions);list.append(card);
    }
    const pager=$('#knowledge-pagination');pager.replaceChildren();
    const back=button('上一页',()=>{page--;draw();}),next=button('下一页',()=>{page++;draw();});
    back.disabled=page<=1;next.disabled=page>=total;pager.append(E('span','consult-note',`第 ${page} / ${total} 页`),back,next);
  }
  async function refresh(announce=true) {
    const ticket=++request;loading=true;
    if(announce)status('正在读取文件列表…');
    try {
      const data=await json('/api/ai/knowledge/documents');if(ticket!==request)return;
      items=data.items;
      const settings=data.settings || {};
      $('#knowledge-model').textContent=(settings.provider==='local'?'本地中文向量模型':'Embedding API')+' · '+(settings.model || '尚未填写模型名称')+(settings.configured?' · 已配置':' · 请先在服务端填写独立向量模型配置，重启后端后重试处理');
      draw();if(announce)status('文件列表已更新，点击文件名查看分段。');
    } catch(error) {if(ticket===request){status('文件列表加载失败：'+error.message,true);if(!items.length)$('#knowledge-files').replaceChildren(button('重新加载文件列表',()=>refresh()));}}
    finally {if(ticket===request)loading=false;}
  }
  async function operate(action) {
    if(operating)return;operating=true;
    $('#knowledge-upload').querySelectorAll('button,input').forEach(n=>n.disabled=true);draw();
    status('正在上传、分段与向量化。首次加载模型可能需要较长时间，请稍候…');
    const timer=setInterval(()=>{if(!loading)refresh(false);},3000);
    try {
      const result=await action();await refresh(false);
      if(result.status==='ready' && !result.needs_reindex) {
        status(result.duplicate ? '相同内容已经上传，已保留原记录。' : `处理完成：${result.filename}，共 ${result.chunk_count} 段，已加入知识检索。`);
        $('#knowledge-upload').reset();
      } else status(result.error || (result.duplicate?'文件已存在，可在列表查看状态或重试处理。':'文档处理尚未完成，请刷新列表查看。'),true);
    } catch(error) {status(error.message,true);await refresh(false);}
    finally {clearInterval(timer);operating=false;$('#knowledge-upload').querySelectorAll('button,input').forEach(n=>n.disabled=false);draw();}
  }
  async function upload(event) {
    event.preventDefault();const form=$('#knowledge-upload'),file=form.elements.file.files[0];
    if(!file){status('请先选择文档。',true);return;}
    if(!/\.(txt|md|pdf|docx)$/i.test(file.name)||!file.size||file.size>10*1024*1024){status('请选择非空的 TXT、MD、PDF 或 DOCX 文件，单个文件不超过 10 MB。',true);return;}
    const data=new FormData(form);
    const size=Number(data.get('chunk_size')),overlap=Number(data.get('chunk_overlap'));
    if(overlap>Math.floor(size/3)){status('重叠长度不能超过分段长度的三分之一。',true);return;}
    await operate(async()=>{
      const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),600000);
      try {return await json('/api/ai/knowledge/documents',{method:'POST',body:data,signal:controller.signal});}
      catch(error){if(error.name==='AbortError')throw Error('等待超时，服务端可能仍在处理，请先刷新列表核对。');throw error;}
      finally {clearTimeout(timer);}
    });
  }
  function detail(item) {
    const previous=document.activeElement,shell=document.querySelector('.app-shell');
    const layer=E('div','knowledge-modal'),dialog=E('div','knowledge-dialog');
    layer.id='knowledge-detail';dialog.tabIndex=-1;dialog.setAttribute('role','dialog');dialog.setAttribute('aria-modal','true');dialog.setAttribute('aria-labelledby','knowledge-dialog-title');
    const header=E('div','knowledge-dialog-header'),title=E('h2','',item.filename);title.id='knowledge-dialog-title';
    const body=E('div','knowledge-chunks'),footer=E('div','knowledge-pager');let current=1,ticket=0;
    const close=()=>{ticket++;layer.remove();shell.inert=false;document.body.classList.remove('knowledge-modal-open');document.removeEventListener('keydown',keys);if(previous?.isConnected)previous.focus();};
    const exit=button('关闭',close);header.append(title,exit);dialog.append(header,body,footer);layer.append(dialog);document.body.append(layer);shell.inert=true;document.body.classList.add('knowledge-modal-open');dialog.focus();
    function keys(event) {
      if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();close();}
      if(event.key==='Tab') {const nodes=[...dialog.querySelectorAll('button:not(:disabled)')],first=nodes[0],last=nodes.at(-1);if(event.shiftKey && (document.activeElement===first || document.activeElement===dialog)){event.preventDefault();last.focus();}else if(!event.shiftKey && document.activeElement===last){event.preventDefault();first.focus();}}
    }
    document.addEventListener('keydown',keys);
    async function load() {
      const mine=++ticket;body.replaceChildren(E('p','consult-note','正在读取分段…'));footer.replaceChildren();
      try {
        const data=await json(`/api/ai/knowledge/documents/${item.id}/chunks?page=${current}`);if(mine!==ticket)return;
        body.replaceChildren();body.scrollTop=0;
        const doc=data.document;
        body.append(E('p','consult-note',`共 ${data.total} 段 · 每段最多 ${doc.chunk_size} 字 · 重叠 ${doc.chunk_overlap} 字 · ${statusNames[doc.status]}${doc.dimensions?' · 向量 '+doc.dimensions+' 维':''}`));
        if(doc.error)body.append(E('p','knowledge-error',doc.error));
        if(doc.model)body.append(E('p','consult-note','向量模型：'+doc.model));
        if(!data.items.length)body.append(E('p','consult-note','暂时没有可查看的分段，处理完成后重新打开。'));
        for(const chunk of data.items){const card=E('section','knowledge-chunk');card.append(E('h3','',`片段 ${chunk.chunk_index+1} · ${chunk.characters} 字`),E('p','knowledge-content',chunk.content));body.append(card);}
        const pages=Math.max(1,Math.ceil(data.total/data.page_size));
        const back=button('上一页',()=>{current--;load();}),next=button('下一页',()=>{current++;load();});
        back.disabled=current<=1;next.disabled=current>=pages;footer.append(E('span','consult-note',`第 ${current} / ${pages} 页`),back,next);
      } catch(error){if(mine===ticket)body.replaceChildren(E('p','knowledge-error',error.message),button('重新读取分段',load));}
    }
    load();
  }
  function init() {
    if(document.body.dataset.page!=='ai_knowledge')return;
    root=E('section','knowledge-library');root.id='knowledge-library';root.setAttribute('aria-label','知识库文档');
    root.innerHTML=`<div class="knowledge-heading"><div><p class="eyebrow">我的医疗资料</p><h2>知识库文档</h2><p class="consult-note">上传资料后自动分段与向量化，供下方知识问答检索引用。</p></div><button id="knowledge-refresh" class="quiet-button" type="button">刷新文件</button></div>
      <div class="knowledge-upload-layout"><form id="knowledge-upload"><label for="knowledge-file">选择文档</label><input id="knowledge-file" name="file" type="file" accept=".txt,.md,.pdf,.docx" required><p class="consult-note">TXT / Markdown / PDF / DOCX · 单个文件最大 10 MB；扫描 PDF 请先识别文字。</p><details><summary>分段设置</summary><div class="knowledge-options"><label>每段最多字数<input name="chunk_size" type="number" min="200" max="500" value="500" required></label><label>重叠字数<input name="chunk_overlap" type="number" min="0" max="150" value="80" required></label></div></details><button class="send-button" type="submit">上传并向量化</button></form><div class="knowledge-intro"><strong>让资料成为可引用的知识</strong><p>上传 → 提取文字 → 分段 → 向量化 → 检索问答</p><p id="knowledge-model" class="consult-note">正在读取向量模型配置…</p><p class="consult-note">点击下方文件名，可查看分段原文。重复内容不会重复入库。</p></div></div>
      <p id="knowledge-status" role="status" aria-live="polite">正在读取文件列表…</p><div class="knowledge-list-heading"><span id="knowledge-count" class="consult-note"></span><label>查找文件<input id="knowledge-search" type="search" placeholder="输入文件名"></label></div><div id="knowledge-files"></div><div id="knowledge-pagination" class="knowledge-pager"></div>`;
    document.querySelector('#ai-workspace').before(root);
    $('#knowledge-upload').addEventListener('submit',upload);$('#knowledge-refresh').addEventListener('click',()=>refresh());$('#knowledge-search').addEventListener('input',()=>{page=1;draw();});refresh();
  }
  return {init};
})();
KnowledgeLibrary.init();
