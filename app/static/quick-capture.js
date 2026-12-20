'use strict';
(() => {
  const $ = selector => document.querySelector(selector);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function api(path, method='GET', body, headers={}) {
    const options={method,credentials:'same-origin',headers};
    if(body instanceof FormData)options.body=body;
    else if(body!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
    const response=await fetch(path,options);let data;
    try{data=await response.json();}catch{throw new Error('Unexpected response. Keep your original and retry.');}
    if(!response.ok)throw new Error(data?.error?.message || data?.detail || 'The workspace could not save this request.');
    return data;
  }
  const form=$('#quick-form');
  if(form){
    const key=crypto.randomUUID();let saved=null;const uploaded=new Set();
    try{
      const raw=new URLSearchParams(location.hash.slice(1)).get('data');
      if(raw){
        if(raw.length>100000)throw new Error('Shared text is too long for a quick link. Paste it into Capture instead.');
        const initial=JSON.parse(raw);
        for(const field of ['title','original_text'])if(typeof initial[field]==='string')form.elements[field].value=initial[field];
      }
    }catch(error){$('#capture-error').textContent=error.message;}
    if(location.hash)history.replaceState(null,'',location.pathname);
    form.addEventListener('submit',async event=>{
      event.preventDefault();const submit=form.querySelector('[type=submit]');submit.disabled=true;$('#capture-error').textContent='';
      const values=Object.fromEntries(new FormData(form));const files=[...form.elements.attachments.files];delete values.attachments;
      const controls=[...form.querySelectorAll('input,textarea')];controls.forEach(control=>control.disabled=true);
      try{
        if(!values.original_text.trim()&&!files.length)throw new Error('Paste a link or text, or choose a file.');
        if(!saved){
          if(files.length){const body=new FormData();body.append('file',files[0]);for(const [k,v] of Object.entries(values))body.append(k,v);saved=await api('/api/items/upload','POST',body,{'Idempotency-Key':key});uploaded.add(files[0]);}
          else saved=await api('/api/items','POST',values,{'Idempotency-Key':key});
        }
        for(const file of files){if(uploaded.has(file))continue;const body=new FormData();body.append('file',file);await api('/api/items/'+saved.id+'/attachments','POST',body);uploaded.add(file);}
        $('#capture-status').textContent='Saved to your library. Processing is separate.';
        location.href='/items/'+saved.id;
      }catch(error){$('#capture-error').textContent=(saved?'The item is saved; an attachment did not finish. Retry with the same files. ':'')+error.message;}
      finally{
        controls.forEach(control=>control.disabled=false);
        if(saved)for(const field of ['original_text','title','user_note','capture_instruction'])form.elements[field].readOnly=true;
        submit.disabled=false;
      }
    });
  }
  const setup=$('#token-form');
  if(setup){
    $('#inbox-endpoint').textContent=location.origin+'/api/inbox';
    $('#https-warning').hidden=location.protocol==='https:';
    const bookmark="javascript:(()=>{const text=String(window.getSelection()||'');const payload={title:document.title,original_text:location.href+(text?'\\n'+text:'')};window.open("+JSON.stringify(location.origin+'/capture#data=')+"+encodeURIComponent(JSON.stringify(payload)),'_blank','noopener,noreferrer')})()";
    $('#capture-bookmarklet').href=bookmark;
    async function refreshTokens(){
      const result=await api('/api/capture-tokens');
      $('#token-list').innerHTML=result.items.map(token=>'<p>'+esc(token.label)+' · '+(token.revoked?'Revoked':'Active')+' '+(!token.revoked?'<button type="button" data-revoke="'+esc(token.id)+'">Revoke</button>':'')+'</p>').join('')||'<p>No capture tokens yet.</p>';
    }
    setup.addEventListener('submit',async event=>{
      event.preventDefault();const button=setup.querySelector('button');button.disabled=true;$('#setup-error').textContent='';
      try{const result=await api('/api/capture-tokens','POST',{label:setup.elements.label.value});$('#token-value').value=result.token;$('#token-secret').hidden=false;await refreshTokens();}
      catch(error){$('#setup-error').textContent=error.message;}finally{button.disabled=false;}
    });
    $('#copy-token').addEventListener('click',async()=>{try{await navigator.clipboard.writeText($('#token-value').value);$('#setup-status').textContent='Copied. Store this privately in your shortcut.';}catch{$('#token-value').focus();$('#token-value').select();$('#setup-status').textContent='Select and copy the token above.';}});
    $('#token-list').addEventListener('click',async event=>{const button=event.target.closest('[data-revoke]');if(!button)return;button.disabled=true;try{await api('/api/capture-tokens/'+button.dataset.revoke+'/revoke','POST',{});await refreshTokens();}catch(error){$('#setup-error').textContent=error.message;button.disabled=false;}});
    refreshTokens().catch(error=>$('#setup-error').textContent=error.message);
  }
})();
