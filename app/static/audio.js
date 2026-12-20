'use strict';
// Transcripts remain separate from the immutable recording until reviewed.
window.audioTools = file => {
  if (!file.mime?.startsWith('audio/') && !/\.(m4a|wav|mp3|aac|ogg)$/i.test(file.filename||'')) return '';
  return `<div class="audio-tools"><button type="button" class="secondary compact" data-audio="${esc(file.id)}">Review or transcribe audio</button></div>`;
};
document.addEventListener('click',event=>{
  const b=event.target.closest('[data-audio]');
  if(!b)return;
  const id=b.dataset.audio;
  guarded(async()=>{
    const route='/api/attachments/'+id;
    const data=await api(route+'/transcription');
    const pending=data.jobs.find(j=>['queued','retry_wait','running'].includes(j.state));
    const latest=data.transcripts.find(t=>t.state==='unverified');
    const info=`<p>Check names, amounts, dates and words like “don’t” against the recording.</p>
      <a class="button quiet compact" href="${route}" download>Download original audio</a>
      ${pending?`<p role="status">Transcription ${esc(pending.state.replaceAll('_',' '))}. Reopen to refresh.</p>`:''}
      ${data.jobs.some(j=>j.state==='failed')?'<p class="problem">A transcription attempt failed. Check Background jobs in Settings.</p>':''}
      ${data.transcripts.filter(t=>t.state!=='unverified').map(t=>`<details><summary>Previous transcript · ${esc(t.state)}</summary><p class="text-content">${esc(t.confirmed_text||t.text)}</p></details>`).join('')}`;
    if(latest){
      formDialog('Review unverified transcript',info+
        area('text','Your corrected transcript',latest.text,'required')+
        '<label class="check"><input type="checkbox" name="confirmed" required>I checked this wording. Save it as my current correction and keep the previous version.</label>',async v=>{
          await api('/api/transcripts/'+latest.id+'/confirm','PATCH',{text:v.text,confirmed:true,revision:latest.revision});
          closeDialog();notify('Reviewed transcript saved.');await render();
        },'Confirm wording');
    } else if(data.available && !pending) {
      formDialog('Local audio transcription',info+'<p>Your Mac will process the recording locally. Review the transcript before using it as evidence.</p>',
        async()=>{
          const job=await api(route+'/transcribe','POST',{});
          if(job.state==='failed')throw new Error('The previous attempt failed. Retry that job in Settings.');
          closeDialog();notify(job.state==='succeeded'?'Already transcribed. See the saved transcript.':'Transcription queued. Reopen the recording to review progress.');
        },'Transcribe on Mac');
    } else dialog('Audio transcription',info+`<p>${esc(data.reason||'Reopen to refresh the status.')}</p>`);
  });
});
