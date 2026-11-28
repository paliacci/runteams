const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const vm = require('node:vm');

const panels = fs.readFileSync('web/ui/source-pipeline-panels.js', 'utf8');
const addStage = panels.slice(panels.indexOf('async function addStageMenu('), panels.indexOf('const defaultTone='));

test('stage menu reads member skills from the same settings snapshot as the board', async () => {
  const workspace = {reference: {source_id: 'team'}}, panel = {}, requests = [];
  const context = vm.createContext({
    S: {sel: {type: 'source-pipeline', id: 'settings'}},
    current: () => workspace, owned: value => value === workspace, state: () => panel, render() {},
    host: () => ({request(action, body) {
      return new Promise(resolve => requests.push({action, body, resolve}));
    }}),
  });
  vm.runInContext(panels.slice(panels.indexOf('async function read(s='), panels.indexOf('function draft()')) +
    panels.slice(panels.indexOf('function teamRoleChoices('), panels.indexOf('const stagePresets')), context);
  const reads = [context.read(), context.read()];
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requests.map(r => r.action), ['settings']);
  assert.deepEqual(requests[0].body.reference, workspace.reference);
  const members = [{member_ref:'reviewer', name:'Reviewer', positions:[], skills:[{key:'review',name:'Review'}]}];
  requests[0].resolve({source_revision:'revision', employees:members, configuration_states:{}});
  await Promise.all(reads);
  assert.equal(context.teamRoleChoices(panel.data.employees)[0].memberRef, 'reviewer');
  assert.equal(context.teamRoleChoices([]).length, 0);
});

test('new-stage recovery opens settings and retains unfinished changes', async () => {
  for (const field of ['draft', 'pending', 'saving', 'commitRefresh']) {
    const panel = {[field]: {operation_id: 'existing-operation'}};
    const before = JSON.stringify(panel);
    const workspace = {data: {ui: {mode: 'creator'}}, view: 'board'};
    let settingsOpened = 0;
    const context = vm.createContext({
      current: () => workspace,
      owned: candidate => candidate === workspace,
      state: () => panel,
      document: {getElementById: () => null},
      settings: () => {settingsOpened++;},
    });
    vm.runInContext(addStage, context);
    await context.addStageMenu({});
    assert.equal(settingsOpened, 1, field);
    assert.equal(JSON.stringify(panel), before, field + ' must survive recovery');
  }
});

test('confirmed stage edits keep the overview available during the settings refresh', async () => {
  const pipeline = {name: 'Team', positions: [{key: 'review'}]};
  for (const viaReceipt of [false, true]) {
    const asset = {pipeline}, result = {revision: 'updated', pipeline};
    const panel = {
      data: {version: '1.0.0', employees: [], asset: {pipeline: {positions: []}}},
      draft: asset, pending: {asset, operation_id: 'adding-review'},
    };
    const workspace = {data: {}};
    let refreshes = 0;
    const context = vm.createContext({
      current: () => workspace, owned: () => true, state: () => panel,
      host: () => ({request: async () => viaReceipt ? {state: 'confirmed', result} : result}),
      RunTeamsWorkState: {}, render() {}, persist() {}, clearTimeout,
      document: {}, focusAfterSettingsAction() {},
      refreshCommitted: async () => {
        refreshes++;
        assert.equal(panel.data.version, '1.0.0');
        assert.equal(panel.data.asset.pipeline, pipeline);
        assert.equal(panel.data.source_revision, 'updated');
        assert.equal(panel.commitRefresh, 'save');
        assert.equal(panel.pending, null);
      },
    });
    vm.runInContext(panels.slice(panels.indexOf('function confirmEdit('), panels.indexOf('async function refreshCommitted')) +
      panels.slice(panels.indexOf('async function save(retry='), panels.indexOf('async function rename(')) +
      panels.slice(panels.indexOf('async function receipt()'), panels.indexOf('function cancel()')), context);
    if (viaReceipt) await context.receipt();
    else await context.save(true);
    assert.equal(refreshes, 1);
    assert.equal(panel.error, '');
  }
});

