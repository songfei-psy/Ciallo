// Offline JavaScriptCore checks for non-graphical Mac builders.
// The application's 本机自检 also runs the adapters in real WKWebViews.
import Foundation
import JavaScriptCore

let js = JSContext()!
js.exceptionHandler = { _, exception in
    print("JavaScriptCore check failed",exception?.toString() ?? "unknown error")
    exit(1)
}
func read(_ name:String) throws -> String {
    try String(contentsOfFile:name,encoding:.utf8)
}
for (name,source) in [("controls","mac/Controls.js"),("sheet","mac/Sheet.js")] {
    js.evaluateScript("const \(name) = (\n"+(try read(source))+"\n);")
}
js.evaluateScript(#"""
function assert(value, message) { if(!value) throw Error(message) }
class Stub {
    constructor(text='') { this.innerText=this.textContent=text; this.attrs={}; this.values={}; }
    getClientRects(){return this.hidden ? [] : [1]}
    getAttribute(a){return this.attrs[a]??null}
    querySelectorAll(s){return this.values[s]||[]}
    querySelector(s){return this.querySelectorAll(s)[0]||null}
    closest(s){return s==='tr'?this.row:null}
    matches(){return false}
    contains(el){return el===this}
    click(){this.focus()}
    focus(){document.activeElement=this}
    blur(){document.activeElement=null}
    select(){this.selectionStart=0;this.selectionEnd=this.value.length}
    dispatchEvent(e){if(this.onEvent)this.onEvent(e);return true}
}
class HTMLInputElement extends Stub {
    set value(v){this.val=String(v)}
    get value(){return this.val||''}
}
class HTMLSelectElement extends Stub {}
class HTMLTextAreaElement extends Stub {}
class Event {constructor(type,options){Object.assign(this,options,{type})}}
class KeyboardEvent extends Event {}
const document=new Stub(), tab=new Stub('汇报名单'), box=new HTMLInputElement(), formula=new Stub()
const getComputedStyle=()=>({visibility:'visible'})
document.getElementById=id=>id==='alloy-simple-text-editor'?formula:null
document.values['input.bar-label']=[box]
document.values['[role="tab"]']=[tab]
const cells={D2:'Paper A',E2:'Paper B'}
box.onEvent=e=>{if(e.key==='Enter'){formula.innerText=cells[box.value];box.blur()}}
assert(sheet({op:'probe',arg:'汇报名单'}).ready,'toolbar')
for (let arg of ['D2','E2']) {
    assert(sheet({op:'enter',arg}).ok,'enter')
    const r=sheet({op:'read',arg})
    assert(r.selected && r.value===cells[arg],'paper')
}
assert(!sheet({op:'read',arg:'D2'}).selected,'stale cell')
assert(sheet({op:'enter',arg:'=INVALID'}).error,'invalid reference')
const room=new Stub('1234'), hidden=new Stub()
room.attrs.resid='21';hidden.hidden=true
document.values['.res-box[resid]']=[room,hidden]
const act=(steps,action,other={},transform=null)=>controls({steps,action,...other},transform)
assert(act([{css:'.res-box[resid]:visible'}],'map',{},els=>els.map(e=>e.getAttribute('resid'))).value.join()==='21','room')
let label=new Stub('会议主题'), block=new Stub(), field=new HTMLInputElement()
block.values.label=[label];block.values.input=[field];document.values['.el-form-item']=[block]
let steps=[{css:'.el-form-item:visible'},{has:[{css:'label'},{contains:{regex:'^会议主题$'}}]},{css:'input:visible,textarea:visible'}]
const sample='name " \\ \n  \''
assert(act(steps,'fill',{value:sample}).ok && field.value===sample,'SJTU field')
assert(act(steps,'key',{key:'Tab'}).ok && !document.activeElement,'blur')
let row=new Stub(), email=new Stub('邮箱')
document.values['*']=[email];email.row=row;row.values.input=[field]
steps=[{text:{string:'邮箱',exact:true}},{css:'xpath=ancestor::tr[1]'},{css:'input:visible'}]
assert(act(steps,'fill',{value:'example@example.org'}).ok,'PKU field')
assert(act(steps,'value').value==='example@example.org','PKU readback')
row.values.input.push(new HTMLInputElement())
assert(act(steps,'fill',{value:'wrong'}).invalid && field.value==='example@example.org','non-unique form')
"""#)
print("JavaScriptCore offline controls and sheet checks passed.")
