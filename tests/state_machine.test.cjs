const assert = require('node:assert/strict');
const vm = require('node:vm');
const {before, test} = require('node:test');
const {loadModule} = require('./helpers/frontend.cjs');

let createViewState, reduceView;
before(async () => {
  ({createViewState, reduceView} = await loadModule(vm.createContext({}), 'lyrics/view-state.js'));
});

function run(events) {
  const view = createViewState();
  const request = view.session.begin('load');
  for (const event of events) view.dispatch({request, ...event});
  return view.snapshot();
}

test('loading -> pending -> matching -> reload -> ready', () => {
  const view = createViewState();
  const {session, dispatch, isMatching, snapshot} = view;
  const request = session.begin('load');
  dispatch({type: 'LOAD_START', idx: 3, request});
  dispatch({type: 'LOAD_PENDING', idx: 3, request});
  dispatch({type: 'MATCH_START', idx: 3, request});
  assert.equal(isMatching(), true);

  const reload = session.begin('load');
  const loading = dispatch({type: 'LOAD_START', idx: 3, request: reload});
  assert.equal(loading.phase, 'loading');
  assert.equal(isMatching(), false);
  assert.equal(dispatch({type: 'LOAD_READY', idx: 3, request}), loading);
  const s = dispatch({type: 'LOAD_READY', idx: 3, request: reload});
  assert.equal(s, snapshot());
  assert.equal(s.phase, 'ready');
  assert.equal(s.idx, 3);
  assert.equal(s.request, reload);
});

test('matching failure opens failed state', () => {
  const s = run([
    {type: 'LOAD_START', idx: 3},
    {type: 'LOAD_PENDING', idx: 3},
    {type: 'MATCH_START', idx: 3},
    {type: 'MATCH_FAILED', idx: 3}
  ]);
  assert.equal(s.phase, 'failed');
});

test('known no match goes straight to failed', () => {
  const s = run([
    {type: 'LOAD_START', idx: 4},
    {type: 'LOAD_PENDING', idx: 4},
    {type: 'LOAD_FAILED', idx: 4}
  ]);
  assert.equal(s.phase, 'failed');
});

test('stale request cannot change current state', () => {
  const s = {phase: 'matching', idx: 5, request: 10, jobId: 'a', error: null};
  assert.equal(reduceView(s, {type: 'MATCH_FAILED', request: 9, idx: 5}), s);
  const failed = reduceView(s, {type: 'MATCH_FAILED', request: '10', error: 'timeout'});
  assert.equal(failed.phase, 'failed');
  assert.equal(failed.idx, 5);
  assert.equal(failed.request, '10');
  assert.equal(failed.jobId, 'a');
  assert.equal(failed.error, 'timeout');
  assert.equal(s.phase, 'matching');
});

test('switch song during matching goes back to loading', () => {
  const s = run([
    {type: 'LOAD_START', idx: 1},
    {type: 'LOAD_PENDING', idx: 1},
    {type: 'MATCH_START', idx: 1},
    {type: 'LOAD_START', idx: 2}
  ]);
  assert.equal(s.phase, 'loading');
  assert.equal(s.idx, 2);
});

test('unknown events and mismatched phases preserve the current state', () => {
  const view = createViewState();
  const idle = view.snapshot();
  assert.equal(view.dispatch({type: 'LOAD_READY'}), idle);
  const loading = view.dispatch({type: 'LOAD_START'});
  assert.equal(view.dispatch({type: 'MATCH_START'}), loading);
  assert.equal(view.dispatch({type: 'NOOP'}), loading);
});

test('request generations are scoped per domain and cancel invalidates old tokens', () => {
  const {session} = createViewState();
  assert.equal(session.current('load'), 0);
  const load = session.begin('load');
  assert.equal(load, 1);
  assert.equal(session.current('load'), load);
  const wave = session.begin('wave');
  assert.equal(wave, 1);
  const canceled = session.cancel('load');
  assert.equal(canceled, load + 1);
  assert.equal(session.isCurrent('load', load), false);
  assert.equal(session.isCurrent('load', canceled), true);
  assert.equal(session.isCurrent('load', String(canceled)), false);
  assert.equal(session.isCurrent('wave', wave), true);
  assert.equal(session.isCurrent('load', wave), false);
});

test('factory instances isolate their state, generations, and snapshots', () => {
  const first = createViewState();
  const second = createViewState();
  const firstIdle = first.snapshot();
  const secondIdle = second.snapshot();
  const request = first.session.begin('load');
  const firstLoading = first.dispatch({type: 'LOAD_START', idx: 3, request});

  assert.equal(firstIdle.phase, 'idle');
  assert.equal(Reflect.set(firstLoading, 'phase', 'matching'), false);
  assert.equal(first.snapshot().phase, 'loading');
  assert.equal(first.isMatching(), false);
  assert.equal(second.snapshot(), secondIdle);
  assert.equal(secondIdle.phase, 'idle');
  assert.equal(secondIdle.idx, null);
  assert.equal(second.session.current('load'), 0);
  assert.equal(second.session.begin('load'), 1);
});
