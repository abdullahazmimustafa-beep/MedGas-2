'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { page } = require('./fakedom');
const T = require('../lib/takeoffRun');
const A = require('../lib/answers');
const E = require('../renderer/engines');
const L = require('../lib/learning');
const tick = () => new Promise((r) => setImmediate(r));
const eng = (version) => ({ name: 'medgas-architect', version });
test('5.2.1 supersedes 5.2 for new projects, existing project pins and saved stable alternatives survive', () => {
  const list = E.withFlags(['4.1', '5.0', '5.1', '5.2', '5.2.1'].map(eng));
  assert.equal(E.pickDefault(list, null).version, '5.2.1');
  assert.equal(E.pickDefault(list, eng('5.2')).version, '5.2.1');
  assert.equal(E.pickDefault(list, eng('4.1')).version, '4.1');
  assert.deepEqual(E.forNewProject(list, eng('5.2')).map(b => b.version), ['4.1', '5.2.1']);
  assert.equal(E.engineFor({bundle:eng('5.2')},list).version, '5.2');
});
test('descriptive notes stay descriptive after settlement and retain the original source', () => {
  const doc = L.empty();
  doc.entries.d = { kind:'description', state:'DISPUTED', answers:[{answer:'A',source:'a.dxf'}, {answer:'B',source:'b.dxf'}] };
  const r = L.settle(doc, 'd', 'B', '2026-01-01');
  assert.equal(r.entries.d.state,'described');
  assert.equal(L.listing(r)[0].state,'DESCRIBED');
  assert.equal(L.listing(r)[0].source,'b.dxf');
});
test('partial takeoff answers retain exact decimal place keys, full original targets and the drawing SHA', () => {
  const hash = 'a'.repeat(64);
  const keys = ['1.400000001,2.01','1.400000002,2.01'];
  const q = { id:'dead_end|A',kind:'dead_end',declare_units:{unit_types:['bedhead']},targets:[keys[1]],places:[{marks:{candidates:[{key:keys[1]}]}}] };
  const doc = T.emptyAnswers();
  doc.answers[q.id] = {value:{units:[keys[0]],unit_type:'bedhead',rest:null},targets:keys};
  const r = T.applyAnswers(doc,[q],[{qid:q.id,value:{units:keys,unit_type:'bedhead',rest:null}}],hash);
  assert.deepEqual(r.doc.answers[q.id].targets,keys);
  assert.equal(r.doc.sha256, hash);
  assert.equal(T.applyAnswers(r.doc,[q],[],'b'.repeat(64)).ok,false);
});
async function cards(lang) {
  const p=page(lang);
  p.load('i18n.js');p.load('questions.js');
  const view=p.h('main',{}), log=[];
  const cards=[
    {id:'A',stage:'legend',kind:'drawn_pipes',writes:'drawn_pipes',subjects:[{key:'drawing',length_m:10}],answers:[{value:'route_anew'},{value:'stop'}],one_round_default:{answers:{drawing:'route_anew'}}},
    {id:'B',stage:'legend',kind:'riser',writes:'risers',subjects:[{key:'F2',candidates:1}],answers:[{value:'none'}],pick:{kind:'point',writes:'risers'}}];
  let a=A.mergeAnswers(A.emptyAnswers(),cards[1],{action:'point',key:'F2',point:[10,11]});
  const api={ project:async()=>({name:'synthetic'}), questions:async()=>({ok:true,stage:'legend',questions:{one_round:{asked:2},cards}, choices:{B:A.choiceOf(a,cards[1])}}),
    questionImage:async()=>({ok:true,src:'test',transform:{origin:[0,12],scale:[1,1]}}),
    saveAnswer:async(_,r,id,choice)=>{if(api.delay)await api.delay;if(api.fail)return {ok:false,error:'stale-questions'};const c=cards.find(x=>x.id===id);a=A.mergeAnswers(a,c,choice);return {ok:true,choice:A.choiceOf(a,c)}},
    continueQuestions:async()=>{log.push('continue');return {ok:true,runId:'R3'}} };
  p.win.MGQuestions.init({h:p.h,api,view,go(){},toast(){},errText:r=>r.error,fmtDate:String,state:{info:{}}});
  await p.win.MGQuestions.view({projectId:'P1',runId:'R1'});await tick();
  return {view,api,log};
}
for(const lang of ['ar','en']){
  test(lang+' one-round pipe warning explains the actual default',async()=>{
    const {view}=await cards(lang);
    assert.doesNotMatch(view.textContent,/لا يُرسم شيء حتى تجيب|لا يُعتمد اقتراح بلا جوابك|nothing is routed until you do|No proposal is used without your answer/);
    assert.match(view.byClass('qs-def')[0].textContent, /تجاهل|يتجاهل|ستُتجاهل|ignore/i);
  });
  test(lang+' late save cannot repaint the wrong card, and continuation waits for persistence',async()=>{
    const {view,api,log}=await cards(lang);
    let release;api.delay=new Promise(r=>{release=r});
    view.byClass('qs-ans')[0].dispatch('click');await tick();
    view.byClass('qs-li')[1].dispatch('click');await tick();
    view.byClass('qs-foot')[0].byTag('button').at(-1).dispatch('click'); await tick();
    assert.equal(log.length,0);release();await tick();
    assert.equal(view.byClass('qs-kind')[0].textContent,view.querySelector('.qs-li.on').byClass('tt')[0].textContent);
    assert.equal(log.length,1);
  });
  test(lang+' replacing a saved riser point removes the marker',async()=>{
    const {view}=await cards(lang);view.byClass('qs-li')[1].dispatch('click');await tick();
    assert.equal(view.byClass('qs-marker')[0].hidden,false);
    view.byClass('qs-ans')[0].dispatch('click');await tick();
    assert.equal(view.byClass('qs-marker')[0].hidden,true);
  });
  test(lang+' failed saves block continuation until retried',async()=>{
    const {view,api,log}=await cards(lang);api.fail=true;
    view.byClass('qs-ans')[0].dispatch('click');await tick();
    view.byClass('qs-foot')[0].byTag('button').at(-1).dispatch('click');await tick();assert.equal(log.length,0);
    api.fail=false;view.byClass('qs-ans')[0].dispatch('click');await tick();
    view.byClass('qs-foot')[0].byTag('button').at(-1).dispatch('click');await tick();assert.equal(log.length,1);
  });
}

