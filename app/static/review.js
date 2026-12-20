'use strict';
(() => {
  window.mountComparison = async project => {
    const root=$('#compare-sources');
    if(!root)return;
    const url='/api/projects/'+project.id+'/reviews';
    const refresh=async()=>{
      const {items}=await api(url);
      const records=items.map(r=>`<article class="panel">
        <h3>${esc(r.claim)}</h3>
        <p class="small muted">${r.local_model?'Local AI · separate readings':'Your review'} · ${esc(r.state)}</p>
        ${r.error?`<p class="problem">${esc(r.error)}</p>`:''}
        ${(r.findings||[]).map((f,i)=>`<p><strong>Source ${i+1} · ${esc(f.verdict)}</strong></p>
          <p>${esc(f.observation)}</p>${citations(f.citations)}`).join('')}
        ${r.comparison?`<p><strong>${esc(r.comparison)}</strong></p>`:''}
        ${r.decision?`<p>${esc(r.decision)}</p>`:''}
        ${!r.local_model?`<button type="button" data-review="${esc(r.id)}">Review passages</button>`:''}
      </article>`).join('');
      root.innerHTML=`<summary>Compare evidence (${items.length})</summary>
        <p>Check a claim against two different project sources. Each reading sees only its own saved excerpt.</p>
        ${project.items.length<2?'<p>Link two sources with readable passages to begin.</p>':'<button type="button" id="compare-new">Compare two sources</button>'}
        <button type="button" class="quiet compact" id="compare-refresh">Refresh reviews</button>${records}`;
      $('#compare-refresh').onclick=()=>guarded(refresh);
      const show=review=>{
        const sections=review.sources.map((source,n)=>{
          const prior=review.findings?.[n], quote=prior?.citations[0];
          return `<h3>Source ${n+1} · ${esc(source.coverage)}</h3>
            <div class="record-picker">${source.paragraphs.map(p=>`<p class="text-content"><strong>${esc(p.id)}</strong> ${esc(p.text)}</p>`).join('')}</div>
            ${select('verdict'+n,'Verdict '+(n+1),['insufficient','supports','contradicts'],prior?.verdict)}
            ${area('note'+n,'What did you observe?',prior?.observation||'','required')}
            ${select('paragraph'+n,'Paragraph',source.paragraphs.map(p=>p.id),quote?.paragraph_id)}
            ${area('quote'+n,'Exact quote for a verdict',quote?.quote||'','maxlength="800"')}`;
        });
        formDialog('Review passages',`<p>${esc(review.claim)}</p>${sections.join('')}`+area('decision','What remains unresolved or what will you do?',review.decision||'','required'),async v=>{
          const findings=review.sources.map((source,n)=>({
            verdict:v['verdict'+n], observation:v['note'+n], citations:v['quote'+n]?[{
              source_version_id:source.source_version_id,paragraph_id:v['paragraph'+n],quote:v['quote'+n]}]:[]
          }));
          await api(url+'/'+review.id,'PUT',{findings,decision:v.decision});
          closeDialog();await refresh();
        },'Save comparison');
      };
      $$('[data-review]',root).forEach(b=>b.onclick=()=>show(items.find(r=>r.id===b.dataset.review)));
      const button=$('#compare-new');
      if(!button)return;
      const options=project.items.map(i=>[i.id,label(i)]);
      button.onclick=()=>formDialog('Compare two sources',
        area('claim','Claim to check','','required maxlength="1500"')+
        select('a','Original source',options,options[0][0])+select('b','Second source',options,options[1][0])+
        (status.llm_mode==='ollama'?'<label class="check"><input type="checkbox" name="local">Request two local model readings using only these passages</label>':''),
        async v=>{
          const r=await api(url,'POST',{claim:v.claim,item_ids:[v.a,v.b],local_model:!!v.local});
          closeDialog();await refresh();
          if(r.local_model)notify('Local checks queued. Refresh reviews for the results.');
          else show(r);
        },'Start review');
    };
    await refresh();
  };
})();
