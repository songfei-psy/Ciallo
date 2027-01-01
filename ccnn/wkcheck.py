"""Offline smoke tests. The host permits only about:blank in diagnostic mode."""
from datetime import date
from . import portal, sjtu, pku, sheet
from . import webkit as wk


def exercise():
    for service in ("room","sjtu","pku","sheet"):
        with wk.context(service) as ctx:
            p=ctx.new_page()
            if service=="sheet":
                markup = """<button role="tab">汇报名单</button>
                    <input class="bar-label"><div id="alloy-simple-text-editor" style="min-height:18px"></div>
                    <script>
                    const fields={A1:"日期",B1:"姓名",C1:"汇报类型",D1:"备注",
                        A2:"2027.01.06",B2:"示例",C2:"文献汇报",D2:"First article",E2:"Second article"};
                    const b=document.querySelector("input");
                    b.onkeydown=e=>{if(e.key==="Enter"){document.querySelector("div").innerText=fields[b.value]||"";b.blur()}};
                    </script>"""
            elif service=="room":
                markup="""<h2>实验室教室使用情况</h2><div class="res-box" resid="21">1234 会议室</div>
                          <select id="date"><option>1</option><option>2</option></select>
                          <input type="checkbox"><div hidden>未显示</div>"""
            elif service=="sjtu":
                markup="""<div class="el-form-item"><label>会议主题</label><input></div>
                          <button onclick="this.innerText='已验证'">确定</button>"""
            else:
                markup="""<table><tr><td>邮箱</td><td><input></td></tr></table>
                          <button>提交审批</button><input placeholder="选择日期">
                          <div class="el-select-dropdown__item">100人</div>"""
            assert wk.call("fixture",page=p.handle,html='<!doctype html><meta charset="utf-8">'+markup)
            if service=="sheet":
                plan=sheet.read_grid(wk.Grid(p),date(2027,1,6))
                assert plan.title=="First article" and plan.additional[0].title=="Second article"
            elif service=="room":
                assert portal.authenticated(p)
                assert p.locator("div[hidden]").count()==1
                items=p.locator(".res-box[resid]:visible").evaluate_all("els=>els.map(el=>el.getAttribute('resid'))")
                assert items==["21"]
                p.locator("select").select_option(value="2")
                assert p.locator("select").input_value()=="2" and not p.locator("div[hidden]").is_visible()
                p.locator("input").check()
                assert p.locator("input").is_checked()
            elif service=="sjtu":
                field=sjtu.Cloud(p)._field("会议主题")
                field.fill("示例 · ' \"")
                field.press("Tab")
                assert field.input_value()=="示例 · ' \""
                p.get_by_role("button",name="确定",exact=True).click()
                assert p.get_by_text("已验证",exact=True).count()==1
                assert p.locator("button").inner_text()=="已验证"
            else:
                field=pku.field_at(p,"邮箱")
                pku.put(field,"example@example.org")
                assert p.get_by_role("button",name="提交审批",exact=True).count()==1
                assert p.get_by_placeholder("选择日期").count()==1
                assert pku.capacity_options(p)[0][0]==100
                another=ctx.new_page()
                assert ctx.pages==[p,another]
                another.close()
                assert ctx.pages==[p]