test('adding a stage closes the picker on the board commit before the follow-up read finishes', async () => {
  const pipeline = {name: 'Team', positions: [{key: 'review'}]};
  const workspace = {data: {pipeline: {positions: []}}};
  const panel = {data: {}, draft: {pipeline}};
  let visible = true, finishEdit, finishRefresh;
  const context = vm.createContext({
    s: workspace, p: panel, current: () => workspace, state: () => panel, owned: () => true,
    active: () => visible, close() { visible = false; }, render() {}, persist() {},
    host: () => ({request: () => new Promise(resolve => { finishEdit = resolve; })}),
    refreshCommitted: () => new Promise(resolve => { finishRefresh = resolve; }),
    RunTeamsWorkState: {}, S: {sel: null}, _detailOpenSequence: 1,
    document: {createElement: () => ({setAttribute() {}}), activeElement: {}, body: {}},
    anchor: {}, actionButton: null, menu: {setAttribute() {}, querySelectorAll: () => []},
    clearTimeout, structuredClone, crypto,
  });
  vm.runInContext(
    panels.slice(panels.indexOf('function confirmEdit('), panels.indexOf('async function refreshCommitted')) +
    panels.slice(panels.indexOf('async function save(retry='), panels.indexOf('async function rename(')) +
    addStage.slice(addStage.indexOf('async function saveStage()'), addStage.indexOf(' menu.onclick=')), context);
  const saving = context.saveStage();
  assert.equal(visible, true);
  assert.equal(workspace.data.pipeline.positions.length, 0);
  finishEdit({revision: 'confirmed', pipeline});
  await new Promise(setImmediate);
  assert.equal(workspace.data.pipeline, pipeline);
  assert.equal(visible, false);
  finishRefresh();
  await saving;
});

for (const kind of ['positions', 'states']) {
  test(`only a confirmed empty stage skips the removal dialog for ${kind}`, async () => {
    const code = panels.slice(panels.indexOf('async function removePosition('), panels.indexOf('function routeRows(')) +
      panels.slice(panels.indexOf('function removalBlock('), panels.indexOf('function remove(kind,index)'));
    for (const [latest, confirmations] of [[[{cursor_key: 'somewhere-else'}], 0], [[{cursor_key: 'review'}], 1], [null, 1]]) {
      const workspace = {reference: {}, data: {ui: {mode: 'creator'}, workflows: []}};
      const pipeline = {positions: [], states: [], [kind]: [{key: 'review', name: 'Review'}]};
      const panel = {data: {asset: {pipeline}}};
      let dialogs = 0, saves = 0;
      const context = vm.createContext({
        S: {sel: null}, render() {}, owned: () => true, state: () => panel,
        host: () => ({request: async () => {
          if (!latest) throw Error('Read failed');
          return {workflows: latest};
        }}),
        RunTeamsLocale: {t: key => key}, confirmModal() { dialogs++; },
        remove: () => true, save: async () => { saves++; }, settings() {},
      });
      vm.runInContext(code, context);
      await context.removePosition(workspace, 'review');
      assert.equal(dialogs, confirmations);
      assert.equal(saves, 1 - confirmations);
    }
  });
}

