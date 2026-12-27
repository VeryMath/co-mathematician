import { useState } from 'react';
import type { ResearchClaim, ResearchOverview } from '../api';
import { MathText } from './MathText';

const states = { approved: '独立复核通过', blocked: '存在异议', pending: '待复核', self_checked: '个人自查', needs_review: '需要复查' };
const judgments = { supported: '支持', refuted: '反驳', open: '未决' };
const tabs = ['问题与证据', '个人工作', '研究成果'];
const kinds: Record<string, string> = { proof: '证明', counterexample: '反例', computation: '计算', formal: '形式化', citation: '文献', question: '问题' };

type Open = (path: string) => void;

function Claim({ item, open }: { item: ResearchClaim; open: Open }) {
  return <details className="study-row">
    <summary>
      <strong>{item.id} · 第 {item.revision} 版</strong>
      <span>{judgments[item.judgment]} · {states[item.review_status]}</span>
      <div><MathText inline>{item.statement}</MathText></div>
    </summary>
    <p>前提　<MathText inline>{item.assumptions}</MathText></p>
    <p>参与者　{item.authors.join('、')}</p>
    {item.dependencies.length > 0 && <p>依赖　{item.dependencies.map(d => d.id + '@' + d.revision).join('、')}</p>}
    {item.evidence.map((source, i) => <p key={i}>
      <button className="project-file-link" type="button" onClick={() => open(source.path)}>
        {kinds[source.kind] || source.kind} · {source.path.split('/').at(-1)}
      </button>　{source.scope} {source.locator} {source.verification}
      <small title={source.sha256}>SHA-256 {source.sha256.slice(0, 12)}</small>
    </p>)}
    {item.reviews.map(review => <p key={review.id}>
      <button type="button" className="project-file-link" onClick={() => open(review.path)}>
        {review.reviewer_kind === 'agent' && 'Agent · '}{review.reviewer || '判断分歧'} · {review.decision}
      </button>　{review.comment}
    </p>)}
    {item.issues.map(issue => <p className="study-alert" key={issue}>{issue}</p>)}
    <p>版本记录　{item.history.map((path, i) => <button type="button" key={path} className="project-file-link"
      onClick={() => open(path)}>第 {i + 1} 版</button>)}</p>
  </details>;
}

