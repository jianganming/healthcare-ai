(() => {
  const form=document.querySelector('#login-form'),result=document.querySelector('#login-result'),submit=document.querySelector('#login-submit');
  const password=form.elements.password,toggle=document.querySelector('#toggle-password');
  toggle.addEventListener('click',()=>{const show=password.type==='password';password.type=show?'text':'password';toggle.textContent=show?'隐藏':'显示';toggle.setAttribute('aria-label',show?'隐藏密码':'显示密码');toggle.setAttribute('aria-pressed',String(show));});
  function destination() {
    const next=new URLSearchParams(location.search).get('next') || '/';
    try {
      const target=new URL(next,location.origin),path=target.pathname;
      if(target.origin!==location.origin || path.includes('login.html') || path.startsWith('/api/'))return '/';
      if(path==='/' || path==='/frontend/index.html' || /^\/(?:frontend\/)?pages\/[a-z_]+\.html$/.test(path))return path+target.search+target.hash;
    } catch {}
    return '/';
  }
  let busy=false;
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;
    const username=form.elements.username.value.trim();
    if(!username || !password.value){result.textContent='请输入账号和密码。';return;}
    busy=true;submit.disabled=true;submit.textContent='正在登录…';result.textContent='';result.className='';
    try {
      await api('/api/auth/login',{method:'POST',body:JSON.stringify({username,password:password.value})});
      try {localStorage.removeItem('hospital_token');} catch {}
      result.textContent='登录成功，正在进入工作台…';location.replace(destination());
    } catch(error){result.textContent=error.message;result.className='error';busy=false;submit.disabled=false;submit.textContent='登录系统 →';}
  });
})();
