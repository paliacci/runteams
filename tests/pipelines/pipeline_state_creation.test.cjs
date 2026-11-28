const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const test=require('node:test');
const source=fs.readFileSync('web/ui/source-pipelines.js','utf8');
const recovery=source.slice(source.indexOf(' const recoveryBlocked='),source.indexOf(' function taskWorkspace('));
function fixture(){
 const columns=['employee','approval','done','dropped','pool'].map(kind=>({key:kind,kind,name:kind,tone:'gray'}));
 const state={reference:{},data:{ui:{mode:'installed'},runtime:{status:'running'},workflows:[]}};
 const context=vm.createContext({S:{sel:null},current:()=>state,captureComposer(){},
  RunTeamsSourcePipelinePanels:{columns:()=>columns,columnAvatar:()=>''},
  boardWorkflows:()=>[],boardEmpty:()=>'',esc:String,ICON:()=>'',coreWorkflowCard:()=>'',
  composeCard:(_s,c)=>`<section data-compose="${c.key}"></section>`,queuedComposeCard:()=>''});
 vm.runInContext(recovery+source.slice(source.indexOf(' function board(){'),source.indexOf(' function workspace(){')),context);
 return {context,state,columns};
}
test('all visible board positions offer task creation and preserve state styling',()=>{
 const {context,columns}=fixture();const html=context.board();
 assert.equal((html.match(/class="addcard core-add-task"/g)||[]).length,5);
 for(const column of columns)assert.ok(html.includes(`class="addcard core-add-task" data-position="${column.key}"`));
 assert.equal((html.match(/column-status core-state-column/g)||[]).length,3);
});
test('paused boards disable creation; pending state admission keeps recovery on the same column',()=>{
 const {context,state}=fixture();state.data.runtime.status='paused';
 assert.equal((context.board().match(/ disabled>/g)||[]).length,5);
 state.pending={start_column_key:'done'};const html=context.board();
 assert.equal((html.match(/ disabled>/g)||[]).length,4);
 assert.match(html,/data-position="done" onclick="RunTeamsSourcePipelines.compose\(this.dataset.position\)" ><span data-app-i18n="pipelineBoard.checkTask"/);
});

test('the board opens before local action recovery and only sends writes after recovery succeeds', async () => {
 const reference={source_id:'fixture',pipeline_source:'pipelines/main.json'};
 const data={reference,name:'Review team',runtime:{status:'running'},workflows:[{id:12,title:'Existing task'}]};
 let rejectRecovery;
 const unavailable=new Promise((resolve,reject)=>{rejectRecovery=reject;});
 const requests=[];
 const context={
  S:{},_workspaceBusinessGeneration:0,workspaceAccountCacheToken:()=> 'account',workspaceDeviceStorageScope:()=> 'library',
  location:{search:'',hash:''},URLSearchParams,workspaceCaptureCurrent(){},captureConversationPanelDraft(){},
  saveRailLayout(){},cancelPageTransition(){},resetDetailWorkspace(){},render(){},setAppUrl:async()=>{},
  RunTeamsHost:{pipeline:{referenceFields:()=>['source_id','pipeline_source'],readCreationMode(){}}},
  RunTeamsWorkState:{ready:false,connect:()=>unavailable,getItem:()=>null},
  defaultChatConfig:()=>({}),document:{addEventListener(){}},setInterval(){},addEventListener(){},
  api:async(path)=>{
   const action=path.split('/').at(-1);requests.push(action);
   if(action==='conversation')throw Error('Mock only the startup receipt');
   return {};
  },
 };
 context.window=context;
 vm.runInNewContext(source,context);
 const board=context.RunTeamsSourcePipelines;
 const opening=board.openRoute({pageId:'1a234567'},{
  catalog:[{page_id:'1a234567',reference,name:data.name}],workspace:data,
 });
 await new Promise(setImmediate);
 assert.equal(board.current().data,data);
 assert.equal(board.current().recovering,true);
 assert.deepEqual(requests,[]);
 await assert.rejects(board.request('dispatch',{reference}),/操作记录/);
 await board.request('work',{reference,workflow_id:12});
 rejectRecovery(Error('Store unavailable'));
 await opening;
 assert.equal(board.current().data,data);
 assert.equal(board.current().errorKey,'pipelineBoard.recoveryReadFailed');
 await assert.rejects(board.request('control',{reference}),/操作记录/);
 context.RunTeamsWorkState.connect=async()=>{};
 await board.retryRecovery();
 assert.equal(board.current().errorKey,undefined);
 await board.request('control',{reference});
 assert.deepEqual(requests,['work','conversation','control']);
});
