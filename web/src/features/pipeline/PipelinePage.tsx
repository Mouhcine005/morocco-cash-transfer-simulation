import { useCallback, useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import './pipeline.css';

type Session = { id:string;run_label:string|null;mode:string;status:string;recorded_status?:string;event_count:number;journal_partiel:boolean };
type Approval = {approval_id:string;tool:string;summary:string;files_to_write:string[];run_label:string;population_sha256:string|null;preview:unknown;args:Record<string,unknown>};
type EventRow = {seq:number;ts?:string;event:string;agent?:string;tool?:string;status?:string;choice?:string;reason?:string;result_preview?:string;text?:string;level?:string;[key:string]:unknown};
type Detail = { events:EventRow[];log?:string;journal_partiel:boolean;pending_approvals?:Approval[];status?:string };
async function get<T>(url:string):Promise<T>{const r=await fetch(url);if(!r.ok)throw new Error(`API ${r.status}`);return r.json() as Promise<T>}
function eventFailed(event:EventRow){return event.ok===false||event.level==='error'||event.status==='failed'||event.status==='refused'}

export default function PipelinePage(){
  const {t}=useTranslation();
  const client=useQueryClient();
  const [selected,setSelected]=useState('');
  const [playing,setPlaying]=useState(false);
  const [speed,setSpeed]=useState(1);
  const [cursor,setCursor]=useState(0);
  const [publish,setPublish]=useState(false);
  const [runLabel,setRunLabel]=useState('');
  const [decisionBusy,setDecisionBusy]=useState(false);
  const [view,setView]=useState<'graph'|'grid'|'timeline'>('graph');
  const [drawerEvent,setDrawerEvent]=useState<EventRow|null>(null);
  const [logSearch,setLogSearch]=useState('');
  const sessions=useQuery({queryKey:['sessions'],queryFn:()=>get<{sessions:Session[]}>('/api/sessions')});
  const runs=useQuery({queryKey:['runs'],queryFn:()=>get<{runs:{label:string;status:string;reportable:boolean;mode:string;population_variant?:string}[]}>('/api/runs')});
  const eligibleRuns=(runs.data?.runs??[]).filter(r=>r.reportable&&r.mode==='report'&&(r.population_variant??'base')==='base');
  const detail=useQuery({queryKey:['session',selected],queryFn:()=>get<Detail>(`/api/sessions/${encodeURIComponent(selected)}`),enabled:!!selected,refetchInterval:(query)=>query.state.data?.status==='running'?1200:false});
  async function start(mode:'scripted_demo'|'live'){
    if(mode==='live'&&!window.confirm(t('confirmLive')))return;
    const response=await fetch('/api/sessions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,run_label:runLabel||null,publish,confirm_live:mode==='live'})});
    if(!response.ok){window.alert((await response.json()).detail??t('startError'));return;}
    const session=await response.json() as Session;
    await client.invalidateQueries({queryKey:['sessions']});setSelected(session.id);setCursor(0);
  }
  useEffect(()=>{
    if(!selected||selected.startsWith('partial:'))return;
    const source=new EventSource(`/api/sessions/${encodeURIComponent(selected)}/events`);
    source.onmessage=(message)=>{const event=JSON.parse(message.data) as Detail['events'][number];client.setQueryData<Detail>(['session',selected],current=>current?{...current,events:current.events.some(existing=>existing.seq===event.seq)?current.events:[...current.events,event]}:current);};
    source.addEventListener('close',()=>source.close());
    return()=>source.close();
  },[selected,client]);
  const events=detail.data?.events??[];
  const pending=detail.data?.pending_approvals??[];
  const decideApproval=useCallback(async(approval:Approval,decision:'approve'|'deny')=>{
    setDecisionBusy(true);
    try{const response=await fetch(`/api/sessions/${encodeURIComponent(selected)}/approvals/${encodeURIComponent(approval.approval_id)}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision})});if(!response.ok)throw new Error((await response.json()).detail??t('approvalError'));await client.invalidateQueries({queryKey:['session',selected]});}
    catch(error){window.alert(error instanceof Error?error.message:t('approvalError'));}
    finally{setDecisionBusy(false);}
  },[client,selected,t]);
  useEffect(()=>{const approval=detail.data?.pending_approvals?.[0];if(!approval)return;const denyOnEscape=(event:KeyboardEvent)=>{if(event.key==='Escape'&&!decisionBusy)void decideApproval(approval,'deny')};window.addEventListener('keydown',denyOnEscape);return()=>window.removeEventListener('keydown',denyOnEscape)},[detail.data?.pending_approvals,decisionBusy,decideApproval]);
  useEffect(()=>{if(!playing)return;const timer=window.setInterval(()=>setCursor(x=>{if(x>=events.length-1){setPlaying(false);return Math.max(0,events.length-1)}return x+1}),900/speed);return()=>window.clearInterval(timer)},[playing,speed,events.length]);
  const visible=events.slice(0,cursor+1);
  const searched=visible.filter(event=>`${event.event} ${event.agent??''} ${event.tool??''} ${event.text??''} ${event.reason??''}`.toLowerCase().includes(logSearch.toLowerCase()));
  async function cancelSession(){if(!selected)return;const response=await fetch(`/api/sessions/${encodeURIComponent(selected)}/cancel`,{method:'POST'});if(!response.ok)window.alert(t('cancelError'));await client.invalidateQueries({queryKey:['session',selected]});await client.invalidateQueries({queryKey:['sessions']});}
  const agentNames=['supervisor','generateur','simulateur','analyste','redacteur'];
  const agentStatus=(agent:string)=>{
    const own=visible.filter(event=>event.agent===agent||event.event==='handoff'&&event.from===agent);
    if(own.some(event=>event.event==='agent_start'))return 'running';
    if(own.some(event=>event.event==='agent_end'&&event.status==='ok'||event.event==='handoff'&&event.status==='ok'))return 'ok';
    if(own.some(event=>event.event==='agent_end'&&event.status!=='ok'||event.event==='handoff'&&event.status!=='ok'))return 'failed';
    return 'pending';
  };
  return <div className="pipeline-page"><div className="page-heading"><div><div className="eyebrow">{t('pipelineLabel')}</div><h1>{t('pipeline')}</h1><p>{t('pipelineDescription')}</p></div><span className="phase-badge">{t('modeDemo')}</span></div>
    <div className="pipeline-grid"><aside className="session-list"><h2>{t('sessions')}</h2><label>{t('run')}<select value={runLabel} onChange={e=>setRunLabel(e.target.value)}><option value="">{t('latestEligibleRun')}</option>{eligibleRuns.map(run=><option key={run.label} value={run.label}>{run.label}</option>)}</select></label><label className="publish-option"><input type="checkbox" checked={publish} onChange={e=>setPublish(e.target.checked)}/>{t('publishSwitch')}</label>{publish&&<p className="partial-note">{t('publishApprovalNote')}</p>}<button className="start-demo" onClick={()=>void start('scripted_demo')}>{t('startDemo')}</button><button className="start-live" onClick={()=>void start('live')}>{t('startLive')}</button><p className="quota-note">{t('liveQuota')}</p>{sessions.data?.sessions.map(s=><button key={s.id} className={selected===s.id?'selected':''} onClick={()=>{setSelected(s.id);setCursor(0);setPlaying(false)}}><b>{s.run_label??t('latestEligibleRun')}</b><span>{t(s.mode==='scripted_demo'?'modeDemo':s.mode==='live'?'modeLive':s.mode)} · {s.recorded_status??s.status}</span><small>{s.journal_partiel?t('partialJournal'):`${s.event_count} ${t('events')}`}</small></button>)}{(!sessions.data?.sessions.length)&&<p>{t('noSessions')}</p>}</aside>
      <section className="replay-panel"><div className="replay-toolbar"><button onClick={()=>setPlaying(!playing)} disabled={!events.length}>{playing?'Ⅱ': '▶'} {playing?t('pause'):t('play')}</button><label>{t('speed')}<select value={speed} onChange={e=>setSpeed(Number(e.target.value))}><option value={1}>×1</option><option value={4}>×4</option><option value={16}>×16</option></select></label><span>{events.length?`${Math.min(cursor+1,events.length)} / ${events.length}`:t('selectSession')}</span></div><div className="pipeline-views" role="tablist" aria-label={t('pipelineViews')}><button role="tab" aria-selected={view==='graph'} onClick={()=>setView('graph')}>{t('graphView')}</button><button role="tab" aria-selected={view==='grid'} onClick={()=>setView('grid')}>{t('gridView')}</button><button role="tab" aria-selected={view==='timeline'} onClick={()=>setView('timeline')}>{t('timelineView')}</button></div><input className="scrubber" type="range" min={0} max={Math.max(0,events.length-1)} value={Math.min(cursor,Math.max(0,events.length-1))} onChange={e=>setCursor(Number(e.target.value))} aria-label={t('replayProgress')}/>
        {detail.data?.journal_partiel&&<div className="partial-note">{t('partialJournal')}</div>}
        {view==='graph'&&<div className="pipeline-graph" aria-label={t('graphView')}><div className="agent-lane">{agentNames.map((agent,index)=><div className="graph-step" key={agent}><button className={`graph-node state-${agentStatus(agent)}`} onClick={()=>setDrawerEvent([...visible].reverse().find(event=>event.agent===agent||event.from===agent)??null)}><span>{agentStatus(agent)==='ok'?'✓':agentStatus(agent)==='failed'?'!':agentStatus(agent)==='running'?'◌':'·'}</span><b>{agent==='supervisor'?t('supervisor'):t(agent)}</b><small>{t(`status_${agentStatus(agent)}`)}</small></button>{index<agentNames.length-1&&<i aria-hidden="true">→</i>}</div>)}</div><div className="server-lane">{['simulation','population','analysis'].map(server=><div key={server}>{server}<small>{server==='simulation'?'sim_*':server==='population'?'pop_*':'ana_*'}</small></div>)}</div></div>}
        {view==='grid'&&<div className="table-scroll"><table className="pipeline-status-grid"><thead><tr><th>{t('session')}</th>{agentNames.map(agent=><th key={agent}>{agent==='supervisor'?t('supervisor'):t(agent)}</th>)}</tr></thead><tbody><tr><th>{selected?selected.slice(0,8):'—'}</th>{agentNames.map(agent=><td key={agent}><span className={`status-square state-${agentStatus(agent)}`} title={t(`status_${agentStatus(agent)}`)}>{agentStatus(agent)==='ok'?'✓':agentStatus(agent)==='failed'?'!':agentStatus(agent)==='running'?'◌':'·'}</span></td>)}</tr></tbody></table></div>}
        {view==='timeline'&&<div className="timeline-board">{agentNames.map(agent=><div className="timeline-lane" key={agent}><b>{agent==='supervisor'?t('supervisor'):t(agent)}</b><div>{visible.filter(event=>event.agent===agent||event.from===agent).map(event=><button key={event.seq} className={`timeline-event ${event.event==='tool_end'&&!event.ok?'failed':event.status==='ok'?'ok':''}`} title={event.event} onClick={()=>setDrawerEvent(event)}>{event.tool??event.choice??event.event}</button>)}</div></div>)}</div>}
        <div className="live-log-tools"><label>{t('search')}<input value={logSearch} onChange={e=>setLogSearch(e.target.value)}/></label><button onClick={()=>{const blob=new Blob([JSON.stringify(events,null,2)],{type:'application/json'});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=`session-${selected||'replay'}.json`;link.click();URL.revokeObjectURL(link.href)}} disabled={!events.length}>{t('downloadLog')}</button>{detail.data?.status==='running'&&<button onClick={()=>void cancelSession()}>{t('cancelSession')}</button>}</div>
        {detail.data?.log&&<details className="recorded-transcript"><summary>{t('recordedTranscript')}</summary><pre>{detail.data.log}</pre></details>}
        <div className="event-list">{searched.map((event,i)=><article role="button" tabIndex={0} className={`event-item event-${event.event}${eventFailed(event)?' failed':''}`} key={`${event.seq}-${i}`} onClick={()=>setDrawerEvent(event)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setDrawerEvent(event)}}}><time>{event.ts??''}</time><b>{event.agent??event.event}</b><span>{event.tool??event.choice??event.status??event.text??''}{eventFailed(event)&&` · ${t('status_failed')}`}</span>{event.reason&&<p>{event.reason}</p>}{event.result_preview&&<pre>{event.result_preview}</pre>}</article>)}{!selected&&<p>{t('selectSession')}</p>}</div>
      </section>
    </div>
    {drawerEvent&&<aside className="event-drawer" aria-label={t('eventDetails')}><button className="drawer-close" onClick={()=>setDrawerEvent(null)}>{t('close')} ×</button><h2>{String(drawerEvent.event)}</h2><p>{String(drawerEvent.agent??drawerEvent.from??'')}</p><pre>{JSON.stringify(drawerEvent,null,2)}</pre></aside>}
    {pending.map(approval=><div className="approval-backdrop" key={approval.approval_id}><section className="approval-modal" role="dialog" aria-modal="true" aria-labelledby="approval-title"><div className="eyebrow">{t('approvalRequired')}</div><h2 id="approval-title">{t('approveExport')}</h2><p>{approval.summary}</p><dl><dt>{t('tool')}</dt><dd>{approval.tool}</dd><dt>{t('run')}</dt><dd>{approval.run_label||'—'}</dd><dt>{t('filesToWrite')}</dt><dd>{approval.files_to_write.map(path=><code key={path}>{path}</code>)}</dd><dt>{t('populationHash')}</dt><dd>{approval.population_sha256?.slice(0,12)??'—'}</dd><dt>{t('metricsSummary')}</dt><dd>{JSON.stringify(approval.preview??approval.args,null,2)}</dd></dl><div className="approval-actions"><button autoFocus disabled={decisionBusy} onClick={()=>void decideApproval(approval,'deny')}>{t('denyWrite')}</button><button className="start-live" disabled={decisionBusy} onClick={()=>void decideApproval(approval,'approve')}>{t('allowWrite')}</button></div></section></div>)}
  </div>;
}