test('removal changes the drawer only after a confirmed edit of its selected stage', async () => {
  const source = panels.slice(panels.indexOf('async function removePosition('), panels.indexOf('function routeRows('));
  const target = {type: 'source-pipeline', id: 'position', positionKey: 'review'};
  const other = {...target, positionKey: 'other'};
  const overview = {type: 'source-pipeline', id: 'settings'};
  for (const [initial, duringSave, expected] of [
    [null, null, null], [overview, overview, overview], [other, other, other],
    [target, target, overview], [target, other, other],
  ]) {
    const workspace = {data: {ui: {mode: 'creator'}}};
    const panel = {data: {asset: {pipeline: {positions: [{key: 'review'}]}}}};
    const ui = {sel: initial};
    const context = vm.createContext({
      S: ui, state: () => panel, owned: () => true,
      host: () => ({request: async () => ({workflows: []})}),
      removalBlock: () => '', remove: () => true, render() {},
      save: async (_retry, _s, confirmed) => {
        assert.equal(ui.sel, initial);
        assert.equal(panel.removalDrawer ?? null, initial);
        ui.sel = duringSave;
        confirmed();
      },
      select: kind => { assert.equal(kind, 'settings'); ui.sel = overview; },
    });
    vm.runInContext(source, context);
    await context.removePosition(workspace, 'review');
    assert.equal(ui.sel, expected);
    assert.equal(panel.removalDrawer, undefined);
  }
});

test('a repeated drawer render preserves the destination choice for the same position and revision', () => {
  const graph = {routing_policy:'flow-order', positions:[{key:'edit',kind:'employee'}], edges:[]};
  const panel = {data:{asset:{pipeline:graph}, source_revision:'r1'}};
  const selection = {id:'position',positionKey:'edit'}, workspace = {}, writes = [];
  const anchor = {dataset:{position:'edit',route:'completed',value:'removed'},isConnected:false};
  let choices;
  const context = vm.createContext({
    current:()=>workspace, owned:s=>s===workspace, state:()=>panel, S:{sel:selection},
    boardPreferences:()=>({}), defaultTone:()=>'', canCompleteHere:()=>false,
    STATUS_FIRST_ROUTING:'status-first', WAIT_FOR_INPUT:'wait-for-input',
    openMenu:(_,rows)=>{choices=rows;}, setRoute:(...args)=>writes.push(args),
  });
  vm.runInContext(panels.slice(panels.indexOf('function routeMenu('),panels.indexOf('function setRoute(')),context);
  context.routeMenu({currentTarget:anchor});
  choices[0].fn();
  assert.deepEqual(writes,[['edit','completed','']]);
  panel.data.source_revision='r2';
  choices[0].fn();
  assert.equal(writes.length,1);
  panel.data.source_revision='r1';
  context.S.sel={id:'position',positionKey:'other'};
  choices[0].fn();
  assert.equal(writes.length,1);
});

test('removing the last role preserves the roster and an unassigned member can take another role', () => {
  const asset = {employees:[{ref:'member',source:'employee.json'}],pipeline:{
    routing_policy:'flow-order',positions:[{key:'old',employee_ref:'member'}],edges:[]}};
  const workspace = {}, panel = {data:{asset}};
  const context = vm.createContext({current:()=>workspace,state:()=>panel,draft:()=>asset,crypto:require('node:crypto')});
  vm.runInContext(panels.slice(panels.indexOf('function add(kind,'),panels.indexOf('const flowKey=')),context);
  assert.equal(context.remove('positions',0),true);
  assert.equal(asset.employees.length,1);
  context.add('positions',{choice:{memberRef:'member',employeeName:'Reviewer',skill:{key:'review'}}});
  assert.equal(asset.pipeline.positions[0].employee_ref,'member');
  assert.equal(asset.employees.length,1);
});

test('a pinned team member appears inside its team when browsing and searching', () => {
  const html = fs.readFileSync('web/index.html','utf8');
  const member = {key:'reviewer',pipeline_groups:[{key:'app',name:'App',order:0}]};
  const independent = {key:'translator'};
  for(const search of ['', 'reviewer']){
    const context = vm.createContext({botListSearchQuery:()=>search,
      botListDeskRow:row=>'standalone:'+row.key,botListGroupMarkup:group=>group.key+'('+group.employees.map(e=>e.entry.key)+')'});
    vm.runInContext(html.slice(html.indexOf('function botListEmployeeRows('),html.indexOf('function botListStartupError')),context);
    assert.equal(context.botListEmployeeRows(search?[member]:[independent,member],new Set(['reviewer','translator'])),
      (search?'':'standalone:translator')+'app(reviewer)');
  }
});
