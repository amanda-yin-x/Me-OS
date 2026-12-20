'use strict';
const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const textValue = v => typeof v === 'object' && v !== null ? JSON.stringify(v, null, 2) : String(v ?? '');
const arr = r => Array.isArray(r) ? r : r?.items || [];
const label = r => r?.title || r?.description || r?.label || r?.original_text?.slice(0,100) || r?.body?.slice(0,100) || r?.original_url || 'Untitled record';
const date = v => v ? new Date(v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}) : '';
const safeUrl = v => {try { const u = new URL(v); return ['https:','http:'].includes(u.protocol) ? u.href : ''; } catch {return '';}};
const link = (url,title) => safeUrl(url) ? `<a href="${esc(safeUrl(url))}" target="_blank" rel="noopener noreferrer">${esc(title || url)}</a>` : esc(title || url);
let status = {}, current = null, listPage = 1, toastTimer, pollTimer, draftPollTimer;

async function api(path, method='GET', body, headers={}) {
  const options = {method,headers:{...headers},credentials:'same-origin'};
  if(body instanceof FormData) options.body=body;
  else if(body !== undefined) { options.headers['Content-Type']='application/json'; options.body=JSON.stringify(body); }
  let r, data;
  try { r = await fetch(path, options); }
  catch { throw new Error('Cannot reach the workspace. Check your connection and try again.'); }
  try {data=await r.json();} catch {data=null;}
  if(!r.ok) {const detail = data?.error?.message || data?.detail || `Request failed (${r.status})`;throw new Error(typeof detail==='string'?detail:JSON.stringify(detail));}
  if (data===null) throw new Error('The workspace returned an unreadable response. Check your connection and try again.');
  return data;
}
function notify(message,error=false) {const t=$('#toast');t.textContent=message;t.className='toast'+(error?' error':'');t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,error?11000:5500);}
function badge(value,style='') {return `<span class="badge ${style}">${esc(String(value || 'saved').replaceAll('_',' '))}</span>`;}
function processing(r) {const state=r.processing_state || r.processing_status || r.ai_status || (status.llm_mode==='disabled'?'AI off':'pending');const display=({ai_disabled:'AI disabled',queued:'AI / retrieval queued',processed:'AI processed',retry_wait:'Processing retry pending',failed:'Processing failed',pending:'Processing pending'})[state] || state.replaceAll('_',' ');return `<span class="meta">${status.hosted?'Saved':'Mac saved'} · ${esc(display)}</span>`;}
function empty(title,copy,action='') {return `<div class="empty"><h3>${esc(title)}</h3><p>${esc(copy)}</p>${action}</div>`;}
function button(action,title,extra='',style='') {return `<button type="button" data-action="${action}" ${extra} class="${style}">${title}</button>`;}
function heading(title,copy,actions='') {
  return `<div class="page-heading"><div><h1 dir="auto">${esc(title)}</h1>
    ${copy?`<p class="intro" dir="auto">${esc(copy)}</p>`:''}</div>
    ${actions?`<div class="actions">${actions}</div>`:''}</div>`;
}
function field(name,title,value='',type='text',extra='') {return `<label>${esc(title)}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;}
function area(name,title,value='',extra='') {return `<label>${esc(title)}<textarea name="${name}" aria-label="${esc(title)}" ${extra}>${esc(textValue(value))}</textarea></label>`;}
function select(name,title,options,value='') {return `<label>${esc(title)}<select name="${name}" aria-label="${esc(title)}">${options.map(o=>{let [v,l]=Array.isArray(o)?o:[o,o.replaceAll('_',' ')];return `<option value="${esc(v)}" ${v===value?'selected':''}>${esc(l)}</option>`;}).join('')}</select></label>`;}
function hidden(name,value) {return `<input type="hidden" name="${name}" value="${esc(value)}">`;}
function formData(form) {return Object.fromEntries(new FormData(form));}
function dialog(title,body) {
  clearInterval(draftPollTimer);
  $('#dialog-title').textContent=title;
  $('#dialog-body').innerHTML=body;
  const modal=$('#dialog');
  if(!modal.open)modal.showModal();
  else $('#dialog-close').focus();
  modal.scrollTop=0;
}
function closeDialog() {clearInterval(draftPollTimer);$('#dialog').close();}
function formDialog(title,fields,onSave,saveLabel='Save',help='') {
  dialog(title,`${help?`<p class="form-help">${help}</p>`:''}<form id="modal-form">${fields}<div class="form-error" role="alert"></div><div class="form-actions"><button type="button" data-action="close">Cancel</button><button class="primary" type="submit">${saveLabel}</button></div></form>`);
  $('#modal-form').addEventListener('submit',async e=>{e.preventDefault();const form=e.currentTarget,submit=$('button[type=submit]',form);submit.disabled=true;$('.form-error',form).textContent='';try {await onSave(formData(form),form); } catch(err){$('.form-error',form).textContent=err.message;} finally{submit.disabled=false;}});
}
function feedbackButtons(id) {return `<div class="actions">${button('feedback','Useful',`data-id="${id}" data-value="useful"`,'quiet compact')}${button('feedback','Not now',`data-id="${id}" data-value="not_now"`,'quiet compact')}${button('feedback','Less like this',`data-id="${id}" data-value="less_like_this"`,'quiet compact')}${button('feedback','Not relevant',`data-id="${id}" data-value="not_relevant"`,'quiet compact')}</div>`;}
function actionCard(a) {return `<article class="panel next-action"><div class="action-icon" aria-hidden="true">✓</div><div class="action-copy"><div class="meta">${badge(a.state)}<span>${esc(a.minutes)} min</span></div><h3 class="space-top">${esc(a.description)}</h3><p class="small muted">Done when: ${esc(a.done_condition)}</p>${a.why?`<p class="small muted">${esc(a.why)}</p>`:''}</div><div class="actions">${a.state==='proposed'||a.state==='paused'?button('action-state','Accept',`data-id="${a.id}" data-state="accepted"`,'primary compact'):''}${a.state==='accepted'?button('action-state','Mark done',`data-id="${a.id}" data-state="done"`,'primary compact'):''}${['accepted','proposed','paused'].includes(a.state)?button('edit-action','Make smaller',`data-id="${a.id}"`,'compact'):''}${a.state==='accepted'?button('action-state','Pause',`data-id="${a.id}" data-state="paused"`,'compact'):''}${!['done','dropped'].includes(a.state)?button('action-state','Drop',`data-id="${a.id}" data-state="dropped"`,'quiet compact danger'):''}${button('outcome','Record outcome',`data-action-id="${a.id}" data-project-id="${a.project_id||''}" data-item-id="${a.item_id||''}"`,'quiet compact')}</div></article>`;}
function outcomeCard(o) {return `<article class="panel"><div class="meta">${badge('your outcome','neutral')}<span>${date(o.created_at)}</span></div><p class="text-content space-top">${esc(o.body)}</p>${o.learned?`<p class="small"><strong>Learned:</strong> ${esc(o.learned)}</p>`:''}${o.stuck?`<p class="small"><strong>Still stuck:</strong> ${esc(o.stuck)}</p>`:''}${o.remaining_questions?`<p class="small"><strong>Open questions:</strong> ${esc(o.remaining_questions)}</p>`:''}${o.artifact_url?`<p class="small">${link(o.artifact_url,'Open artifact')}</p>`:''}<div class="actions">${o.project_id?button('new-draft','Make a sharing draft',`data-project-id="${o.project_id}" data-selected="${o.id}"`,'quiet compact'):button('new-draft','Make a sharing draft',`data-selected="${o.id}"`,'quiet compact')}</div></article>`;}
function sessionMinutes() {
  let saved;
  try { saved = localStorage.getItem('career-time'); } catch { return '20'; }
  if (saved === '45') return '60';
  return ['5','20','30','60','none'].includes(saved) ? saved : '20';
}

function sessionPrompt(minutes) {
  return ({
    5:'Write down one thing you still need to check.',
    20:'Read one passage, then write the claim in your own words.',
    30:'Check one claim against the source and record what changed.',
    60:'Predict for 5 minutes, read for 25, test for 20 and recall for 10.',
    none:'Pick up the last open question.'
  })[minutes];
}

function renderFocus(d, minutes) {
  const a = d.next_action;
  const t = d.continue_thread;
  const source = d.candidates?.[0];
  const task = a || t || source;
  const title = a?.description || (t && label(t)) || (source && label(source)) || 'What do you want to find out?';
  const compactTitle = Array.from(title).slice(0,105).join('');
  const short = a && minutes !== 'none' && a.minutes > Number(minutes);
  const help = short ? 'This step takes ' + a.minutes + ' min. Trim it to fit or keep the full step.'
    : a ? a.done_condition : task ? sessionPrompt(minutes) : 'Start a question, or save a link to read later.';
  const more = [];
  let primary;
  if (a) {
    const trim = button('edit-action','Make smaller',`data-id="${a.id}"`,short?'primary':'quiet');
    const done = button('action-state','Mark done',`data-id="${a.id}" data-state="done"`,short?'quiet':'primary');
    primary = short ? trim : done;
    if (short) more.push(`<p>${esc(a.done_condition)}</p>`);
    if (a.why) more.push(`<p>${esc(a.why)}</p>`);
    more.push(short ? done : trim,
      button('action-state','Pause',`data-id="${a.id}" data-state="paused"`,'quiet'),
      button('outcome','Record outcome',`data-action-id="${a.id}" data-project-id="${a.project_id||''}" data-item-id="${a.item_id||''}"`,'quiet'),
      button('action-state','Drop',`data-id="${a.id}" data-state="dropped"`,'quiet danger'));
    if (a.thread_id) more.push(`<a href="/threads/${a.thread_id}">Open question</a>`);
    if (a.item_id) more.push(`<a href="/items/${a.item_id}">Open source</a>`);
    if (a.project_id) more.push(`<a href="/projects/${a.project_id}">Open project</a>`);
  } else if (t) {
    primary = `<a class="button primary" href="/threads/${t.id}">Continue <span aria-hidden="true">→</span></a>`;
  } else if (source) {
    primary = `<a class="button primary" href="/items/${source.id}">Read source <span aria-hidden="true">→</span></a>`;
    more.push(button('feedback','Not now',`data-id="${source.id}" data-value="not_now"`,'quiet'));
  } else {
    primary = button('new-thread','Start a question','','primary');
  }
  if (t) {
    if (a && a.thread_id !== t.id) more.push(`<a href="/threads/${t.id}">Resume ${esc(label(t))}</a>`);
    if (t.summary || t.last_question) more.push(`<p>${esc(t.summary || t.last_question)}</p>`);
    for (const q of t.open_questions || []) more.push(`<p>${esc(q.body || q)}</p>`);
  }
  if (task) more.push(button('new-thread','New question','','quiet'));
  if (!a) more.push(button('new-action','Choose an action','','quiet'));
  return `<div class="focus-copy">
    <h1 dir="auto" class="${/\p{Script=Han}/u.test(compactTitle)?'cjk':''}">${esc(compactTitle)}${compactTitle!==title?'…':''}</h1>
    ${compactTitle!==title?`<details><summary>Full title</summary><p dir="auto">${esc(title)}</p></details>`:''}
    <p class="brief" aria-live="polite" dir="auto">${esc(help)}</p>
    <div class="focus-actions">${primary}
      <details><summary>More options</summary><div class="extras">${more.join('')}</div></details>
    </div>
  </div><img src="/static/shore.svg" class="shore" alt="" draggable="false" width="480" height="300">`;
}

function readingRow(i, allowSnooze=true) {
  return `<div class="reading-row">
    <a class="reading-title" href="/items/${i.id}" dir="auto">${esc(label(i))}</a>
    ${allowSnooze ? button('feedback','Not now',`data-id="${i.id}" data-value="not_now" title="Hide from Today for one week"`,'quiet compact')
      : `<span class="kind">${esc(i.kind || 'note')}</span>`}
    </div>`;
}

async function renderToday() {
  const oldReview = $('#review-form');
  const wasOpen = oldReview?.closest('details')?.open;
  const d = await api('/api/today');
  current = d;
  const minutes = sessionMinutes();
  const dateText = new Date().toLocaleDateString('en-US', {weekday:'long',month:'long',day:'numeric'});
  const list = (d.candidates || []).slice(d.next_action || d.continue_thread ? 0 : 1,3)
    .filter(i=>i.id!==d.next_action?.item_id);
  const latest = d.recent_outcomes?.[0];
  const review = {...d.review, ...(oldReview ? formData(oldReview) : {})};
  $('#main').innerHTML = `<div class="dayline"><time>${esc(dateText)}</time>
    <label><span>Time available</span>
      <select id="duration" aria-label="Time available">${['5','20','30','60','none'].map(v=>
        `<option value="${v}" ${v===minutes?'selected':''}>${v==='none'?'Open ended':v+' min'}</option>`).join('')}
      </select>
    </label></div>
    <div id="deadline-line"></div>
    <section class="focus">${renderFocus(d, minutes)}</section>
    ${list.length ? `<section aria-label="Suggested reading" class="reading">
      <div class="section-heading"><h2>From the library</h2><a href="/library">View all <span aria-hidden="true">↗</span></a></div>
      ${list.slice(0,2).map(i=>readingRow(i)).join('')}</section>` : ''}
    <div id="today-leads"></div>
    <div id="session-plan"></div>
    <details class="week" ${wasOpen?'open':''}><summary>Weekly review</summary>
      ${(d.projects || []).map(p=>`<p><a href="/projects/${p.id}">${esc(p.title)}</a></p>`).join('')}
      <form id="review-form">${area('results','What did you finish?',review.results || '')}
        ${area('pause','What can wait?',review.pause || '')}${area('next','What comes next?',review.next || '')}
        <button class="secondary">Save reflection</button>
      </form>
      ${latest && !review.dismiss_sharing ? `<div class="review-suggestion">
        ${button('new-draft','Draft from last outcome',`data-selected="${latest.id}" data-project-id="${latest.project_id||''}"`,'quiet compact')}
        ${button('dismiss-sharing','Dismiss','','quiet compact')}</div>` : ''}
    </details>`;
  $('#duration').addEventListener('change', e => {
    const value = e.target.value;
    try { localStorage.setItem('career-time', value); } catch { /* Use this page only. */ }
    $('.focus').innerHTML = window.discoveredFocus?.(d,value) || renderFocus(d, value);
    notify(value === 'none' ? 'Open-ended session' : 'Session set to ' + value + ' minutes');
  });
  $('#review-form').addEventListener('submit',async e => {
    e.preventDefault();
    await guarded(async () => {
      const p=await api('/api/profile');
      await api('/api/profile','PATCH',{revision:p.revision,review:{...p.review,...formData(e.target)}});
      notify('Reflection saved.');
    });
  });
  window.discoverHome?.();
  await guarded(async()=>window.renderPlan?.(d));
}

async function renderLibrary() {
  if(new URLSearchParams(location.search).get('view')==='discover' && window.renderDiscovery)return window.renderDiscovery();
  const q = new URLSearchParams(location.search);
  listPage = Number(q.get('page') || 1);
  const d = await api('/api/items?' + q.toString());
  current = d;
  const rows = arr(d).map(i => {
    const state = i.processing_state || i.processing_status || i.ai_status;
    const issue = i.retrieval_state==='failed' || i.retrieval_error
      ? 'Couldn’t read the link. Your original is saved. Open it to retry or add a passage.'
      : state==='failed' ? 'Processing failed. Open the saved item to retry.'
      : state==='retry_wait' ? 'Processing will retry automatically.' : '';
    const excerpt = [i.user_note,i.original_text,i.original_url]
      .find(v=>typeof v==='string' && v.trim() && !v.startsWith(label(i)))?.slice(0,240);
    return `<article class="library-row">
      <div><h3><a href="/items/${i.id}" dir="auto">${esc(label(i))}</a></h3>
        ${excerpt ? `<p class="truncated" dir="auto">${esc(excerpt)}</p>`:''}
        ${issue ? `<p class="problem">${esc(issue)}</p>` : ''}
      </div>
      <span class="kind">${esc(i.kind || 'note')}</span>
      <time>${date(i.captured_at || i.created_at)}</time>
    </article>`;
  });
  const hasFilter = q.get('q') || q.get('kind');
  const prev = listPage > 1, next = listPage * (d.page_size || 20) < d.total;
  $('#main').innerHTML = heading('Library','',status.karakeep_configured?button('karakeep','Import from Karakeep','','quiet compact'):'') +
    (window.libraryTabs?.(false)||'') +
    `<form class="searchbar" id="search-form">
      <label>Search your library<input type="search" name="q" value="${esc(q.get('q')||'')}" placeholder="Title, phrase or keyword"></label>
      ${select('kind','Kind',[['','All kinds'],'paper','repo','opportunity','product','idea','note'],q.get('kind')||'')}
      <button class="primary">Search</button>
    </form>
    <div class="library-results">${rows.join('') || (hasFilter ?
      '<p>No matches. <a href="/library">Clear search</a></p>' : '<p>Keep what you want to return to. <a href="/library?view=discover">Browse public leads →</a></p>'+button('capture','Save your first item'))}</div>
    ${prev || next ? `<div class="pagination">${prev?button('page','Previous',`data-page="${listPage-1}"`,'compact'):''}
    <span>Page ${listPage}</span>${next?button('page','Next',`data-page="${listPage+1}"`,'compact'):''}</div>`:''}`;
  $('#search-form').addEventListener('submit',e=>{
    e.preventDefault();
    location.href='/library?'+new URLSearchParams(formData(e.target));
  });
}
async function pickerItems(options={}) {
  const chosen=new Set(options.selected||[]), names=new Map(options.labels||[]), widgetId='picker-'+crypto.randomUUID();
  let project=options.projectId||'', page=1, query='', result, host, pending=false;
  const inputName=options.records?'selected_record_ids':'item_ids', max=options.max||10000;
  async function fetchPage(number,search) {
    const params=new URLSearchParams({page:String(number),page_size:'50',q:search});
    let path='/api/items';
    if(options.records){path='/api/records';if(project)params.set('project_id',project);}
    else if(project){path='/api/projects/'+encodeURIComponent(project)+'/records';params.set('kind','item');params.set('include_unassigned','true');}
    return api(path+'?'+params);
  }
  result=await fetchPage(page,query);
  function rows() {return arr(result).map(r=>{names.set(r.id,label(r));return `<label class="check"><input type="checkbox" name="${inputName}" value="${r.id}" ${chosen.has(r.id)?'checked':''}><span>${esc(label(r))}<small>${esc(r.kind||r.type)}</small></span></label>`;}).join('')||'<p class="small muted">No matching records. Try another search or explicitly link a source to this project.</p>';}
  function summary(){return `<p class="small">${chosen.size} selected · kept across pages and searches</p>${chosen.size?`<details><summary>Review selected records</summary>${[...chosen].map(id=>`<div class="picker-selected"><span>${esc(names.get(id)||'Saved selection '+id)}</span><button type="button" data-picker-remove="${id}" class="quiet compact" aria-label="Remove ${esc(names.get(id)||id)}">Remove</button></div>`).join('')}<button type="button" class="quiet compact" data-picker-clear>Clear selection</button></details>`:''}`;}
  function markup(){const renderedRows=rows();return `<div class="record-picker-widget" id="${widgetId}"><div class="picker-search"><label>Find records<input type="search" data-picker-query value="${esc(query)}" placeholder="Search all available pages"></label><button type="button" class="secondary compact" data-picker-search>Find</button></div><div class="picker-error form-error" role="alert"></div><div class="picker-summary">${summary()}</div><div class="record-picker">${renderedRows}</div><div class="pagination"><button type="button" data-picker-page="${page-1}" ${page===1?'disabled':''}>Previous</button><span>Page ${page} · ${result.total} records</span><button type="button" data-picker-page="${page+1}" ${page*(result.page_size||50)>=result.total?'disabled':''}>Next</button></div></div>`;}
  function updateSummary(){if(!host)return;$('.picker-summary',host).innerHTML=summary();}
  async function load(number,search){if(pending)return;pending=true;host.setAttribute('aria-busy','true');try{const fresh=await fetchPage(number,search);result=fresh;page=number;query=search;host.outerHTML=markup();host=document.getElementById(widgetId);bind();}catch(e){$('.picker-error',host).textContent=e.message;}finally{pending=false;host.removeAttribute('aria-busy');}}
  function bind(){host.addEventListener('change',e=>{const box=e.target.closest(`input[name="${inputName}"]`);if(!box)return;if(box.checked&&chosen.size>=max){box.checked=false;$('.picker-error',host).textContent=`Choose at most ${max} records.`;return;}box.checked?chosen.add(box.value):chosen.delete(box.value);updateSummary();});host.addEventListener('click',e=>{const control=e.target.closest('button');if(!control)return;if(control.hasAttribute('data-picker-search'))load(1,$('[data-picker-query]',host).value);else if(control.dataset.pickerPage)load(Number(control.dataset.pickerPage),query);else if(control.dataset.pickerRemove){chosen.delete(control.dataset.pickerRemove);const checkbox=$(`input[value="${control.dataset.pickerRemove}"]`,host);if(checkbox)checkbox.checked=false;updateSummary();}else if(control.hasAttribute('data-picker-clear')){chosen.clear();$$('input[type=checkbox]',host).forEach(x=>x.checked=false);updateSummary();}});$('[data-picker-query]',host).addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();load(1,e.target.value);}});}
  return {selected:chosen,markup:markup(),mount(){host=document.getElementById(widgetId);bind();},async setProject(id){project=id;await load(1,'');}};
}
async function renderProjects() {
  const [d,p] = await Promise.all([api('/api/projects'),api('/api/profile')]);
  current = d;
  const projects = arr(d);
  const active = projects.filter(x=>x.status==='active' && x.focus_rank>0)
    .sort((a,b)=>a.focus_rank-b.focus_rank).slice(0,p.focus_limit||2);
  const rest = projects.filter(x=>!active.includes(x));
  const row = project => `<article class="project-row">
    <div><h2><a href="/projects/${project.id}" dir="auto">${esc(project.title)}</a></h2>
      ${project.question ? `<p dir="auto">${esc(project.question)}</p>` : ''}
      ${project.status!=='active' ? `<small>${esc(project.status)}</small>` : ''}
    </div>
    ${button('edit-project','Edit',`data-id="${project.id}"`,'quiet compact')}
  </article>`;
  $('#main').innerHTML = heading('Projects','',button('new-project','New project','','primary')) +
    (active.length ? `<div class="section-heading"><h2>In focus</h2><a href="/settings">Set priorities</a></div>${active.map(row).join('')}`:'') +
    (rest.length ? `<details class="week" ${active.length?'':'open'}><summary>Other projects (${rest.length})</summary>${rest.map(row).join('')}</details>`:'') +
    (window.projectStarters?.()||'') + '<section id="deadlines"></section>';
  await window.projectDeadlines?.();
}
function captureUrlSources(item) {
  const rows=item.url_sources || [];
  if(!rows.length)return (item.urls||[]).length>1?'<p class="small muted">Multiple original links are saved. Retry processing to initialize independent link status for this older capture.</p>':'';
  return `<details ${rows.some(r=>r.state==='failed')?'open':''}><summary>Captured links · ${rows.length} distinct</summary>
    ${item.urls_truncated?'<p class="notice warning">The first 100 distinct links are processed. The complete original text remains above.</p>':''}
    ${rows.map(row=>`<section class="space-top"><p class="small link-wrap">${link(row.url)}</p><p class="small muted">${esc(row.state.replaceAll('_',' '))} · ${esc((row.coverage||'unavailable').replaceAll('_',' '))}</p>${row.last_error?`<p class="small error-box">${esc(row.last_error)}</p>`:''}${row.source_version_id?button('source','Inspect saved evidence',`data-id="${row.source_version_id}"`,'quiet compact'):''}${row.state==='failed'?button('retry-url','Retry this link',`data-id="${item.id}" data-url-id="${row.id}"`,'compact'):''}${row.state==='failed'&&row.source_version_id?'<p class="small muted">The previous successful version is still available.</p>':''}</section>`).join('')}
    <p class="small muted">Only saved passages supplied to a conversation can support its citations. Large captures may exceed the ten-source context limit.</p></details>`;
}
async function renderItem(id) {
  const i=await api('/api/items/'+id);current=i;const ai=i.classification || i.ai || i;
  $('#main').innerHTML=heading(label(i),'Saved '+date(i.captured_at||i.created_at),button('edit-item','Edit details',`data-id="${id}"`,'secondary')+button('refresh','Refresh','','quiet'))+
  `<div class="actions space-top">${button('item-question','Ask a question',`data-id="${id}"`,'primary')}${button('save-only','Just keep it',`data-id="${id}"`,'secondary')}${button('link-project','Add to projects',`data-id="${id}"`,'secondary')}${button('new-action','Choose a small action',`data-item-id="${id}"`,'quiet')}</div><div class="progress-strip">${processing(i)} · Source coverage: ${esc((i.content_coverage || 'not retrieved').replaceAll('_',' '))}</div>${i.retrieval_error?`<p class="notice warning">Source retrieval failed: ${esc(i.retrieval_error)}. Your original capture is saved. Add a passage or screenshot to discuss the content.</p>`:''}`+
  `<div class="detail-grid"><div class="stack"><section class="panel"><p class="eyebrow">${i.discovery_lead_id?'Saved listing':'Original'}</p>${i.discovery_lead_id?window.listingOrigins(i):''}${i.input_method==='dictation'?`<p class="notice warning">${esc(i.transcription_notice||'This is a system dictation transcript, not a verified verbatim recording.')}</p>`:''}${i.original_url?`<p class="link-wrap small">${link(i.original_url)}</p>`:''}${captureUrlSources(i)}<div class="text-content original">${esc(i.original_text || '(No text was submitted. The source or attachment is preserved below.)')}</div>${i.corrected_text?`<hr class="divider"><p class="eyebrow">YOUR CORRECTION · ORIGINAL UNCHANGED</p><div class="text-content">${esc(i.corrected_text)}</div>`:''}${i.capture_instruction?`<hr class="divider"><p class="eyebrow">YOUR FILING INSTRUCTION</p><p class="text-content">${esc(i.capture_instruction)}</p>${i.filing_state?`<p class="small muted">Filing: ${esc(({matched_explicit_project:'Linked to the project named in your instruction',instruction_saved_for_review:'Instruction preserved; review or choose a project',no_instruction:'No filing instruction'})[i.filing_state] || textValue(i.filing_state))}</p>`:''}`:''}${i.parent_capture_id?`<p class="small muted">Follow-up to capture: ${esc(i.parent_capture_id)}</p>`:''}${i.parent_item_id?`<p class="small"><a href="/items/${esc(i.parent_item_id)}">Open original capture</a></p>`:''}${i.child_item_ids?.length?`<details open><summary>Follow-up notes · originals preserved</summary>${i.child_item_ids.map((v,n)=>`<p class="small"><a href="/items/${esc(v)}">Open follow-up ${n+1}</a></p>`).join('')}</details>`:''}<details><summary>Source versions & paragraphs</summary>${(i.source_versions||[]).map(s=>`<div class="actions">${button('source',`${esc(s.coverage)} · ${date(s.created_at||s.fetched_at)}`,`data-id="${s.id}"`,'compact')}</div>`).join('')||'<p class="small muted">No extracted source yet. A URL alone is not evidence of having read it.</p>'}</details></section>`+
  `<section class="panel"><div class="section-heading" style="margin:0 0 14px"><h2>Your note</h2>${button('edit-item','Edit',`data-id="${id}"`,'quiet compact')}</div><p class="text-content">${esc(i.user_note||'No additional note.')}</p><details><summary>Original & edit history</summary>${button('revisions','View revisions',`data-id="${id}"`,'compact')}</details></section>`+
  `<section class="panel"><h2>Attachments</h2>${(i.attachments||[]).map(a=>`<div class="attachment"><a href="/api/attachments/${a.id}">${esc(a.filename||label(a))}</a><span class="small muted">${Math.ceil((a.size||0)/1024)} KB</span></div>${a.mime?.startsWith('image/') || /\.(png|jpe?g|gif|webp|heic|heif)$/i.test(a.filename||'')?'<p class="small muted">Screenshot saved · not parsed. No OCR has been applied.</p>':window.audioTools?.(a)||'<p class="small muted">Attachment saved · not parsed. Its original file is preserved.</p>'}`).join('')||'<p class="small muted">Keep a screenshot, paper, or voice recording alongside the original.</p>'}<form id="attachment-form"><label>Add a file<input name="file" type="file" required></label><button class="secondary compact">Upload attachment</button><p class="form-error" role="alert"></p></form></section>`+
  `<section><div class="section-heading"><h2>Conversations</h2>${button('item-question','New question',`data-id="${id}"`,'quiet compact')}</div>${threadList(i.threads)}</section><section><div class="section-heading"><h2>Actions & outcomes</h2>${button('outcome','Record outcome',`data-item-id="${id}"`,'quiet compact')}</div><div class="stack">${(i.actions||[]).map(actionCard).join('')}${(i.outcomes||[]).map(outcomeCard).join('')||'<p class="small muted">An observation is enough. No need to set a next step.</p>'}</div></section></div>`+
  `<aside class="stack"><section class="panel ai-derived"><p class="eyebrow">AI summary</p><p class="text-content">${esc(ai.summary||i.summary||(status.llm_mode==='disabled'?'Local AI is disabled. Your capture is safely saved.':'No generated summary yet. Your original is already saved.'))}</p>${(ai.tags||i.tags||[]).length?`<details><summary>Suggested tags</summary><p>${(ai.tags||i.tags).map(t=>esc(t)).join(', ')}</p></details>`:''}${ai.unknowns?.length?`<p class="small"><strong>Unknown:</strong> ${esc(textValue(ai.unknowns))}</p>`:''}${ai.project_suggestions?.length?`<p class="small">Suggested topics: ${esc(textValue(ai.project_suggestions))}</p>`:''}${button('retry-item','Retry processing',`data-id="${id}"`,'compact')}</section>`+
  `<section class="panel"><h2>Suggestions</h2><p class="small muted">Not now hides this item for a week.</p>${feedbackButtons(id)}</section>`+
  `${i.kind==='opportunity'?`<section class="panel"><h2>Opportunity details</h2><p class="small muted">Unknown stays unknown. These fields do not imply verified eligibility.</p>${Object.entries(i.opportunity||{}).filter(([,v])=>v).map(([k,v])=>`<p class="small"><strong>${esc(k.replaceAll('_',' '))}:</strong> ${esc(textValue(v))}</p>`).join('')}${button('opportunity','Edit opportunity',`data-id="${id}"`,'secondary compact')}</section>`:''}<details ${(i.jobs||[]).some(j=>['failed','retry_wait'].includes(j.state))?'open':''}><summary>Processing</summary>${jobList(i.jobs || [])}</details></aside></div>`;
  $('#attachment-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.target,b=$('button',f);b.disabled=true;try {await api('/api/items/'+id+'/attachments','POST',new FormData(f));notify('Attachment saved.');await renderItem(id);}catch(err){$('.form-error',f).textContent=err.message;}finally{b.disabled=false;}});
}
function threadList(threads) {return threads?.length?`<div class="record-list">${threads.map(t=>`<article><h3><a href="/threads/${t.id}">${esc(label(t))}</a></h3><p class="small muted">${date(t.updated_at||t.created_at)} · Continue with saved context</p></article>`).join('')}</div>`:empty('No conversation yet.','Start with the part you want to understand.');}
async function renderProject(id) {
  const p = await api('/api/projects/' + id);
  current = p;
  const args = `data-project-id="${id}"`;
  const group = (title, records, action, body) => `<details class="week project-section">
    <summary>${title} (${records?.length || 0})</summary>
    <div class="actions">${action}</div>${body}
  </details>`;
  const actions = p.actions || [];
  const upcoming = ['accepted','proposed','paused'].flatMap(state=>actions.filter(a=>a.state===state));
  const history = actions.filter(a=>['done','dropped'].includes(a.state));
  const draftList = (p.drafts || []).map(d => `<article class="project-row">
    <div><h3>${esc(d.title || d.format || 'Draft')}</h3>
      <span class="small muted">${esc(d.state || 'draft')} · ${date(d.updated_at)}</span>
      <p class="truncated">${esc(d.body?.split('## AI-organized draft').at(-1).trim().slice(0,160) || 'No draft text yet.')}</p>
      ${['failed','retry_wait'].includes(d.processing_state)?'<p class="problem">Generation needs attention. Check background jobs in Settings.</p>':''}
    </div>
    ${button('edit-draft','Open draft',`data-id="${d.id}"`,'quiet compact')}
  </article>`).join('');
  $('#main').innerHTML = heading(p.title,p.question,button('edit-project','Edit project',`data-id="${id}"`,'secondary')) +
    (p.status && p.status!=='active' ? `<p class="muted">${esc(p.status)}</p>` : '') +
    (p.success_condition ? `<p class="brief" dir="auto">${esc(p.success_condition)}</p>` : '') +
    (p.why ? `<details><summary>Purpose</summary><p class="text-content">${esc(p.why)}</p></details>` : '') +
    `<div class="section-heading"><h2>Actions</h2>${button('new-action','Choose an action',args,'secondary compact')}</div>
     <div class="stack">${upcoming.map(actionCard).join('') || '<p class="small muted">No current actions.</p>'}</div>` +
    (history.length ? `<details><summary>Past actions (${history.length})</summary>${history.map(actionCard).join('')}</details>` : '') +
    '<div id="project-evidence"></div><details class="week" id="compare-sources"><summary>Compare evidence</summary></details>' +
    group('Sources', p.items, button('project-sources','Link library items',`data-id="${id}"`,'secondary compact'),
      (p.items || []).map(i=>readingRow(i,false)).join('')) +
    group('Conversations',p.threads,button('new-thread','Ask a question',args,'secondary compact'),
      (p.threads?.length ? threadList(p.threads) : '') +
      (p.open_questions?.length ? `<h3>Open questions</h3>${p.open_questions.map(q=>`<p>${esc(q.body||q)}</p>`).join('')}` : '')) +
    group('Outcomes',p.outcomes,button('outcome','Record an outcome',args,'secondary compact'),
      (p.outcomes || []).map(outcomeCard).join('')) +
    group('Drafts',p.drafts,button('new-draft','Create a draft',args,'secondary compact'),draftList);
  await guarded(async()=>window.renderEvidence?.(p));
  await guarded(async()=>window.mountComparison?.(p));
}
function citations(c) {return (c||[]).map((v,n)=>button('source',`[${n+1}] ${esc(v.paragraph_id)} · “${esc(v.quote || v.excerpt || '')}”`,`data-id="${v.source_version_id}" data-paragraph="${esc(v.paragraph_id)}"`,'citation')).join('');}
function messageCard(m) {return `<article class="message ${esc(m.role)}" id="message-${m.id}"><div class="meta">${badge(m.role==='user'?'your question':m.role==='external_assistant'?'external assistant':'local AI',m.role==='user'?'neutral':'')}<span>${date(m.created_at)}</span>${m.question_state?badge(m.question_state,'neutral'):''}</div><div class="text-content">${esc(m.body)}</div>${m.coverage?`<p class="small muted space-top">Source coverage: ${esc(textValue(m.coverage))}</p>`:''}${citations(m.citations)}${m.uncertainties?.length?`<p class="small muted">Unconfirmed: ${esc(textValue(m.uncertainties))}</p>`:''}${m.understanding?`<p class="small space-top"><strong>Your understanding:</strong> ${esc(m.understanding)}</p>`:''}${m.remaining_questions?`<p class="small"><strong>Still open:</strong> ${esc(m.remaining_questions)}</p>`:''}${m.basis?`<p class="small"><strong>Checked against:</strong> ${esc(m.basis)}</p>`:''}<div class="actions">${m.role==='user'?button('question-state','Understanding & status',`data-id="${m.id}"`,'quiet compact'):button('feedback','Useful',`data-id="${m.id}" data-value="useful"`,'quiet compact')}</div>${m.suggested_check?`<p class="small muted">Suggested check: ${esc(m.suggested_check.description || textValue(m.suggested_check))}${m.suggested_check.minutes ? ' · '+esc(m.suggested_check.minutes)+' minutes' : ''}</p>`:''}</article>`;}
async function renderThread(id) {
  const t=await api('/api/threads/'+id);current=t;
  $('#main').innerHTML=heading(t.title || 'Conversation','',`<a href="/api/threads/${id}/context" class="button secondary compact" download>Export context pack</a>`)+
  `<div class="toolbar">${t.project_id?`<a class="button quiet compact" href="/projects/${t.project_id}">Back to project</a>`:''}${(t.item_ids||[]).map(i=>`<a class="button quiet compact" href="/items/${i}">Selected source</a>`).join('')}${button('new-action','Choose a small action',`data-thread-id="${id}" data-project-id="${t.project_id||''}" data-item-id="${t.item_ids?.[0]||''}"`,'compact')}${button('outcome','Record an outcome',`data-project-id="${t.project_id||''}" data-item-id="${t.item_ids?.[0]||''}"`,'compact')}${button('external-answer','Paste external answer',`data-id="${id}"`,'quiet compact')}${button('refresh','Refresh','','quiet compact')}</div>`+
  (status.llm_mode==='disabled'?'<p class="notice warning space-top">Local AI is disabled. Questions and reflections are still saved. You can export context to another assistant and paste its answer back.</p>':'<p class="notice space-top">Answers use your selected sources and this project’s context. Check the cited passage before relying on a claim.</p>')+
  `<div id="messages" class="chat"></div>
  <details id="thread-processing" hidden><summary>Processing</summary><div></div></details>
  <div id="thread-refresh-error" role="status"></div>
  <form id="message-form" class="chat-compose"><label>Your question<textarea name="body" required placeholder="What does this mean? What am I missing?"></textarea></label>
    <div class="form-error" role="alert"></div>
    <div class="form-actions"><span class="small muted">Your question saves before AI processing.</span><button class="primary">Save question${status.llm_mode==='disabled'?'':' & ask'}</button></div></form>
  <section class="thread-steps"><div class="section-heading"><h2>Next steps</h2></div><div class="stack" id="thread-actions"></div></section>`;
  showThread(t);
  $('#message-form').addEventListener('submit',async e=>{
    e.preventDefault();
    const form=e.currentTarget, submit=$('button',form), input=form.elements.body;
    const body=input.value;
    submit.disabled=true;
    $('.form-error',form).textContent='';
    try {
      await api('/api/threads/'+id+'/messages','POST',{body,role:'user'});
      if(input.value===body)input.value='';
      notify('Question saved. '+(status.llm_mode==='disabled'?'AI is disabled.':'Answer queued.'));
      await updateThread(id);
    } catch(err) {
      $('.form-error',form).textContent=err.message;
    } finally {submit.disabled=false;}
  });
  pollTimer=setInterval(()=>updateThread(id,true),5000);
}

// Keep existing nodes for unchanged records, including focus, selections and nested scroll.
function syncRows(container, records, card, placeholder, polling) {
  const rows = new Map([...container.children].map(row=>[row.dataset.key,row]));
  const selection = window.getSelection();
  const items = records.length ? records : [{id:'empty'}];
  items.forEach((record,index)=>{
    const html = records.length ? card(record) : placeholder;
    let row = rows.get(record.id);
    rows.delete(record.id);
    if (row && row.markup === html && container.children[index] === row) return;
    if (polling && row && (row.contains(document.activeElement) ||
        (!selection.isCollapsed && selection.containsNode(row,true)))) return;
    if (!row || row.markup !== html) {
      const template = document.createElement('template');
      template.innerHTML = html;
      const next = template.content.firstElementChild;
      next.dataset.key = record.id;
      next.markup = html;
      if (row) row.replaceWith(next);
      row = next;
    }
    if (container.children[index] !== row) container.insertBefore(row,container.children[index] || null);
  });
  rows.forEach(row=>row.remove());
}

function showThread(t,polling=false) {
  const visible = node => {
    const rect=node.getBoundingClientRect();
    return rect.bottom>0 && rect.top<innerHeight;
  };
  const anchor = polling && (document.activeElement.closest('#message-form, .message, .next-action') ||
    $$('#messages .message, #message-form, #thread-actions .next-action').find(visible));
  const top = anchor && visible(anchor) ? anchor.getBoundingClientRect().top : null;
  current=t;
  syncRows($('#messages'),t.messages || [],messageCard,
    empty('What would you like to understand?','A question can be one sentence, in any language.'),polling);
  syncRows($('#thread-actions'),t.actions || [],actionCard,'<p class="small muted">No proposed action.</p>',polling);
  const details=$('#thread-processing'), jobs=t.jobs || [];
  const problem=jobs.find(j=>['failed','retry_wait'].includes(j.state));
  const busy=jobs.some(j=>['queued','running'].includes(j.state));
  details.hidden=!jobs.length;
  const summary=$('summary',details);
  const title=problem?'Processing needs attention':busy?'Answer pending':'Processing history';
  if (summary.textContent!==title) {
    summary.textContent=title;
    if(problem)details.open=true;
  }
  syncRows($('div',details),jobs,job=>jobList([job]),'<p>No processing history.</p>',polling);
  $('#thread-refresh-error').replaceChildren();
  if (top!==null && anchor.isConnected) {
    const delta=anchor.getBoundingClientRect().top-top;
    if (Math.abs(delta)>1) window.scrollBy(0,delta);
  }
}

let threadRequest;
async function updateThread(id,polling=false) {
  // A manual refresh or a completed save takes precedence over a slower poll.
  if (polling && threadRequest) return;
  const token=threadRequest={};
  try {
    const t=await api('/api/threads/'+id);
    if (token===threadRequest && $('#messages') && !(polling && $('#dialog').open)) showThread(t,polling);
  } catch(err) {
    const region=$('#thread-refresh-error');
    if (token!==threadRequest || !region || region.childElementCount) return;
    region.innerHTML=`<p class="notice warning">Could not refresh this conversation. Your draft is still here.
      ${button('refresh','Retry','','compact')}</p>`;
  } finally {
    if (token===threadRequest) threadRequest=null;
  }
}
function jobList(jobs) {return jobs.length?jobs.map(j=>`<div class="job-row"><div class="meta">${badge(j.state,['failed','retry_wait'].includes(j.state)?'warning':'neutral')}<span>${esc(j.kind)} · attempt ${esc(j.attempts||0)}</span></div>${j.error?`<p class="small muted space-top">${esc(typeof j.error==='object'?JSON.stringify(j.error):j.error)}</p>`:''}${['failed','retry_wait'].includes(j.state)?button('retry-job','Retry',`data-id="${j.id}"`,'compact space-top'):''}</div>`).join(''):'<p class="small muted">No pending processing shown.</p>';}
function inboxReport(inbox) {
  if(!inbox || !Object.keys(inbox).length)return '<p class="small muted">No importer scan report yet. Start the worker and refresh this page.</p>';
  if(inbox.error)return `<p class="error-box">${esc(inbox.error)}</p>`;
  return `<p class="small muted">Last scan: ${esc(inbox.scanned_at ? new Date(inbox.scanned_at).toLocaleString() : 'Not scanned')}</p><p class="small">${esc(inbox.imported||0)} imported · ${esc(inbox.duplicates||0)} already received · ${esc(inbox.scanned||0)} scanned</p>${inbox.pending?.length?`<details open><summary>${inbox.pending.length} waiting for attachments</summary>${inbox.pending.map(v=>`<p class="small link-wrap"><strong>${esc(v.file)}</strong><br>${esc(v.error)}</p>`).join('')}</details>`:''}${inbox.errors?.length?`<details open><summary>${inbox.errors.length} import errors</summary>${inbox.errors.map(v=>`<p class="small link-wrap"><strong>${esc(v.file)}</strong><br>${esc(v.error)}</p>`).join('')}</details>`:''}<p class="small muted">Inbox originals are retained. Incomplete captures are retried after files arrive.</p>`;
}
async function renderSettings() {
  const [p,j,svc]=await Promise.all([api('/api/profile'),api('/api/jobs'),api('/api/status')]);status=svc;current=p;
  $('#main').innerHTML=heading('Settings','Only your explicit edits change your long-term goals.')+
  `<div class="detail-grid"><section class="panel"><h2>Your direction</h2><form id="profile-form">${area('goals','Goals',p.goals)}${area('values','What matters to you',p.values)}${area('interests','Interests',p.interests)}${area('constraints','Constraints',p.constraints)}<div class="form-grid">${field('time_budget','Time budget (minutes per week)',p.time_budget || 0,'number','min="0"')}${field('focus_limit','Visible focus projects',p.focus_limit || 2,'number','min="1" max="10"')}</div>${field('timezone','Timezone',p.timezone||'America/Vancouver')}<p class="form-error" role="alert"></p><div class="actions"><button class="primary">Save profile</button>${button('revisions','View edit history',`data-id="${p.id}"`,'quiet')}</div><p class="small muted space-top">Revision ${p.revision}. Conflicting edits are rejected so another tab cannot silently overwrite your changes.</p></form></section><aside class="stack"><section class="panel"><h2>Workspace services</h2><div class="status-grid"><div><small>Local AI</small>${esc(status.llm_mode==='disabled'?'Disabled':status.model||'Ollama')}</div><div><small>Capture inbox</small>${status.inbox_configured?'Configured':'Not configured'}</div><div><small>Karakeep</small>${status.karakeep_configured?'Configured':'Not configured'}</div><div><small>Private storage</small>${status.hosted?'Hosted PostgreSQL':'On this Mac'}</div></div><p class="small muted space-top">${status.hosted?'Hosted services use this account. Local AI requires a separate private connection.':'Your Mac runs this workspace. Public sources can refresh independently of Karakeep.'}</p>${status.karakeep_configured?button('karakeep','Import Karakeep bookmarks','','secondary compact'):''}</section><section class="panel"><h2>Take your work with you</h2><p class="small muted">Exports contain private records. Keep them somewhere you trust.</p><div class="actions"><a class="button secondary compact" href="/api/export" download>Export JSON</a><a class="button secondary compact" href="/api/export?format=markdown" download>Export Markdown</a></div><p class="small muted space-top">${status.hosted?'A full PostgreSQL backup also includes your original attachments.':'A full backup includes your original attachments. See the backup guide in README.md.'}</p></section>${status.hosted?'':`<section class="panel"><h2>Mac inbox</h2>${inboxReport(status.inbox)}</section>`}<section class="panel"><h2>Me-OS on iPhone</h2>
    <p>Use the same workspace login and HTTPS address on your phone.</p>
    <p><a href="/capture/setup">Set up one-tap sharing from LinkedIn and RedNote →</a></p>
    <details><summary>Add to Home Screen</summary>
      <p>In Safari, open Today and choose Share → Add to Home Screen. Turn on Open as Web App if offered, then tap Add.</p>
    </details>
    <details><summary>Capture while your Mac sleeps</summary>
      <p>${status.hosted?'Use the quick capture shortcut to send links and text directly to this server. Save a local copy first if your connection is unreliable.':'Use the Shortcuts 存入我的库 or 语音记一笔 to save to CareerInbox. Check the Mac inbox after sync. Live browsing and answers require an awake Mac.'}</p>
    </details></section></aside></div><section id="public-sources"></section><section class="panel space-top"><div class="section-heading" style="margin-top:0"><h2>Background jobs</h2>${button('refresh','Refresh','','quiet compact')}</div>${jobList(arr(j))}</section>`;
  window.sourceSettings?.();
  $('#profile-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.target,b=$('button[type=submit],button.primary',f);b.disabled=true;try {const v=formData(f);v.time_budget=Number(v.time_budget);v.focus_limit=Number(v.focus_limit);await api('/api/profile','PATCH',{...v,revision:p.revision});notify('Profile updated.');await renderSettings();}catch(err){$('.form-error',f).textContent=err.message;}finally{b.disabled=false;}});
}
async function captureDialog() {
  const key=crypto.randomUUID();let saved=null;const uploadedFiles=new Set();
  formDialog('Capture',field('title','Title · optional')+field('original_url','Source URL · optional','','url')+area('original_text','Your original text','', 'placeholder="An idea, a passage, or a bilingual note. Keep it in your own words."')+area('user_note','Additional note · optional')+field('capture_instruction','Filing instruction · optional','','text','placeholder="e.g. Put this with AI safety opportunities; no task yet"')+`<label>Attachments · optional<input type="file" name="attachments" multiple></label>`,async(v,f)=>{
    const files=[...$('[name=attachments]',f).files];delete v.attachments;
    if (!files.length && !v.original_text.trim() && !v.original_url.trim()) throw new Error('Add text, a link or an attachment to save.');
    if(!saved) {
      if(files.length){const fd=new FormData();fd.append('file',files[0]);for(const [k,value] of Object.entries(v))fd.append(k,value);saved=await api('/api/items/upload','POST',fd,{'Idempotency-Key':key});uploadedFiles.add(files[0]);}
      else saved=await api('/api/items','POST',v,{'Idempotency-Key':key});
    }
    for(const file of files){if(uploadedFiles.has(file))continue;const fd=new FormData();fd.append('file',file);try{await api('/api/items/'+saved.id+'/attachments','POST',fd);uploadedFiles.add(file);}catch(e){throw new Error('Your item is saved. Attachment failed: '+e.message+'. Retry uploads on the saved item; your original will not be lost. Item: '+saved.id);}}
    closeDialog();notify((status.hosted?'Saved. ':'Saved on this Mac. ')+(status.llm_mode==='disabled'?'AI is disabled.':'Processing will follow.'));location.href='/items/'+saved.id;
  },'Save to library','Paste the whole RedNote or LinkedIn share text; links are detected without changing your words. <a href="/capture">Quick capture page</a> · <a href="/capture/setup">Set up one-action sharing</a>');
}
async function projectDialog(id) {
  const p=id?await api('/api/projects/'+id):{};
  formDialog(id?'Edit project':'Make room for a question',field('title','Project name',p.title||'','text','required')+area('question','What do you want to find out?',p.question||'')+area('why','Why does it matter?',p.why||'')+area('success_condition','What would enough look like?',p.success_condition||'')+`<div class="form-grid">${select('status','Status',['active','paused','done'],p.status||'active')}${field('focus_rank','Focus priority (0 = shelf, 1 = main)',p.focus_rank||0,'number','min="0"')}</div>`,async v=>{v.focus_rank=Number(v.focus_rank);const r=await api('/api/projects'+(id?'/'+id:''),id?'PATCH':'POST',v);closeDialog();notify('Project saved.');location.href='/projects/'+r.id;},'Save project');
}
async function itemDialog(id) {
  const i=await api('/api/items/'+id);
  formDialog('Edit saved details',field('title','Title',i.title||'')+select('kind','Kind',['paper','repo','opportunity','product','idea','note'],i.kind||'note')+area('user_note','Your additional note',i.user_note||'')+area('corrected_text','Correction · optional; original is preserved',i.corrected_text||''),async v=>{await api('/api/items/'+id,'PATCH',v);closeDialog();notify('Changes saved with revision history.');await render();},'Save revision');
}
async function linkProject(id) {
  const [i,projects]=await Promise.all([api('/api/items/'+id),api('/api/projects')]);
  if(!arr(projects).length){notify('Create a project first, then link this source.');return projectDialog();}
  formDialog('Add to projects',arr(projects).map(p=>`<label class="check"><input type="checkbox" name="project_ids" value="${p.id}" ${(i.project_ids||[]).includes(p.id)?'checked':''}><span>${esc(p.title)}<small>${esc(p.question)}</small></span></label>`).join(''),async(_,f)=>{await api('/api/items/'+id,'PATCH',{project_ids:new FormData(f).getAll('project_ids')});closeDialog();notify('Project links saved.');await render();});
}
async function projectSources(id) {
  const p=await api('/api/projects/'+id),linked=new Set((p.items||[]).map(i=>i.id));
  const picker=await pickerItems({selected:[...linked],labels:(p.items||[]).map(i=>[i.id,label(i)])});
  formDialog('Link library sources',`<p class="form-help">Selections stay checked across pages. Linking is an explicit permission to use a source in this project.</p>${picker.markup}`,async()=>{for(const itemId of new Set([...linked,...picker.selected])){if(picker.selected.has(itemId)!==linked.has(itemId)){const detail=await api('/api/items/'+itemId);const ids=new Set(detail.project_ids||[]);picker.selected.has(itemId)?ids.add(id):ids.delete(id);await api('/api/items/'+itemId,'PATCH',{project_ids:[...ids]});}}closeDialog();notify('Sources linked.');await render();});picker.mount();
}
async function threadDialog(projectId='',itemId='') {
  const projects=await api('/api/projects');const picker=await pickerItems({projectId,selected:itemId?[itemId]:[],max:10});let created=null;
  formDialog('Start with a question',field('title','Conversation title','','text','placeholder="What would you like to understand?"')+select('project_id','Project · optional',[['','No project'],...arr(projects).map(p=>[p.id,p.title])],projectId)+`<p class="form-help">Use up to ten sources. Unassigned sources may be explicitly selected. Sources belonging only to another project must first be linked here through Add to projects.</p>${picker.markup}`+area('question','Your question · optional'),async(v)=>{if(!created)created=await api('/api/threads','POST',{title:v.title||v.question?.slice(0,90)||'A question to explore',project_id:v.project_id||null,item_ids:[...picker.selected]});if(v.question)await api('/api/threads/'+created.id+'/messages','POST',{body:v.question,role:'user'});closeDialog();location.href='/threads/'+created.id;},'Start conversation');picker.mount();$('#modal-form [name=project_id]').addEventListener('change',e=>picker.setProject(e.target.value));
}
async function actionDialog(refs={},id='') {
  let a={};if(id){const actions=await api('/api/actions');a=arr(actions).find(a=>a.id===id);if(!a)throw new Error('Action not found. Refresh and try again.');}
  const projects=await api('/api/projects');
  formDialog(id?'Make this step fit':'Choose one small action',field('description','What will you do?',a.description||'','text','required')+`<div class="form-grid">${field('minutes','Estimated minutes',a.minutes||15,'number','required min="1" max="480"')}${!id?select('state','Commitment',[['proposed','Keep as a proposal'],['accepted','Accept as my next step']],'proposed'):''}</div>`+area('done_condition','Done when…',a.done_condition||'','required')+(id ? (a.why ? `<p>${esc(a.why)}</p>` : '') : field('why','Why try this? · optional'))+(!id?select('project_id','Project · optional',[['','No project'],...arr(projects).map(p=>[p.id,p.title])],refs.project_id||''):''),async v=>{v.minutes=Number(v.minutes);if(!id){v={...v,project_id:v.project_id||null,item_id:refs.item_id||null,thread_id:refs.thread_id||null};}await api('/api/actions'+(id?'/'+id:''),id?'PATCH':'POST',v);closeDialog();notify(id?'Action updated.':'Action saved. Only accepted actions appear on Today.');await render();},id?'Save smaller step':'Save action','You can pause or drop this later. A saved source does not create a task.');
}
async function outcomeDialog(refs={}) {
  const projects=await api('/api/projects');
  formDialog('Leave a trace of what happened',area('body','What did you try or notice?','','required')+select('project_id','Project · optional',[['','No project'],...arr(projects).map(p=>[p.id,p.title])],refs.project_id||'')+field('artifact_url','Artifact or work link · optional','','url')+`<details><summary>Add a reflection · optional</summary><div>${area('learned','What changed in your understanding?')}${area('stuck','What felt stuck?')}${area('remaining_questions','What questions remain?')}${field('worth_continuing','Is this worth continuing?')}</div></details>`,async v=>{await api('/api/outcomes','POST',{...v,project_id:v.project_id||null,action_id:refs.action_id||null,item_id:refs.item_id||null});closeDialog();notify('Outcome saved. This session can end here.');await render();},'Save outcome · no next step');
}
async function questionState(id) {
  const m=(current.messages||[]).find(m=>m.id===id);if(!m)return;
  formDialog('Your understanding',select('question_state','Question status',[['open','Open'],['discussed','Discussed'],['checked','Checked by me'],['parked','Parked']],m.question_state||'open')+area('understanding','How do you understand it now?',m.understanding||'')+area('basis','What did you check against? · required for checked',m.basis||'')+area('remaining_questions','What is still unresolved?',m.remaining_questions||''),async v=>{if(v.question_state==='checked'&&!v.basis.trim())throw new Error('Add an explanation, experiment, artifact, or judgment that supports marking this checked.');await api('/api/messages/'+id,'PATCH',v);closeDialog();notify('Understanding saved.');await updateThread(current.id);});
}
async function sourceDialog(id,paragraph='') {
  const s=await api('/api/sources/'+id);
  dialog('Saved source version',`<p class="meta">${badge(s.coverage||'unknown','neutral')}<span>${date(s.fetched_at||s.created_at)}</span></p><p class="source-title">${esc(s.id)}</p>${s.url?`<p class="small link-wrap">${link(s.url)}</p>`:''}<p class="small muted">This preserved version is the evidence the answer cited.</p><div>${(s.paragraphs||[]).map(p=>`<div class="source-paragraph ${p.id===paragraph?'highlight':''}" ${p.id===paragraph?'id="cited-paragraph"':''}><small>${esc(p.id)}</small><br>${esc(p.text)}</div>`).join('')||`<div class="text-content">${esc(s.text)}</div>`}</div>`);
  $('#cited-paragraph')?.scrollIntoView({block:'center'});
}
async function opportunityDialog(id) {
  const i=await api('/api/items/'+id),o=i.opportunity||{};
  formDialog('Opportunity · known facts only',field('organizer','Organizer',o.organizer||'')+field('official_url','Official URL',o.official_url||'','url')+field('deadline','Deadline (include date and time)',o.deadline||'')+field('timezone','Deadline timezone',o.timezone||'')+area('eligibility','Eligibility',o.eligibility||'')+area('funding','Funding',o.funding||'')+field('last_verified_at','Last verified (ISO date/time)',o.last_verified_at||'')+area('evidence','Official evidence / source and coverage',o.evidence||''),async v=>{await api('/api/items/'+id,'PATCH',{opportunity:v});closeDialog();notify('Opportunity fields saved.');await render();},'Save details','Leave unknown fields empty. A social post is not verification by the organizer.');
}
async function newDraft(projectId='',selected='') {
  const projects=await api('/api/projects');
  if(!projectId){
    if(!arr(projects).length){notify('Create a project to keep your sharing drafts with their work.');return projectDialog();}
    formDialog('Choose a project for the draft',select('project_id','Project',arr(projects).map(p=>[p.id,p.title])),async v=>{closeDialog();await newDraft(v.project_id,selected);},'Choose project');return;
  }
  const picker=await pickerItems({projectId,records:true,selected:selected?[selected]:[],max:30});
  formDialog('Create a sharing draft',select('format','Format',[['short','Short learning note · 150–300 Chinese characters / concise English'],['blog','Technical blog / LessWrong outline'],['youtube','YouTube · 2–4 minute outline'],['podcast','Podcast / interview outline']],'short')+field('short_length','Short-note length · Chinese characters / English words (optional)','','number','min="100" max="1000" placeholder="Default: 150–300 Chinese characters / concise English"')+`<label>Allow these records only<small>No other profile, chats, or sources will be read.</small></label>${picker.markup}`+select('mode','Draft method',[['manual','Write it myself'],['ai','Generate with local AI']],'manual')+area('body','Your draft · for manual mode','','placeholder="What I thought → what I tried → what I observed → what remains uncertain."'),async(v,f)=>{const ids=[...picker.selected];if(!ids.length)throw new Error('Choose at least one record to support your draft.');if(v.mode==='ai'&&status.llm_mode==='disabled')throw new Error('Local AI is disabled. Choose “Write it myself” or configure Ollama.');const payload={project_id:projectId,format:v.format,selected_record_ids:ids};if(v.format==='short'&&v.short_length)payload.short_length=Number(v.short_length);if(v.mode==='manual'){if(!v.body.trim())throw new Error('Write a draft, or choose local AI generation.');payload.body=v.body;}const d=await api('/api/drafts','POST',payload);closeDialog();notify(v.mode==='manual'?'Draft saved. Nothing is published.':'Draft saved. Generation queued.');await editDraft(d.id);},'Create draft','Stay close to what actually happened. Unconfirmed results can remain questions.');
  picker.mount();
  const formatInput=$('#modal-form [name=format]'),lengthInput=$('#modal-form [name=short_length]');
  const updateLengthField=()=>{const isShort=formatInput.value==='short';lengthInput.disabled=!isShort;lengthInput.closest('label').style.display=isShort?'':'none';};
  formatInput.addEventListener('change',updateLengthField);updateLengthField();
}
function draftUncertainties(values) {
  const questions=Array.isArray(values)?values:(values?[values]:[]);
  if(!questions.length)return '';
  return `<section class="notice warning space-top"><h3>Uncertainties / questions to verify</h3><ul class="uncertainty-list">${questions.map(question=>`<li>${esc(textValue(question))}</li>`).join('')}</ul></section>`;
}
async function editDraft(id,previous=null) {
  const original=previous && JSON.stringify(formData(previous));
  let d;
  try {d=await api('/api/drafts/'+id);}
  catch(err) {
    if(!previous)throw err;
    $('.form-error',previous).textContent=err.message;
    return;
  }
  if(previous && (!previous.isConnected || !$('#dialog').open || original!==JSON.stringify(formData(previous))))return;
  const origin=d.metadata?.model || d.metadata?.origin==='ai_pending' || d.processing_state==='succeeded' ? (d.processing_state==='manual'?'AI-organized draft · edited by you':'AI-organized draft') : 'Your written draft';
  formDialog('Your sharing draft',`<div class="meta">${badge(d.state||'draft','neutral')}${badge(origin,'neutral')}<span>${esc(d.format)}${d.short_length?' · target '+esc(d.short_length)+' characters/words':''} · revision ${esc(d.revision||1)}</span></div><p id="draft-progress" class="small muted space-top" data-id="${d.id}">Processing: ${esc(d.processing_state||'manual')}</p><p class="small muted space-top">Selected record IDs: ${(d.selected_record_ids||[]).map(esc).join(', ')}</p>${d.error?`<p class="error-box">${esc(d.error)}</p>`:''}${!d.body?'<p id="draft-pending-notice" class="notice warning">No generated text yet. Check background jobs in settings, or write your own draft below.</p>':''}`+area('body','Editable draft',d.body||'','class="draft-body"')+field('public_url','Public URL · optional, only if you publish it yourself',d.public_url||'','url')+`<div id="draft-citations">${citations(d.citations)}</div><div id="draft-uncertainties">${draftUncertainties(d.uncertainties)}</div><div class="actions space-top"><a class="button secondary compact" href="/api/drafts/${id}/export" download>Export Markdown</a>${button('reload-draft','Refresh generation',`data-id="${id}"`,'quiet compact')}</div><p class="small muted space-top">Save your edits before exporting. Exporting marks this exported, never published.</p><details><summary>Draft versions</summary>${(d.versions||[]).map(v=>`<div><p class="small muted">Revision ${esc(v.revision||'')} · ${date(v.created_at)}</p><div class="text-content">${esc(v.body||v.data?.body||'')}</div>${draftUncertainties(v.uncertainties||v.data?.uncertainties)}</div>`).join('')||'<p class="small muted">Your next edit will preserve a new version.</p>'}</details>`,async v=>{await api('/api/drafts/'+id,'PATCH',v);closeDialog();notify('Draft revision saved.');await render();},'Save draft');
  const form=$('#modal-form'), progress=$('#draft-progress');
  const input=form.elements.body;
  const stillEditing=()=>$('#dialog').open && form.isConnected;
  let edited=false;
  input.addEventListener('input',()=>{edited=true;});
  if(['queued','running','retry_wait'].includes(d.processing_state)) {
    clearInterval(draftPollTimer);
    let pending=false;
    const timer=draftPollTimer=setInterval(async()=>{
      if(!stillEditing()){clearInterval(timer);return;}
      if(pending)return;
      pending=true;
      try {
        const fresh=await api('/api/drafts/'+id);
        if(!stillEditing() || fresh.id!==id)return;
        progress.textContent='Processing: '+fresh.processing_state;
        if(fresh.processing_state==='succeeded'){
          $('#draft-uncertainties').innerHTML=draftUncertainties(fresh.uncertainties);
          if(!edited){
            input.value=input.defaultValue=fresh.body;
            $('#draft-citations').innerHTML=citations(fresh.citations);
            $('#draft-pending-notice')?.remove();
            progress.textContent='Draft ready. Review its evidence before exporting.';
          } else progress.textContent='Generation finished. Save your edits or refresh to see the generated version.';
        }
        if(fresh.processing_state==='failed')progress.textContent='Generation failed. Retry in Settings or write your draft here.';
        if(['succeeded','failed','ai_disabled','manual'].includes(fresh.processing_state))clearInterval(timer);
      } catch(err) {
        if(stillEditing())progress.textContent='Could not refresh: '+err.message;
      } finally {pending=false;}
    },5000);
  }
}
async function revisions(id) {const r=await api('/api/revisions/'+id);dialog('Preserved revisions',arr(r).length?arr(r).map(v=>`<article class="panel space-top"><p class="meta">Revision ${esc(v.revision||'')} · ${date(v.created_at)}</p><pre class="text-content">${esc(textValue(v.data||v.body||v))}</pre></article>`).join(''):'<p class="muted">No earlier edits. The original record is preserved.</p>');}
async function guarded(fn) {try {await fn();}catch(e){notify(e.message,true);}}
async function render() {
  if ($('#message-form')) return updateThread(current.id);
  clearInterval(pollTimer);const path=location.pathname.split('/').filter(Boolean);const section=path[0]==='items'?'library':path[0]==='threads'?'projects':path[0]||'today';
  $$('[data-nav]').forEach(a=>{a.classList.toggle('active',a.dataset.nav===section);if(a.dataset.nav===section)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
  document.title=({today:'Today',library:'Library',projects:'Projects',settings:'Settings'})[section]+' · Me-OS';
  if(path[0]==='library')return renderLibrary();if(path[0]==='projects'&&path[1])return renderProject(path[1]);if(path[0]==='projects')return renderProjects();if(path[0]==='items'&&path[1])return renderItem(path[1]);if(path[0]==='threads'&&path[1])return renderThread(path[1]);if(path[0]==='settings')return renderSettings();return renderToday();
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(!b)return;const d=b.dataset;e.preventDefault();guarded(async()=>{
  switch(d.action){
    case 'capture':return captureDialog();case 'close':return closeDialog();case 'refresh':return render();
    case 'page':{const q=new URLSearchParams(location.search);q.set('page',d.page);location.href='/library?'+q;return;}
    case 'new-project':return projectDialog();case 'edit-project':return projectDialog(d.id);case 'edit-item':return itemDialog(d.id);
    case 'new-thread':return threadDialog(d.projectId||'');case 'item-question':return threadDialog('',d.id);case 'link-project':return linkProject(d.id);case 'project-sources':return projectSources(d.id);
    case 'new-action':return actionDialog({project_id:d.projectId,item_id:d.itemId,thread_id:d.threadId});case 'edit-action':return actionDialog({},d.id);
    case 'action-state':await api('/api/actions/'+d.id,'PATCH',{state:d.state});notify('Action '+d.state+'.');return render();
    case 'outcome':return outcomeDialog({project_id:d.projectId,action_id:d.actionId,item_id:d.itemId});
    case 'question-state':return questionState(d.id);case 'source':return sourceDialog(d.id,d.paragraph);case 'opportunity':return opportunityDialog(d.id);case 'revisions':return revisions(d.id);
    case 'save-only':await api('/api/items/'+d.id,'PATCH',{saved_only:true});notify('Kept in your library. No action created.');return render();
    case 'retry-item':await api('/api/items/'+d.id+'/retry','POST',{});notify('Processing queued. Your original remains saved.');return render();
    case 'retry-url':await api('/api/items/'+d.id+'/urls/'+d.urlId+'/retry','POST',{});notify('This link is queued. Other links and saved evidence stay intact.');return render();
    case 'retry-job':await api('/api/jobs/'+d.id+'/retry','POST',{});notify('Retry queued.');return render();
    case 'feedback':formDialog('A little feedback',`<p class="form-help">${esc(d.value.replaceAll('_',' '))}. “Not now” means timing, not loss of interest.</p>`+area('reason','Reason · optional'),async v=>{await api('/api/feedback','POST',{target_id:d.id,value:d.value,reason:v.reason});closeDialog();notify('Feedback saved. Your goals are unchanged.');if(location.pathname==='/')await render();},'Save feedback');return;
    case 'karakeep':await api('/api/imports/karakeep','POST',{});notify('Karakeep import queued. Check processing in settings for the result.');return;
    case 'external-answer':formDialog('Keep an external assistant answer',area('body','Paste the answer or summary','','required'),async v=>{await api('/api/threads/'+d.id+'/messages','POST',{body:v.body,role:'external_assistant'});closeDialog();notify('Saved and labeled external assistant.');await updateThread(d.id);},'Save external answer','This is a manual import. It does not sync another assistant’s history.');return;
    case 'new-draft':return newDraft(d.projectId,d.selected);case 'edit-draft':return editDraft(d.id);case 'reload-draft':{
      const form=$('#modal-form');
      const changed=()=>[form.elements.body,form.elements.public_url].some(el=>el.value!==el.defaultValue);
      if(changed() && !confirm('Discard your unsaved changes and refresh this draft?'))return;
      return editDraft(d.id,form);
    }
    case 'dismiss-sharing':{const p=await api('/api/profile');await api('/api/profile','PATCH',{revision:p.revision,review:{...p.review,dismiss_sharing:true}});notify('Sharing suggestion dismissed.');return render();}
  }
});});
$('#dialog').addEventListener('cancel',()=>clearInterval(draftPollTimer));
$('#dialog-close').addEventListener('click',closeDialog);
$('#dialog').addEventListener('click',e=>{if(e.target===$('#dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeDialog();}});
document.addEventListener('DOMContentLoaded',async()=>{try{status=await api('/api/status');$('#service-status').textContent=status.llm_mode==='disabled'?(status.hosted?'Hosted workspace · AI off':'Mac storage · AI off'):'Mac storage · '+(status.model||'Ollama');await render();}catch(e){$('#main').innerHTML=`<div class="error-box"><h2>Couldn’t open the workspace.</h2><p>${esc(e.message)}</p><button type="button" onclick="location.reload()">Try again</button></div>`;$('#service-status').textContent='Connection unavailable';}});
