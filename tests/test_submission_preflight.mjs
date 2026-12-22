import assert from 'node:assert/strict';
import fs from 'node:fs';

const qml = fs.readFileSync(new URL('../desktop/qml/Main.qml', import.meta.url), 'utf8');
function method(name) {
    const body = qml.match(new RegExp('^    (function '+name+'\\([^\\n]*\\) \\{[\\s\\S]*?^    \\})','m'))
    assert.ok(body, name); return body[1];
}
// Exercise the actual admission handlers with controlled out-of-order asynchronous replies.
// Real subprocess and Qt-window coverage is separate, not substituted by this harness.
const test = new Function(`
    const actions=[]; let admissionPending=null,admissionSerial=0,jobPreflightKey='0';
    let workflowNotice='',jobPreflightFingerprint='', jobPreflightResult=null,params={};
    let selectedReady=true,inputCountValid=true,incompatibleSelection=false;
    let inlineMarkdown=false,workspaceMarkdownDraft='',workspaceJobId='',steps=[];
    let selected={id:'image.convert',params:[]},hasStudioPreview=false;
    const inputs=['/input.png'],output={text:'/result'};
    const presetManager={visible:true,notice:'',close(){this.visible=false}};
    const toolsById={'image.convert':{id:'image.convert',params:[{key:'format',default:'jpg'}]},
       'image.resize':{id:'image.resize',params:[]},'file.rename':{id:'file.rename',params:[]}};
    const presetTools = p => p.steps ? p.steps.map(s=>toolsById[s.tool]) : [toolsById[p.tool]],
          presetFits=()=>true, presetIdentity=()=>'identity', useSuggestion=()=>{};
    const openRenamePreview=(...a)=>actions.push(['rename',...a]), openStudioPreview=()=>actions.push(['studio']);
    const backend={jobs:[],startToolPreflight(token,ops,paths,dest,independent){actions.push(['inspect',token,ops,paths,dest,independent])},
      cancelToolPreflight(){actions.push(['cancel'])},
      submit(...a){actions.push(['submit',...a]);return 'job'},
      submitPreset(...a){actions.push(['preset',...a]);this.jobs.push({taskId:'preset-job'});return true}};
    ${['abandonChangedCheck','beginAdmission','finishAdmission','checkSelectedJob','submitSelected','presetFailure','runPreset'].map(method).join('\n')}
    return {actions,runPreset,submitSelected,presetManager,reply:(r={},ticket=String(admissionSerial))=>finishAdmission(ticket,r),
      change(){jobPreflightKey=String(Number(jobPreflightKey)+1);abandonChangedCheck()},
      setConflict(v){incompatibleSelection=v}, select(t,p){selected=t;hasStudioPreview=p},
      id:()=>workspaceJobId,current:()=>[workflowNotice,jobPreflightResult,jobPreflightFingerprint]};
`)();
const custom={tool:'image.convert',params:{format:'png'}}, linear={steps:[{tool:'image.resize'},{tool:'image.convert'}]};
test.runPreset(linear);
assert.deepEqual(test.actions.splice(0),[['inspect','1',linear.steps,['/input.png'],'/result',false]]);
test.reply({error:'预检阻止此操作'}); assert.equal(test.presetManager.notice,'预检阻止此操作');
assert.equal(test.presetManager.visible,true);
test.presetManager.visible=false; test.runPreset(custom); test.reply({error:'预检阻止此操作'});
assert.equal(test.current()[0],'预检阻止此操作'); assert.equal(test.actions.splice(0).length,1);
test.submitSelected(); test.reply({error:'页码越界'}); assert.equal(test.current()[1].error,'页码越界');
assert.equal(test.actions.splice(0).length,1);
test.runPreset(custom); test.reply(); assert.deepEqual(test.actions.splice(0)[1],['preset','identity','image.convert',[],['/input.png'],{format:'png'},'/result']);
assert.equal(test.id(),'preset-job');
test.runPreset({tool:'file.rename'}); test.reply(); assert.deepEqual(test.actions.splice(0)[1],['rename','identity']);
test.select({id:'pdf.compress',params:[]},true); test.submitSelected(); assert.deepEqual(test.actions.splice(0),[['studio']]);
test.select({id:'image.convert',params:[]},false); test.setConflict(true); test.submitSelected(); assert.deepEqual(test.actions,[]);
test.setConflict(false); test.submitSelected(); test.submitSelected(); assert.equal(test.actions.length,1);
const oldTicket=test.actions.splice(0)[0][1];
test.change(); test.change(); test.submitSelected(); test.reply({},oldTicket);
assert.deepEqual(test.actions.splice(0).map(a=>a[0]),['cancel','inspect']); assert.notEqual(test.id(),'job');
test.reply(); assert.deepEqual(test.actions.map(a=>a[0]),['submit']); assert.equal(test.id(),'job');