export function ResearchViews({ research, workspace, onOpen }: {
  research: ResearchOverview; workspace: string; onOpen: Open;
}) {
  const [selected, select] = useState(0);
  const [member, setMember] = useState('');
  const me = research.members.find(m => m.id === member) ?? research.members[0];
  const open = (path: string) => onOpen(workspace + '/' + path);
  const own = research.tasks.filter(t => t.owner === me.id || t.executor === me.id);
  const available = research.tasks.filter(t => !t.owner);
  const queue = research.review_queue.filter(r => r.reviewer === me.id);
  const eligible = research.claims.filter(c => research.approved_workstreams.includes(c.workstream_id));
  const changed = research.claims.filter(c => ['needs_review', 'blocked'].includes(c.review_status));
  const status = research.complete ? '必需目标已通过检查' :
    research.approved_workstreams.length ? '可以生成部分工作稿' : '尚未有可编入工作稿的报告';
  return <section className="study-overview" aria-label="研究记录">
    <div className="study-tabs" role="group" aria-label="研究视图">
      {tabs.map((tab, i) => <button type="button" key={tab} aria-pressed={selected === i}
        onClick={() => select(i)}>{tab}</button>)}
    </div>
    {selected === 0 && <>
      {research.question.material && <p>现有材料　{research.question.material}</p>}
      {research.question.outcome && <p>期望结果　{research.question.outcome}</p>}
      {research.question.reconsider && <p>改变判断的条件　{research.question.reconsider}</p>}
      {!!research.methods?.length && <details className="study-row">
        <summary>方法与产物 · {research.methods.length} 条记录</summary>
        {research.methods.slice().reverse().map((method, index) => <div key={index}>
          <p><strong>{method.name}</strong>　{method.version || method.source_status}
            {method.commit && <small title={method.commit}> · {method.commit.slice(0, 12)}</small>}
            {method.task && <span>　任务 {method.task}</span>}　{method.at}</p>
          {method.outputs.map(output => <p key={output.path}>
            <button className="project-file-link" type="button" onClick={() => open(output.path)}>
              {output.path}
            </button> <small title={output.sha256}>SHA-256 {output.sha256.slice(0, 12)}</small>
          </p>)}
          {method.issues.map(issue => <p className="study-alert" key={issue}>{issue}</p>)}
        </div>)}
      </details>}
      {research.latest_decision && <p>最近决定　{research.latest_decision.by} · {research.latest_decision.content}</p>}
      {research.goals.length > 0 && <button type="button" className="project-file-link"
        onClick={() => open('project/GOALS.yaml')}>查看目标与确认记录</button>}
      {research.goals.map(g => <p key={g.id}><strong>{g.id}@{g.revision}</strong> · {g.required ? '必需目标' : '可选目标'}
        {' · '}{g.issue || '已确认'}　<MathText inline>{g.statement}</MathText></p>)}
      {research.claims.length === 0 && <p>在项目中保存命题和证据后，可以在这里逐条查看。</p>}
      {research.claims.map(item => <Claim key={item.id} item={item} open={open}/>)}
      {research.candidates.map(item => <p key={item.path}>
        <button className="project-file-link" type="button" onClick={() => open(item.path)}>
          {item.id} 的候选版本</button>　任务、目标或命题版本已变化，请核对提交时的依据和差异。
      </p>)}
    </>}
    {selected === 1 && <>
      <label>成员<select value={me.id} onChange={e => setMember(e.target.value)}>
        {research.members.map(m => <option key={m.id} value={m.id}>{m.name} · {m.id}</option>)}
      </select></label>
      <p className="muted">登记角色　{me.role}　共享范围　{me.scope}</p>
      <h2>我负责的工作</h2>
      {!own.length && <p>暂无任务。</p>}
      {own.map(t => <div key={t.id} className="study-row">
        <button className="project-file-link" type="button" onClick={() => open('workstreams/' + t.id + '/status.yaml')}>
          {t.goal_id} · {t.title}</button>　{t.ready ? '已通过检查' : '进行中'}　复核者 {t.reviewer || '待安排'}
        {t.history?.filter(h => h.action === 'handoff').slice(-1).map(h => <p key={t.id}>交接后继续　{h.next_action}</p>)}
        {t.issues.length > 0 && <p className="study-alert">{t.issues[0]}</p>}
      </div>)}
      <h2>等待我复核</h2>
      {!queue.length && <p>暂无指定的复核任务。</p>}
      {queue.map(r => <p key={r.kind + r.id}>
        <button type="button" className="project-file-link" onClick={() => open(r.kind === 'report'
          ? 'workstreams/' + r.id + '/report.md' : research.claims.find(c => c.id === r.id)!.history.at(-1)!)}>
          {r.kind === 'report' ? '报告' : '命题'} · {r.id}</button>　{r.source_issues[0] || '可以核查'}
      </p>)}
      <h2>待认领的任务</h2>
      {!available.length && <p>暂无可认领的任务。</p>}
      {available.map(t => <p key={t.id}>
        <button className="project-file-link" type="button" onClick={() => open('workstreams/' + t.id + '/status.yaml')}>
          {t.title} · 第 {t.revision || 0} 版</button>
      </p>)}
    </>}
    {selected === 2 && <>
      <h2>{status}</h2>
      {research.remaining.map(item => <p className="study-alert" key={item}>{item}</p>)}
      {eligible.length > 0 && <h2>可编入工作稿的结论</h2>}
      {eligible.map(item => <Claim key={item.id} item={item} open={open}/>)}
      {changed.length > 0 && <h2>需要复查的依据与争议</h2>}
      {changed.map(item => <Claim key={item.id} item={item} open={open}/>)}
    </>}
  </section>;
}
