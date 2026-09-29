"""Exercise rendering functions with hostile strings in a disposable blank browser page."""

from pathlib import Path
import json, os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(
    os.environ.get("HELPDESK_RENDER_OUTPUT", ROOT / "verification-rendering")
).resolve()
OUT.mkdir(parents=True, exist_ok=False)
checks = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        headless=True, executable_path=os.environ.get("ASTRA_BROWSER_EXECUTABLE")
    )
    page = browser.new_page()
    page.set_content(
        '<body data-page=""><div id="fixture"></div><div id="ticket-title"></div><div id="ticket-status-chip"></div><div id="ticket-meta"></div><form id="ticket-update-form"><input name="subject"><select name="status"></select><select name="priority"></select></form><select id="ticket-team"></select><select id="ticket-assignee"></select><div id="ticket-messages"></div></body>'
    )
    page.add_script_tag(path=str(ROOT / "app/static/app.js"))
    hostile = '<img src=x onerror="window.injected=true"><script>window.injected=true</script>&"'
    page.evaluate("value=>{window.hostile=value;window.injected=false}", hostile)

    def check(name, source):
        try:
            result = page.evaluate(source)
            assert result is True, result
            assert page.evaluate(
                'window.injected === false && document.querySelectorAll("#fixture img, #fixture script, #ticket-meta img, #ticket-meta script, #ticket-messages img, #ticket-messages script").length === 0'
            )
            checks.append({"name": name, "passed": True})
        except Exception as error:
            checks.append({"name": name, "passed": False, "error": str(error)})
            raise
        finally:
            (OUT / "results.json").write_text(
                json.dumps(
                    {
                        "passed": len(checks) == 5 and all(c["passed"] for c in checks),
                        "total": len(checks),
                        "checks": checks,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

    check(
        "ticket list treats subject requester team status and priority as text",
        """() => {
      const container=document.querySelector('#fixture');window.selected=null;
      renderTicketList([{id:1,number:2,subject:hostile,requester:{name:hostile},status:hostile,priority:hostile,team:{name:hostile}}],container,id=>window.selected=id,null);
      container.querySelector('button').click();
      return selected===1 && container.textContent.includes(hostile) && container.querySelectorAll('img,script').length===0;
    }""",
    )
    check(
        "message body author and attachment names stay literal while newlines remain visible",
        """() => {
      const container=document.querySelector('#fixture');
      renderMessages([{kind:'public_reply',body:hostile+'\\nsecond line',author_name:hostile,created_at:'2026-09-09T00:00:00Z',attachments:[{filename:hostile}]}],container);
      const body=container.querySelector('p');
      return body.textContent===hostile+'\\nsecond line' && body.style.whiteSpace==='pre-wrap' && container.querySelector('a').textContent.includes(hostile);
    }""",
    )
    check(
        "ticket metadata never parses requester or assignment fields as markup",
        """() => {
      const state={};
      renderTicketDetail({id:7,number:8,subject:hostile,status:'open',priority:'normal',requester:{name:hostile,email:hostile},team:{id:1,name:hostile},assignee:{id:2,name:hostile},first_response_due_at:null,messages:[]},state);
      return state.activeTicketId===7 && document.querySelector('#ticket-meta').textContent.includes(hostile);
    }""",
    )
    check(
        "select placeholder and option label remain text",
        """() => {
      const container=document.querySelector('#fixture');container.replaceChildren();const select=document.createElement('select');container.append(select);
      fillSelect(select,[{id:3,name:hostile}],hostile);
      return select.options.length===2 && select.options[0].textContent===hostile && select.options[1].textContent===hostile && select.options[1].value==='3';
    }""",
    )
    check(
        "admin list helper accepts nodes with literal text",
        """() => {
      const container=document.querySelector('#fixture');
      renderSimpleList([{name:hostile,description:hostile}],container,item=>[textElement('strong',item.name),textElement('div',item.description)]);
      return container.textContent===hostile+hostile && container.children.length===1;
    }""",
    )
    browser.close()
print(json.dumps({"passed": True, "total": len(checks)}))
