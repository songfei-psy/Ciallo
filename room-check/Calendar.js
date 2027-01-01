({ op, day, room, topic, rid }) => {
  const text = s => (s || "").replace(/\u200b/g, "").replace(/\s+/g, " ").trim();
  const key = s => text(s).normalize("NFKC").toLowerCase().replace(/\s+/g, "");
  const visible = el => !!el && el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility !== "hidden" && getComputedStyle(el).display !== "none";
  const nodes = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const one = s => document.querySelector(s);
  if (!document.body || document.readyState !== "complete") return "WAIT";
  if (nodes('input[type="password"]').some(visible)) return "LOGIN";
  const body = text(document.body.innerText);
  if (!body.includes("实验室教室使用情况")) return "WAIT";
  if (op === "inspect") return "SIGNED";
  const pattern = "[0-9]{3,5}[A-Z]?(?:-[0-9A-Z]{1,3})?";
  if (op === "directory") {
    const cards = nodes(".res-box[resid]").filter(visible);
    if (!cards.length) return "WAIT";
    const names = new Map(), resources = new Map();
    const heading = new RegExp("^(?:王克桢楼|王克楨楼)?\\s*(?:会议室\\s*)?(" + pattern +
        ")\\s*(?:会议室|教室|室)?(?:\\s*[（(]\\s*[0-9]+\\s*人\\s*[)）])?$");
    function add(map,k,v) { if (!map.has(k)) map.set(k,new Set()); map.get(k).add(v); }
    for (const e of cards) {
      const match = heading.exec(text(e.innerText.trim().split(/\n/)[0]).toUpperCase());
      const id = e.getAttribute("resid");
      if (!match || !/^[1-9][0-9]{0,8}$/.test(id)) continue;
      add(names,match[1],id); add(resources,id,match[1]);
    }
    const ids = names.get(room);
    if (!ids || ids.size !== 1) return "NO_ROOM";
    const id = [...ids][0];
    return resources.get(id).size === 1 ? "ID_" + id : "NO_ROOM";
  }
  const url = new URL(location.href);
  if (!["/","/index.php"].includes(url.pathname) ||
      ![["co","res"],["ac","view"],["resid",rid]].every(([k,v]) =>
      url.searchParams.getAll(k).length === 1 && url.searchParams.get(k) === v)) return "BAD_PAGE";
  const re = new RegExp("(?<![0-9A-Z-])(" + pattern + ")\\s*(?:会议室|教室|室)?\\s*使用情况","g");
  const names = [...body.toUpperCase().matchAll(re)].map(m => m[1]);
  if (!names.length || names.some(n => n !== room)) return "HEADING";
  if (nodes("#inputTitle, #smtBtn, #ckb_agree").some(visible)) return "FORM";
  const cal = one("#calendar"), field = one("#inputDatetoSearch"), search = one("#btnSearch");
  if (!cal || !visible(field) || !visible(search)) return "WAIT";
  if (op === "search") {
    if (nodes("#inputDatetoSearch").length !== 1 || nodes("#btnSearch").length !== 1 ||
        !(field instanceof HTMLInputElement) || field.disabled || search.disabled ||
        !/^\d{4}-\d{2}-\d{2}$/.test(day) || search.closest(".modal") ||
        (search.form && search.form.querySelector("#smtBtn,#ckb_agree"))) return "BAD_SEARCH";
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,day);
    if (field.value !== day) return "BAD_SEARCH";
    field.dispatchEvent(new Event("input", {bubbles:true}));
    if (one("#btnSearch") !== search || field.value !== day) return "BAD_SEARCH";
    search.click();
    return "SEARCHED";
  }
  if (op !== 'read') return 'BAD_PAGE';
  const d = new Date(day + "T12:00:00Z"), index=(d.getUTCDay()+6)%7;
  const days = Array.from({length:7},(_,i)=>new Date(d.getTime()+(i-index)*86400000));
  const namesD = "Mon Tue Wed Thu Fri Sat Sun".split(" ");
  const months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  const label = dt => months[dt.getUTCMonth()] + " " + dt.getUTCDate();
  const full = dt => dt.getUTCFullYear() + " " + label(dt);
  const cols = nodes("#cal-body .cal-day-box");
  const headers = nodes("#cal-header .weekday-box").map(e=>text(e.innerText));
  if (!text(cal.innerText).includes(full(days[0])+" ~ "+full(days[6])) ||
      headers.length!==7 || cols.length!==7 ||
      headers.some((v,i)=>v!==label(days[i])+", "+namesD[i])) return "WEEK";
  const axis = nodes("#cal-body .time-box").map(e=>text(e.innerText));
  if (axis.length!==14 || axis.some((v,i)=>v!==(i+8)+":00")) return "AXIS";
  if (nodes('[aria-busy="true"],.loading,.spinner').some(visible)) return "WAIT";
  let hits=[];
  for (const e of nodes(".event-box",cols[index])) {
    const times=nodes(".event-title", e), names=nodes(".event-body",e);
    if (times.length!==1 || names.length!==1) return "BAD_EVENT";
    const parts=/^([01]?\d|2[0-3]):([0-5]\d)\s*[-–~至]\s*([01]?\d|2[0-3]):([0-5]\d)$/.exec(text(times[0].innerText));
    if(!parts) return "BAD_EVENT";
    const a=+parts[1]*60+(+parts[2]), b=+parts[3]*60+(+parts[4]);
    if (a>=b) return "BAD_EVENT";
    if (b<=1140 || a>=1260) continue;
    const title=key(names[0].innerText);
    if (!title) return "BAD_EVENT";
    hits.push(a===1140 && b===1260 && title===key(topic) ?
      (e.innerText.includes("未审核") ? "PENDING" : "MATCH") : "BUSY");
  }
  return hits.length>1 ? "AMBIGUOUS" : (hits[0] || "NOT_SEEN");
}