for (const lang of ['ar', 'en']) {
  test(lang + ' bed entry handles input events, invalid values, Arabic digits, and positive integer recovery on both screens', async () => {
    const p = page(lang), { h, win } = p;
    for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js', 'engines.js', 'newproject.js', 'takeoff.js']) p.load(f);
    const specs = [], view = h('main', {});
    const list = [{ ...eng('5.2.1'), legend:true }];
    const context = { h, view, state: { draft: { unit:'mm', drawing:'synthetic.dxf' }, bundles:list, settings:{}, info:{ units:['mm'] } },
      api: { createProject: async (s) => { specs.push(s); return {ok:false}; }, pickDxf:async()=> 'synthetic.dxf',
        startJob:async(s)=>{specs.push(s);return {ok:false};} },
      architect:()=>list, defaultBundle:()=>list[0], toast(){}, go(){}, errText:String, ERR:{} };
    win.viewNewProject(context);
    async function exercise(input, button) {
      for (const value of ['3.7','-5','x','0','١٢٣']) {
        input.value=value;input.dispatch('input');
        assert.equal(input.getAttribute('aria-invalid'),String(value!=='١٢٣'));
        button.dispatch('click');await tick();
      }
      assert.deepEqual(specs.map(i=>i.beds),[123]);
      specs.length=0;
    }
    await exercise(view.byClass('np-beds')[0], view.byClass('np-go')[0]);
    view.replaceChildren();win.MGTakeoff.init(context);await win.MGTakeoff.viewStart();
    view.byTag('button')[0].dispatch('click');await tick();view.byClass('np-unit')[0].dispatch('click');
    await exercise(view.byTag('input').find(i=>i.getAttribute('id')==='tkBeds'),view.byClass('next')[0].byTag('button')[0]);
  });
  test(lang + ' a completed calculation can still have over-limit paths and an estimated bed count', async () => {
    const p=page(lang);p.load('i18n.js');p.load('takeoff.js');
    const view=p.h('main',{});
    const calc={status:'COMPLETE',summary:{pressure_verdict:'over limit',paths_over_limit:3},hospital_beds:{value:250,basis:'ESTIMATE: example'},
      gases:{ O2:{pressure:true,limit:3,unit:'psi',pressure_verdict:'over limit',paths_over_limit:3,index_path:{verdict:'not judged'}} }};
    const result=T.resultView({status:'done',calc});
    p.win.MGTakeoff.init({h:p.h,view,api:{takeoffGet:async()=>({ok:true,meta:{unit:'mm'},view:result})}});
    await p.win.MGTakeoff.viewResult({runId:'T1'});
    assert.match(view.textContent,lang==='ar'?/تجاوز هبوط الضغط/:/Pressure drop exceeds/);
    assert.match(view.textContent,lang==='ar'?/عدد الأسرّة المقدّر 250/:/Estimated bed count: 250/);
    assert.match(view.byClass('calc-t')[0].textContent,lang==='ar'?/يتجاوز الحد/:/over limit/);
    assert.doesNotMatch(view.textContent,/undefined|NaN|Invalid Date|\[object Object\]/);
  });
}
