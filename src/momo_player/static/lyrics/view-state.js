/* 纯状态层：当前查看歌曲的加载/匹配阶段。不碰 DOM。 */
const PHASES = Object.freeze({
  IDLE: 'idle', LOADING: 'loading', PENDING: 'pending',
  MATCHING: 'matching', READY: 'ready', FAILED: 'failed'
});

const NEXT = {
  idle:     {LOAD_START: 'loading'},
  loading:  {LOAD_START: 'loading', LOAD_READY: 'ready',
             LOAD_PENDING: 'pending', LOAD_FAILED: 'failed'},
  pending:  {LOAD_START: 'loading', MATCH_START: 'matching',
             LOAD_FAILED: 'failed'},
  matching: {LOAD_START: 'loading', MATCH_FAILED: 'failed'},
  ready:    {LOAD_START: 'loading'},
  failed:   {LOAD_START: 'loading'}
};

export function reduceView(state, ev){
  if(!state || !ev) return state;
  if(ev.type !== 'LOAD_START' && ev.request !== undefined
     && String(ev.request) !== String(state.request)) return state;
  const to = NEXT[state.phase] && NEXT[state.phase][ev.type];
  if(!to) return state;
  return {
    phase: to,
    idx: ev.idx !== undefined ? ev.idx : state.idx,
    request: ev.request !== undefined ? ev.request : state.request,
    jobId: ev.jobId !== undefined ? ev.jobId : state.jobId,
    error: ev.error || null
  };
}

export function createViewState() {
  const requests = Object.create(null); // domain → 最近一次请求序号
  const current = domain => requests[domain] || 0;
  const begin = domain => (requests[domain] = current(domain) + 1);
  const session = Object.freeze({
    begin,
    current,
    isCurrent: (domain, seq) => current(domain) === seq,
    cancel: begin, // 让旧 token 失效
  });
  let state = Object.freeze({phase: PHASES.IDLE, idx: null, request: 0, jobId: null, error: null});

  return Object.freeze({
    session,
    snapshot: () => state,
    dispatch(ev) {
      state = Object.freeze(reduceView(state, ev));
      return state;
    },
    isMatching: () => state.phase === PHASES.MATCHING,
  });
}
