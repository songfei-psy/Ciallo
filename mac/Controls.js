// Executed in a private WKContentWorld. No page can initiate a worker request.
(d, transform) => {
    const normalize = s => String(s || '').replace(/\u200b/g,'').replace(/\s+/g,' ').trim();
    const text = el => el.innerText ?? el.textContent ?? '';
    const visible = el => !!el && el.getClientRects().length > 0 &&
        !['hidden','collapse'].includes(getComputedStyle(el).visibility);
    const enabled = el => !el.matches(':disabled') && !el.closest('[aria-disabled="true"]');
    function matches(value, rule) {
        const s = normalize(value);
        if ('regex' in rule) return new RegExp(rule.regex,rule.ignoreCase ? 'i':'').test(s);
        return rule.exact ? s === normalize(rule.string) : s.includes(normalize(rule.string));
    }
    function names(e) {
        const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/);
        return [e.getAttribute('aria-label'), ids.map(i=>document.getElementById(i)?.textContent).join(' '),
            e.title, e.innerText, e.textContent, ...Array.from(e.labels || [],text),
            ...(e.matches('input[type=button],input[type=submit]')?[e.value]:[])].filter(Boolean);
    }
    function css(parent, selector) {
        if (selector === 'xpath=ancestor::tr[1]') return [parent.closest('tr')].filter(Boolean);
        const found = new Set();
        for (const part of selector.split(',')) {
            // The table header and pagination controls have :visible on an
            // ancestor. Filter that node before selecting the descendants.
            let scope=[parent];
            for(const layer of part.trim().split(/(?<=:visible)\s+/)) {
                const spec=layer.replace(/:visible/g,'').trim();
                scope=scope.flatMap(node=>[...node.querySelectorAll(spec)]);
                if(layer.includes(':visible')) scope=scope.filter(visible);
            }
            for(const e of scope) found.add(e);
        }
        return [...found];
    }
    function find(parent,s) {
        if ('css' in s) return css(parent,s.css);
        if ('role' in s) {
            const selectors = {
                button:'button,[role=button],input[type=button],input[type=submit]',
                checkbox:'input[type=checkbox],[role=checkbox]', link:'a[href],[role=link]'
            };
            // Prefer the native checkbox over a wrapping label with role=checkbox.
            return css(parent,selectors[s.role]).filter(e=>names(e).some(n=>matches(n,s.name)))
                .filter(e=>s.role!=='checkbox'||!e.querySelector('input[type=checkbox]'));
        }
        if ('placeholder' in s)
            return css(parent,'[placeholder]').filter(e=>matches(e.placeholder,s.placeholder));
        if (!('text' in s)) throw Error('unsupported locator');
        const leaves = [...parent.querySelectorAll('*')].filter(e=>!e.matches('script,style,template,noscript')
            && matches(e.textContent,s.text));
        return leaves.filter(e=>!leaves.some(ch=>ch!==e && e.contains(ch)));
    }
    function resolve(parent,steps) {
        let nodes = [parent];
        for (const s of steps) {
            if ('index' in s) nodes = [nodes.at(s.index)].filter(Boolean);
            else if ('contains' in s) nodes = nodes.filter(n=>matches(n.textContent,s.contains));
            else if ('has' in s) nodes = nodes.filter(n=>resolve(n,s.has).length);
            else nodes = [...new Set(nodes.flatMap(n=>find(n,s)))];
        }
        return nodes;
    }
    const ok = (value=true) => ({ok:true,value});
    const retry = {wait:true}, bad = {invalid:true};
    const nodes = resolve(document,d.steps), e = nodes[0];
    switch (d.action) {
        case 'count': return ok(nodes.length);
        case 'texts': return ok(nodes.map(text));
        case 'map': return ok(transform(nodes));
        case 'wait':
            if(nodes.length>1) return bad;
            if(d.state==='hidden') return visible(e)?retry:ok();
            if(d.state==='attached') return e?ok():retry;
            return visible(e)?ok():retry;
        case 'visible': return nodes.length>1?bad:ok(visible(e));
    }
    if (!nodes.length) return retry;
    if (nodes.length!==1) return bad;
    const fire = event => e.dispatchEvent(new Event(event,{bubbles:true,composed:true}));
    function value(v) {
        const proto = e instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype :
            e instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto,'value').set.call(e,v);
        fire('input');
        fire('change');
    }
    const key = (type,k) => {
        const code = k==='Tab'?9:k.charCodeAt(0);
        e.dispatchEvent(new KeyboardEvent(type,{key:k,code:k==='Tab'?'Tab':'Digit'+k,
            keyCode:code,which:code,bubbles:true,cancelable:true,composed:true}));
    };
    switch(d.action) {
        case 'text': return ok(text(e));
        case 'attr': return ok(e.getAttribute(d.name));
        case 'value': return ok(e.value);
        case 'enabled': return ok(enabled(e));
        case 'editable': return ok(enabled(e)&&!e.readOnly);
        case 'checked': return ok(e.checked ?? (e.getAttribute('aria-checked')==='true'));
        case 'eval': return ok(transform(e));
        case 'box': {
            if(!visible(e)) return ok(null);
            let r=e.getBoundingClientRect();
            return ok({width:r.width,height:r.height});
        }
    }
    if (!visible(e) || !enabled(e)) return retry;
    switch (d.action) {
        case 'trial': return ok();
        case 'fill':
            if(e.readOnly) return bad;
            e.focus();value(d.value);return ok();
        case 'blur': e.blur();return ok();
        case 'selectText': e.focus();e.select();return ok();
        case 'key':
            if(d.key!=='Tab') return bad;
            key('keydown',d.key);e.blur();key('keyup',d.key);return ok();
        case 'type':
            if(e.readOnly || !/^[0-9]$/.test(d.value)) return bad;
            key('keydown',d.value);
            const start=e.selectionStart ?? e.value.length, end=e.selectionEnd ?? start;
            value(e.value.slice(0,start)+d.value+e.value.slice(end));
            key('keyup',d.value);return ok();
        case 'select':
            if(!Array.from(e.options).some(o=>!o.disabled&&o.value===d.value)) return bad;
            value(d.value);return ok();
        case 'check': if(!e.checked)e.click();return ok();
        case 'click': {
            e.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
            let r=e.getBoundingClientRect(),pos=d.position||{x:r.width/2,y:r.height/2};
            if(pos.x<0||pos.y<0||pos.x>=r.width||pos.y>=r.height)return bad;
            let clientX=r.left+pos.x,clientY=r.top+pos.y;
            if(d.position) {
                // Calendar uses page coordinates. Do not dispatch on another booking.
                window.scrollBy(0,clientY-window.innerHeight/2);
                clientY=e.getBoundingClientRect().top+pos.y;
            }
            let target=document.elementFromPoint(clientX,clientY);
            if(!target||!e.contains(target)||target.closest('.event-box')&&d.position)return retry;
            const opts={bubbles:true,composed:true,cancelable:true,view:window,clientX,clientY};
            if(target.dispatchEvent(new MouseEvent('mousedown',{...opts,buttons:1}))) e.focus();
            target.dispatchEvent(new MouseEvent('mouseup',opts));
            if(!e.isConnected)return bad;
            target.dispatchEvent(new MouseEvent('click',opts));return ok();
        }
        default: return bad;
    }
}
