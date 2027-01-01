({op,arg}) => {
    const norm = t => (t || '').replace(/\u200b/g,'').replace(/\s+/g,' ').trim();
    const visible = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
    const box = document.querySelector('input.bar-label');
    const formula = document.getElementById('alloy-simple-text-editor');
    const tabs = Array.from(document.querySelectorAll('[role="tab"]')).filter(visible);
    const tab = tabs.find(e => [e.innerText, e.textContent, e.getAttribute('aria-label'), e.title].some(t => norm(t) === arg));
    const ready = visible(box) && visible(formula);
    if (op === 'probe')
        return {tab:!!tab, tabs:tabs.length>0, ready, loaded:document.readyState==='complete',
            login:!!document.querySelector('input[type=password]')};
    if (op === 'select') {
        if (!tab) return {error:'missing-tab'};
        tab.click();
        return {ok:true};
    }
    if (!ready) return {error:'missing-toolbar'};
    if (!/^[A-Z]{1,3}[1-9][0-9]{0,3}$/.test(arg)) return {error:'invalid-reference'};
    if (op === 'enter') {
        if (box.readOnly || box.disabled) return {error:'read-only-address'};
        box.click();
        box.focus();
        if (document.activeElement !== box) return {error:'address-focus'};
        box.select();
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box,arg);
        box.dispatchEvent(new Event('input', {bubbles:true}));
        if (document.activeElement !== box || box.value.toUpperCase() !== arg)
            return {error:'address-rejected'};
        const key = new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,which:13,bubbles:true,cancelable:true,composed:true});
        if (key.keyCode !== 13) Object.defineProperty(key,'keyCode',{get:()=>13});
        if (key.which !== 13) Object.defineProperty(key,'which',{get:()=>13});
        box.dispatchEvent(key);
        return {ok:true};
    }
    if (op === 'read') {
        const selected = document.activeElement !== box && box.value.toUpperCase() === arg;
        return selected ? {selected:true,value:norm(formula.innerText)} : {selected:false,focused:document.activeElement===box};
    }
    return {error:'unknown-action'};
}
