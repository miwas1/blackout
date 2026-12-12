"""The report: one self-contained HTML page and a JUnit XML file, both from results.json."""
import html
import json
import re
import xml.etree.ElementTree as ET

from . import __version__, model, trace
from .explain import (CLASS_BLURB, ack_label, call_label, cell_statuses, cut_range, cut_timing, finding_sentences,
                      headline, live_sentence, problem_counts, problems, replay_command)

STATUS_WORDS = {
    "ok": "holds",
    "certain": "broken, and made durable by the program's own sync",
    "timer": "broken, if the periodic snapshot lands here",
    "na": "does not apply yet: its ack has not gone out",
    "hold": "no snapshot can land here: snapshots are held off",
    "unknown": "not analysed",
}
LEGEND = {
    "ok": "the rule holds on this disk",
    "certain": "rule broken, and the program's own sync makes this disk durable",
    "timer": "rule broken, if the periodic snapshot lands here",
    "na": "the rule does not apply yet: its ack has not gone out",
    "hold": "no snapshot can land here: the program holds snapshots off",
    "unknown": "not analysed",
}
ICON = {"ok": "ok", "certain": "x", "timer": "clock", "na": "dash", "hold": None, "unknown": "q"}


def _e(text):
    return html.escape(str(text), quote=True)


def _icon(name, cls=""):
    return '<svg class="ic %s" aria-hidden="true"><use href="#i-%s"/></svg>' % (cls, name)


def _positions(doc, out_dir):
    """Everything the page shows about each position 0..N, ready to embed as JSON."""
    scn, calls = doc["scenario"], doc["calls"]
    n = len(calls)
    states = [doc["initial_state"]] + [c["state"] for c in calls]
    timeline = model.Model(n, [c["k"] for c in calls if c["own_sync"]])
    cells = cell_statuses(doc)
    acks_after = {}
    for a in doc["acks"]:
        acks_after.setdefault(a["after_call"], []).append(ack_label(a))
    calls_by_state = {}
    for k, sid in enumerate(states):
        if sid:
            calls_by_state.setdefault(sid, []).append(k)
    missing = {entry["call"]: entry["reason"] for entry in doc.get("missing_snapshots", [])}

    out = []
    for k in range(n + 1):
        call = calls[k - 1] if k else None
        sid = states[k]
        first, last = timeline.cuts_recovering_to(k)
        if k in missing:
            when = "Blackout could not reconstruct this state (%s)." % missing[k]
        elif sid is None:
            when = ("The program was holding snapshots off when it made this call, so no snapshot "
                    "can be taken here. A power cut can never come back to this point.")
        elif timeline.is_sync(k):
            what = "the disk before the workload" if k == 0 else "made durable by the program's own sync"
            when = ("This state is %s. A power cut %s can recover it, unless the periodic "
                    "snapshot has fired since." % (what, cut_range(first, last, n)))
        else:
            when = ("A power cut can recover this state only if the periodic snapshot fired "
                    "after call %d and before the next call. If it did, that is true for a power "
                    "cut %s." % (k, cut_range(first, last, n)))
        state = doc["states"].get(sid) if sid else None
        rules = []
        for rule in scn["rules"]:
            status = cells[rule["name"]][k]
            outcome = state["rules"][rule["name"]] if state else {}
            rules.append({"name": rule["name"], "check": rule["check"], "status": status,
                          "words": STATUS_WORDS[status],
                          "output": outcome.get("output", "") if status not in ("na", "hold") else ""})
        out.append({
            "k": k,
            "label": call_label(call, scn["mount"]) if call else "before the workload",
            "name": call["name"] if call else "start",
            "object": call["detail"].replace(scn["mount"].rstrip("/") + "/", "").split(" ")[0] if call else "",
            "sync": bool(call and call["own_sync"]),
            "held": bool(call and call["under_hold"]),
            "acks": acks_after.get(k, []),
            "state": sid,
            "same_as": [j for j in calls_by_state.get(sid, []) if j != k],
            "when": when,
            "window": [first, last] if sid else None,
            "missing": k in missing,
            "analysed": bool(state and state["analysed"]),
            "unanalysed_reason": state.get("unanalysed_reason", "") if state else "",
            "recovery": state["recover"] if state else None,
            "chk": state["chkqnx6fs"] if state else None,
            "retry": state.get("retry") if state else None,
            "rules": rules,
            "replay": replay_command(out_dir, k) if sid else None,
        })
    return out


CSS = """
:root{color-scheme:light dark;--page:#f3f5f8;--surface:#fff;--ink:#162333;--ink2:#536171;--line:#dbe2ea;--axis:#a8b6c5;
--good:#00875f;--good-text:#00674c;--critical:#b92b42;--fail-text:#a22036;--serious:#a95c16;--warning:#fbb315;
--review-text:#875111;--accent:#075ab8;--sel:#eaf2fd;--code:#edf2f7}
@media (prefers-color-scheme:dark){:root{--page:#0c141e;--surface:#13202e;--ink:#eaf0f7;--ink2:#a7b6c8;
--line:#2c3e51;--axis:#586c82;--good-text:#79e2b5;--fail-text:#ff9aaa;--review-text:#ffc781;
--accent:#90beff;--sel:#20374f;--code:#0e1925}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 16px 56px}
h1{font-size:clamp(26px,4vw,40px);line-height:1.15;margin:5px 0 16px;overflow-wrap:anywhere}
h2{font-size:17px;margin:0 0 4px}
h3{font-size:15px;margin:0 0 6px}
p{margin:0 0 10px}
code,pre,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px}
pre{background:var(--code);border-radius:6px;padding:8px 10px;margin:4px 0 10px;overflow-x:auto;white-space:pre-wrap;word-break:break-word}
.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink2);margin:0}
.hint{color:var(--ink2);font-size:13px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin:0 0 16px}
.ic{width:16px;height:16px;flex:none;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
a{color:var(--accent);text-underline-offset:3px}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.report-nav{display:flex;gap:5px 18px;flex-wrap:wrap;margin:0 0 20px;font-size:14px}
.verdict{--tone:var(--good-text);display:flex;gap:12px;align-items:flex-start;border:1px solid var(--line);border-left:4px solid var(--tone);padding:12px 16px;background:var(--surface);border-radius:10px;margin:0 0 14px}
.verdict.bad,.outcome.failed{--tone:var(--fail-text)}
.verdict.incomplete,.outcome.incomplete{--tone:var(--review-text)}
.verdict .ic{width:22px;height:22px;margin-top:3px;color:var(--tone)}
.verdict strong{display:block;color:var(--tone);font-size:17px}
.verdict span{display:block;color:var(--ink2);overflow-wrap:anywhere}
.cut-comparison h2{font-size:21px}
.cut-pair{border-top:1px solid var(--line);padding:10px 0 0;margin:10px 0 0}
.cut-pair summary{margin-bottom:6px}
.cut-pair:target,.live-cut:target{scroll-margin-top:12px}
.cut-ack{font-size:13px;margin:8px 0}
.cut-ack code{white-space:pre-wrap;overflow-wrap:anywhere}
.cut-table{table-layout:fixed}
.cut-table th,.cut-table td{padding:8px;overflow-wrap:anywhere}
.cut-table thead th{background:var(--code);color:var(--ink)}
.cut-table thead th:first-child{width:27%}
.cut-table pre{background:none;margin:0;padding:0}
.cut-table .outcome{color:var(--tone,var(--good-text));font-weight:650}
.cut-table .untested{color:var(--ink2)}
.cut-table .changed{background:var(--sel);font-weight:650}
.cut-table button{white-space:normal;text-align:left}
.cut-table code{font-size:inherit}
.live-cut{border-top:1px solid var(--line);padding-top:12px;margin-top:14px}
.jump-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:12px}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:0 0 16px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.tile b{display:block;font-size:26px;line-height:1.15}
.tile span{color:var(--ink2);font-size:13px}
.meta{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px;margin:0;font-size:14px}
.meta dt{color:var(--ink2)}.meta dd{margin:0}
.scroller{overflow-x:auto;padding-bottom:4px}
.grid{display:grid;grid-template-columns:minmax(150px,230px) repeat(var(--cols),minmax(var(--colw),1fr));row-gap:6px;position:relative;min-width:min-content;padding-right:16px}
.rowlabel{font-size:13px;padding:2px 10px 2px 0;align-self:center;position:sticky;left:0;background:var(--surface);z-index:3}
.rowlabel small{color:var(--ink2);display:block}
.colhead{text-align:center;font-size:12px;padding:6px 2px 2px;min-width:0}
.colhead b{display:block;font-size:13px}
.colhead .nm{display:block;font-family:ui-monospace,Menlo,Consolas,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.colhead .ob{display:block;color:var(--ink2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.compact .colhead .nm,.compact .colhead .ob{display:none}
.ev{display:flex;flex-direction:column;gap:2px;align-items:center;justify-content:flex-end;min-height:38px;font-size:11px;border-bottom:1px solid var(--axis);padding-bottom:4px}
.chip{display:inline-flex;align-items:center;gap:3px;border:1px solid var(--axis);border-radius:10px;padding:0 6px;line-height:16px;white-space:nowrap;background:var(--surface)}
.chip .ic{width:10px;height:10px}
.chip.sync{border-color:var(--ink);font-weight:600}
.chip.sync .ic{fill:currentColor}
.chip.ack{color:var(--accent);background:var(--sel);border-color:var(--accent);font-weight:650}
.chip.ack .ic{color:var(--accent)}
.chip.held{border-style:dashed}
.compact .chip span{display:none}.compact .chip{padding:0 3px}.compact .chip.ack{margin-right:0;align-self:center}
.cell{display:flex;align-items:center;justify-content:center;height:30px;margin:0 2px;border-radius:5px;border:1px solid var(--line)}
.cell.ok{color:var(--good-text)}
.cell.certain{background:var(--critical);border-color:var(--critical);color:#fff}
.cell.timer{background:var(--serious);border-color:var(--serious);color:#fff}
.cell.na{color:var(--ink2);border-color:transparent}
.cell.hold{border-color:transparent;background:repeating-linear-gradient(45deg,var(--line) 0 3px,transparent 3px 7px)}
.cell.unknown{background:var(--warning);border-color:var(--warning);color:#0b0b0b}
.hit{background:none;border:0;border-radius:8px;cursor:pointer;z-index:2;padding:0;margin:0 1px}
.hit:hover{background:color-mix(in srgb,var(--accent) 9%,transparent)}
.hit[aria-pressed=true]{background:color-mix(in srgb,var(--accent) 14%,transparent);outline:2px solid var(--accent);outline-offset:-2px}
.hit:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.winrow{height:22px;position:relative}
.winbar{height:8px;margin:7px 3px 0;border-radius:4px;background:var(--accent);opacity:.85}
.winlabel{font-size:12px;color:var(--ink2)}
.legend{list-style:none;display:flex;flex-wrap:wrap;gap:6px 18px;padding:0;margin:12px 0 0;font-size:13px;color:var(--ink2)}
.legend li{display:flex;align-items:center;gap:6px}
.legend .cell{width:26px;height:20px;margin:0}
.badge{display:inline-flex;align-items:center;gap:6px;border-radius:12px;padding:1px 10px;font-size:12px;font-weight:600;letter-spacing:.02em;text-transform:uppercase;color:#fff;background:var(--critical)}
.badge.timer{background:var(--serious)}
.badge .ic{width:12px;height:12px}
.finding h3{margin:8px 0 4px;font-size:16px}
.finding .blurb{color:var(--ink2);font-size:13px}
.says{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:4px 12px;font-size:13px;margin:8px 0}
.says dt{color:var(--ink2);overflow-wrap:anywhere}.says dd{margin:0;font-family:ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere}
.live{display:flex;gap:8px;align-items:flex-start;border-left:3px solid var(--good);padding:4px 10px;margin:8px 0;font-size:14px}
.live .ic{color:var(--good-text);margin-top:3px}
.flist{list-style:none;margin:0;padding:0}
.flist li{display:grid;grid-template-columns:250px 1fr;gap:12px;align-items:start;padding:7px 0;border-bottom:1px solid var(--line);font-size:14px}
.flist li:last-child{border-bottom:0}
.flist .badge{justify-self:start}
.seen{color:var(--good-text);font-weight:600}
@media (max-width:700px){.flist li{grid-template-columns:1fr}}
.cmd{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.cmd code{background:var(--code);padding:4px 8px;border-radius:6px;overflow-wrap:anywhere;min-width:0}
button.small{font:inherit;font-size:12px;border:1px solid var(--axis);background:var(--surface);color:var(--ink);border-radius:6px;padding:2px 9px;cursor:pointer}
button.small:hover{border-color:var(--accent)}
.around{list-style:none;padding:0;margin:6px 0 12px;font-size:13px}
.around li{display:grid;grid-template-columns:34px 1fr;gap:6px;padding:2px 6px;border-radius:5px}
.around li.here{background:var(--sel);font-weight:600}
.around li.cut{display:block;border-top:2px dashed var(--critical);color:var(--critical);font-size:12px;font-weight:600;margin:3px 0;padding:1px 6px 0}
.around .tags{color:var(--ink2);font-weight:400}
.rule{display:grid;grid-template-columns:34px 1fr;gap:8px;margin:0 0 8px}
.rule .cell{margin:0;width:30px}
.rule .nm{font-weight:600}
.rule .wd{color:var(--ink2);font-size:13px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--ink2);font-weight:600}
td .cell{width:26px;height:20px;margin:0;display:inline-flex}
details summary{cursor:pointer;font-weight:600}
footer{color:var(--ink2);font-size:13px;margin-top:8px}
footer p{max-width:820px}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--surface);font-size:12px;padding:5px 8px;border-radius:6px;max-width:320px;z-index:10;display:none}
@media (max-width:480px){
  .card{padding:12px}.cut-table th,.cut-table td{padding:6px 4px}
  .cut-table thead th:first-child{width:44%}.cut-table pre{font-size:12px}
  .says{grid-template-columns:1fr;row-gap:2px}.says dd{margin-bottom:6px}
}
"""

ICONS = """<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<symbol id="i-ok" viewBox="0 0 16 16"><path d="M3 8.5l3.2 3.2L13 4.8"/></symbol>
<symbol id="i-x" viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8"/></symbol>
<symbol id="i-clock" viewBox="0 0 16 16"><circle cx="8" cy="8" r="5.5"/><path d="M8 5v3.3l2.2 1.4"/></symbol>
<symbol id="i-dash" viewBox="0 0 16 16"><path d="M5 8h6"/></symbol>
<symbol id="i-q" viewBox="0 0 16 16"><path d="M5.8 6a2.2 2.2 0 1 1 3.3 1.9c-.7.4-1.1.9-1.1 1.7M8 12.3v.2"/></symbol>
<symbol id="i-diamond" viewBox="0 0 16 16"><path d="M8 2l6 6-6 6-6-6z"/></symbol>
<symbol id="i-flag" viewBox="0 0 16 16"><path d="M4 14V2.5h7.5l-1.8 3 1.8 3H4"/></symbol>
</defs></svg>"""

COPY_JS = """
document.addEventListener('click', async e => {
  const c = e.target.closest('[data-copy]');
  if (!c) return;
  const text = c.dataset.copy;
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const field = document.createElement('textarea');
    field.value = text;
    field.style.position = 'fixed';
    field.style.opacity = '0';
    document.body.append(field);
    field.select();
    try { ok = document.execCommand('copy'); } catch {}
    field.remove();
    c.focus();
  }
  if (!ok && c.parentElement.querySelector('code')) {
    const range = document.createRange();
    range.selectNodeContents(c.parentElement.querySelector('code'));
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }
  c.textContent = ok ? 'Copied' : 'Select text to copy';
  setTimeout(() => c.textContent = 'Copy', 1800);
});
"""

JS = COPY_JS + """
const D = JSON.parse(document.getElementById('data').textContent);
const P = D.positions, N = P.length - 1;
const $ = (s, r) => (r || document).querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const icon = n => n ? '<svg class="ic" aria-hidden="true"><use href="#i-' + n + '"/></svg>' : '';
const ICON = {ok:'ok', certain:'x', timer:'clock', na:'dash', hold:null, unknown:'q'};
let current = null;

function callLine(p, here) {
  const tags = [];
  if (p.sync) tags.push("the program's own sync");
  if (p.held) tags.push('made under a snapshot hold');
  p.acks.forEach(a => tags.push("then ack '" + a + "' went out"));
  return '<li' + (here ? ' class="here"' : '') + '><span>' + (p.k || '') + '</span><span><span class="mono">' +
    esc(p.label) + '</span>' + (tags.length ? ' <span class="tags">(' + esc(tags.join('; ')) + ')</span>' : '') + '</span></li>';
}

function select(k, scroll, updateHash) {
  current = k;
  document.querySelectorAll('.hit').forEach(b => b.setAttribute('aria-pressed', b.dataset.k == k));
  const p = P[k];
  const bar = $('#winbar'), lab = $('#winlabel');
  if (p.window) {
    bar.style.display = '';
    bar.style.gridColumn = (p.window[0] + 2) + ' / ' + (Math.min(p.window[1], N) + 3);
    lab.textContent = 'a power cut in this span can come back to the selected state';
  } else {
    bar.style.display = 'none';
    lab.textContent = p.missing ? 'evidence is missing for this state' : 'no snapshot at this point';
  }

  let h = '<h2>' + (k ? 'The disk after call ' + k : 'The disk before the workload') + '</h2>';
  h += '<p>' + esc(p.when) + '</p>';
  if (p.replay) {
    h += '<div class="cmd"><code>' + esc(p.replay) + '</code>' +
      '<button class="small" data-copy="' + esc(p.replay) + '">Copy</button>' +
      '<span class="hint">Reconstructed disk ' + esc(p.state) + '</span></div>';
  }
  if (D.paired_calls.includes(k)) {
    h += '<p class="jump-row"><a href="#cut-pair-' + k + '">Compare live cuts at this call</a></p>';
  }
  h += '<h3>Around this point</h3><ul class="around">';
  for (let j = Math.max(1, k - 2); j <= Math.min(N, k + 2); j++) {
    h += callLine(P[j], j === k);
    if (j === k) h += '<li class="cut">snapshot boundary · later changes are absent from this image</li>';
  }
  if (k === 0) h = h.replace('<ul class="around">', '<ul class="around"><li class="cut">power cut here: none of the calls below reached the disk</li>');
  h += '</ul>';
  if (p.state) {
    if (!p.analysed) {
      h += '<p><b>Not analysed.</b> ' + esc(p.unanalysed_reason || 'This state could not be checked or mounted, so no rule was judged on it.') + '</p>';
      if (p.chk && p.chk.output) h += '<pre>' + esc(p.chk.output) + '</pre>';
    } else {
      if (p.recovery && D.recover) {
        h += '<h3>Recovery</h3><p class="hint">The program\\'s own recovery, <code>' + esc(D.recover) + '</code>, was run on this disk on a fresh QNX guest and printed:</p><pre>' + esc(p.recovery.output || '(nothing)') + '</pre>';
      }
      h += '<h3>Rules on this disk</h3>';
      p.rules.forEach(r => {
        h += '<div class="rule"><span class="cell ' + r.status + '">' + icon(ICON[r.status]) + '</span><div><div class="nm">' + esc(r.name) +
          '</div><div class="wd">' + esc(r.words) + '</div>' + (r.output ? '<pre>$ ' + esc(r.check) + '\\n' + esc(r.output) + '</pre>' : '') + '</div></div>';
      });
      if (p.retry) {
        h += '<h3>Retry and cold recheck</h3><p class="hint"><code>' + esc(p.retry.command || D.retry || '') + '</code></p>';
        if (!p.retry.analysed) {
          h += '<p><b>Retry could not be checked.</b> ' + esc(p.retry.unanalysed_reason || '') + '</p>';
          if (p.retry.retry_command) {
            h += '<p>Retry exit status ' + esc(p.retry.retry_command.status) + '</p><pre>' +
              esc(p.retry.retry_command.output || '') + '</pre>';
          }
        } else {
          Object.keys(p.retry.rules || {}).forEach(nm => {
            const rr = p.retry.rules[nm];
            const st = rr.ok ? 'ok' : 'certain';
            h += '<div class="rule"><span class="cell ' + st + '">' + icon(ICON[st]) + '</span><div><div class="nm">' + esc(nm) +
              '</div><div class="wd">' + (rr.ok ? 'holds after retry and reboot' : 'broken after retry and reboot') + '</div>' +
              (rr.output ? '<pre>' + esc(rr.output) + '</pre>' : '') + '</div></div>';
          });
        }
      }
    }
    const sameList = p.same_as.map(j => j ? 'after call ' + j : 'before the workload').join(', ');
    if (sameList) h += '<p class="hint">The reconstructed disk is identical to ' + esc(sameList) + '.</p>';
  }
  $('#detail').innerHTML = h;
  if (updateHash && window.history && history.replaceState) {
    history.replaceState(null, '', '#call-' + k);
  }
  if (scroll) $('#timeline').scrollIntoView({behavior: 'smooth', block: 'start'});
}

function hashCall() {
  const m = /^#call-(\\d+)$/.exec(window.location.hash || '');
  if (!m) return null;
  const k = +m[1];
  return (k >= 0 && k <= N) ? k : null;
}

document.addEventListener('click', e => {
  const hit = e.target.closest('[data-k]');
  if (!hit) return;
  const k = +hit.dataset.k;
  const showDetail = hit.classList.contains('inspect');
  const goToTimeline = hit.classList.contains('goto');
  select(k, goToTimeline, true);
  if (showDetail) {
    $('#detail').scrollIntoView({block: 'start'});
    $('#detail').focus({preventScroll: true});
  } else if (goToTimeline) {
    $('.hit[data-k="' + k + '"]').focus({preventScroll: true});
  }
});
document.addEventListener('keydown', e => {
  if (current === null || !document.activeElement.classList.contains('hit')) return;
  const next = e.key === 'ArrowRight' ? current + 1 : e.key === 'ArrowLeft' ? current - 1 : null;
  if (next === null || next < 0 || next > N) return;
  select(next, false, true); document.querySelector('.hit[data-k="' + next + '"]').focus(); e.preventDefault();
});
window.addEventListener('hashchange', () => {
  const k = hashCall();
  if (k !== null && k !== current) select(k, false, false);
  revealLinkedDetails();
});
function revealLinkedDetails() {
  const target = document.getElementById(window.location.hash.slice(1));
  const details = target && target.closest('details');
  if (details && !details.open) {
    details.open = true;
    target.scrollIntoView();
  }
}
const tip = $('#tip');
document.addEventListener('mousemove', e => {
  const hit = e.target.closest('.hit');
  if (!hit) { tip.style.display = 'none'; return; }
  const p = P[+hit.dataset.k];
  tip.innerHTML = '<b>' + (p.k ? 'after call ' + p.k + ': ' + esc(p.label) : 'before the workload') + '</b>' +
    p.rules.map(r => '<br>' + esc(r.name) + ': ' + esc(r.words)).join('');
  tip.style.display = 'block';
  tip.style.left = Math.max(8, Math.min(e.clientX + 14, window.innerWidth - 340)) + 'px';
  tip.style.top = (e.clientY + 16) + 'px';
});
const initial = hashCall();
select(initial !== null ? initial : D.first, false, false);
revealLinkedDetails();
"""


def _timeline_grid(doc, positions, cells, interactive):
    """The timeline: one column per call, one row per rule. Returns HTML lines."""
    scn = doc["scenario"]
    n = len(doc["calls"])
    compact = n + 1 > 14
    h = []
    w = h.append
    w('<div class="scroller"><div class="grid %s" style="--cols:%d;--colw:%s">'
      % ("compact" if compact else "", n + 1, "30px" if compact else "74px"))
    w('<div class="rowlabel" style="grid-row:1"><small>power cut after call</small></div>')
    w('<div class="rowlabel" style="grid-row:2"></div>')
    for p in positions:
        col = p["k"] + 2
        w('<div class="colhead" style="grid-row:1;grid-column:%d"><b>%s</b><span class="nm">%s</span>'
          '<span class="ob">%s</span></div>'
          % (col, p["k"] if p["k"] else "start", _e(p["name"]) if p["k"] else "", _e(p["object"])))
        chips = ""
        if p["held"]:
            chips += '<span class="chip held" title="made while snapshots were held off"><span>hold</span></span>'
        if p["sync"]:
            chips += ('<span class="chip sync" title="the program\'s own sync">%s<span>sync</span></span>'
                      % _icon("diamond"))
        for name in p["acks"]:
            chips += ('<span class="chip ack" title="the ack \'%s\' went out after this call">%s'
                      "<span>ack</span></span>" % (_e(name), _icon("flag")))
        w('<div class="ev" style="grid-row:2;grid-column:%d">%s</div>' % (col, chips))
    for r, rule in enumerate(scn["rules"]):
        row = r + 3
        note = " <small>after ack '%s'</small>" % _e(rule["after_ack"]) if rule["after_ack"] else ""
        w('<div class="rowlabel" style="grid-row:%d">%s%s</div>' % (row, _e(rule["name"]), note))
        for k, status in enumerate(cells[rule["name"]]):
            w('<div class="cell %s" style="grid-row:%d;grid-column:%d" title="%s">%s</div>'
              % (status, row, k + 2, _e(STATUS_WORDS[status]), _icon(ICON[status]) if ICON[status] else ""))
    if interactive:
        win_row = len(scn["rules"]) + 3
        w('<div class="rowlabel winlabel" id="winlabel" style="grid-row:%d"></div>' % win_row)
        w('<div class="winbar" id="winbar" style="grid-row:%d;grid-column:2"></div>' % win_row)
        for p in positions:
            w('<button class="hit" data-k="%d" style="grid-row:1 / span %d;grid-column:%d" '
              'aria-pressed="false" aria-label="%s"></button>'
              % (p["k"], win_row - 1, p["k"] + 2,
                 _e("after call %d: %s" % (p["k"], p["label"]) if p["k"] else "before the workload")))
    w("</div></div>")
    return h


def _legend(doc, cells):
    h = ['<ul class="legend">']
    w = h.append
    for status in ("ok", "certain", "timer", "na", "hold", "unknown"):
        if status in ("hold", "unknown", "na") and not any(status in row for row in cells.values()):
            continue
        w('<li><span class="cell %s">%s</span>%s</li>'
          % (status, _icon(ICON[status]) if ICON[status] else "", _e(LEGEND[status])))
    w('<li><span class="chip sync">%s<span>sync</span></span>the program\'s own fsync or fdatasync</li>'
      % _icon("diamond"))
    if doc["acks"]:
        w('<li><span class="chip ack" style="margin:0">%s<span>ack</span></span>the program told the '
          "outside world it was done</li>" % _icon("flag"))
    w("</ul>")
    return h


def _problems_card(doc):
    """Above the finding cards: what went wrong, once each, with how many findings show it."""
    groups = problems(doc)
    if len(groups) >= len(doc["findings"]):
        return []
    h = ['<section class="card">']
    w = h.append
    w("<h2>%d distinct problem%s behind the %d findings</h2>"
      % (len(groups), "" if len(groups) == 1 else "s", len(doc["findings"])))
    w('<p class="blurb">A finding is one stretch of the run where a power cut breaks a rule. '
      "One mistake in a program usually breaks the same rule in the same way over several "
      "stretches. Each line below is one such mistake.</p>")
    w("<ol>")
    for group in groups:
        first = group["findings"][0] + 1
        w('<li><b>Rule &ldquo;%s&rdquo;</b>%s<br><span class="blurb">%d finding%s: %s. '
          '<a href="#finding-%d">First: finding %d</a></span></li>'
          % (_e(group["rule"]), " &mdash; " + _e(group["message"]) if group["message"] else "",
             len(group["findings"]), "" if len(group["findings"]) == 1 else "s",
             _e(problem_counts(group)), first, first))
    w("</ol>")
    w("</section>")
    return h


def _finding_card(f, i, n, out_dir, interactive):
    k = f["calls"][0]
    h = ['<section class="card finding" id="finding-%d">' % i]
    w = h.append
    w('<span class="badge %s">%s%s</span>'
      % ("" if f["certain"] else "timer", _icon("x" if f["certain"] else "clock"), _e(f["class"])))
    w("<h3>%d. Rule &ldquo;%s&rdquo; is broken</h3>" % (i, _e(f["rule"])))
    w('<p class="blurb">%s</p>' % _e(CLASS_BLURB[f["class"]]))
    w("<p>%s</p>" % " ".join(_e(s) for s in finding_sentences(f, n)))
    w('<dl class="says">')
    if f.get("recovery"):
        w("<dt>recovery says</dt><dd>%s</dd>" % _e(f["recovery"].splitlines()[0]))
    if f.get("detail"):
        w("<dt>check says</dt><dd>%s</dd>" % _e(f["detail"].splitlines()[0]))
    w("</dl>")
    if live_sentence(f):
        confirmed = f["live"]["status"] == "confirmed"
        w('<p class="live">%s<span><b>%s</b> %s</span></p>'
          % (_icon("ok" if confirmed else "q"),
             "Live confirmation." if confirmed else "Live cut.",
             _e(live_sentence(f))))
    replay = replay_command(out_dir, k)
    buttons = '<button class="small" data-copy="%s">Copy</button>' % _e(replay)
    if interactive:
        buttons += '<button class="small goto" data-k="%d">Show on timeline</button>' % k
    w('<div class="cmd"><code>%s</code>%s</div>' % (_e(replay), buttons))
    w("</section>")
    return h


def _facts(doc, positions):
    n = len(doc["calls"])
    syncs = sum(1 for c in doc["calls"] if c["own_sync"])
    states_total = sum(1 for p in positions if p["state"])
    findings = doc["findings"]
    h = ['<div class="facts">']
    for value, text in ((n, "file-changing calls recorded, %d of them the program's own sync" % syncs),
                        (states_total, "disk states rebuilt, %d distinct" % len(doc["states"])),
                        (doc["pairs_checked"], "reachable (state, power cut) pairs checked"),
                        (len(findings), "finding%s" % ("" if len(findings) == 1 else "s"))):
        h.append('<div class="tile"><b>%s</b><span>%s</span></div>' % (value, _e(text)))
    h.append("</div>")
    return h


def _verdict(doc):
    incomplete = doc.get("incomplete") or doc["not_analysed"]
    findings = doc["findings"] or any(cut["violations"] for cut in doc.get("recovery_cuts", []))
    if incomplete:
        style, icon, label = "bad incomplete", "q", "Incomplete evidence"
        if findings:
            label = "Failures found · evidence incomplete"
    elif findings:
        style, icon, label = "bad", "x", "Failed"
    else:
        style, icon, label = "passed", "ok", "Passed"
    return ('<div class="verdict %s">%s<div><strong>%s</strong><span>%s</span></div></div>'
            % (style, _icon(icon), label, _e(headline(doc))))


def _cut_acks(cut, scn):
    if cut.get("acks") is not None:
        return cut["acks"]
    # Earlier reports stored only the workload's printed output.
    output = trace.Output(cut["after_call"], cut.get("program_output", ""))
    return trace.Trace([], [], [output]).acknowledgments(scn["acks"])


def _rule_result(cut, rule, acks):
    if rule.get("after_ack") and not any(
            a["after_call"] <= cut["after_call"] and
            model.ack_key(a["name"], a.get("id")) == model.ack_key(rule["after_ack"], rule.get("operation_id"))
            for a in acks):
        return "untested", "Not applicable"
    result = cut.get("rules", {}).get(rule["name"], {})
    if cut.get("recover", {}).get("status") not in (0, None):
        return "incomplete", "Recovery failed"
    if not cut["analysed"] or result.get("ok") is None or result.get("status", 0) is None:
        return "incomplete", "Not analysed"
    return ("passed", "Passed") if result["ok"] else ("failed", "Failed")


def _step_result(cut, key):
    status = cut.get(key, {}).get("status")
    if status is None:
        return "untested", "Not checked"
    return ("passed", "Passed") if status == 0 else ("failed", "Failed")


def _outcome(result):
    css, label = result
    return '<span class="outcome %s">%s</span>' % (css, label)


def _version_fields(output):
    """Show explicit version fields when recovery prints 'file version N, ...'."""
    if not output:
        return {}
    fields = {}
    for item in output.splitlines()[0].split(","):
        field = re.fullmatch(r"([\w./-]+) version (\d+)", item.strip())
        if not field:
            break
        name, version = field.groups()
        if name in fields:
            return {}
        fields[name] = version
    return fields if len(fields) >= 2 else {}


def _cut_pairs(cuts):
    by_call = {}
    for index, cut in enumerate(cuts, 1):
        if cut.get("snapshot_after") is None:
            by_call.setdefault(cut["after_call"], {})[cut["waited_for_timer"]] = (index, cut)
    return {k: (modes[False], modes[True]) for k, modes in by_call.items() if len(modes) == 2}


def _paired_outcomes(doc, pairs, positions):
    scn = doc["scenario"]
    rows = ['<section class="card cut-comparison" id="live-comparison" aria-labelledby="comparison-title">',
            '<h2 id="comparison-title">Live cuts at the same boundary</h2>']
    w = rows.append
    for index, k in enumerate(sorted(pairs, reverse=True)):
        (immediate_index, immediate), (waited_index, waited) = pairs[k]
        cuts = immediate, waited
        acks = [_cut_acks(c, scn) for c in cuts]
        output = [c.get("program_output", "").strip() for c in cuts]
        recovery = [c.get("recover", {}).get("output", "").strip() for c in cuts]
        versions = [_version_fields(text) for text in recovery]
        w('<details class="cut-pair" id="cut-pair-%d"%s>' % (k, " open" if index == 0 else ""))
        w("<summary>%s</summary>" % ("After call %d" % k if k else "Before the first call"))
        ack_labels = [[ack_label(a) for a in events] for events in acks]
        same_ack = ack_labels[0] and sorted(ack_labels[0]) == sorted(ack_labels[1])
        shared_output = same_ack and output[0] and output[0] == output[1] and len(output[0]) <= 160
        if shared_output:
            w('<p class="cut-ack">Both cuts observed <code>%s</code></p>' % _e(output[0]))

        w('<table class="cut-table"><thead><tr><th scope="col">Observed</th>'
          '<th scope="col">Immediate cut</th><th scope="col">After the timer wait</th>'
          '</tr></thead><tbody>')

        def row(label, values, changed=False):
            w('<tr%s><th scope="row">%s</th><td>%s</td><td>%s</td></tr>'
              % (' class="changed"' if changed else '', label, *values))

        if not shared_output and any(ack_labels):
            row("Acknowledgments", [_e(", ".join(labels) or "None observed") for labels in ack_labels])
        if any(c.get("ack_differences") for c in cuts):
            row("Differences from trace", [_e(", ".join(c.get("ack_differences", [])) or "None") for c in cuts])
        if versions[0] and versions[0].keys() == versions[1].keys():
            for name in versions[0]:
                row("<code>%s</code>" % _e(name), ["Version %s" % _e(v[name]) for v in versions],
                    changed=versions[0][name] != versions[1][name])
        elif any(recovery):
            row("Recovery output", ["<pre>%s</pre>" % _e(text) if text else "No output" for text in recovery])
        for key, label in (("chkqnx6fs", "Filesystem check"), ("mount", "Mount"), ("recover", "Recovery")):
            if key != "recover" or scn["recover"]:
                row(label, [_outcome(_step_result(c, key)) for c in cuts])
        for rule in scn["rules"]:
            results = [_rule_result(c, rule, seen) for c, seen in zip(cuts, acks)]
            if any(status != "untested" for status, _ in results):
                row(_e(rule["name"]), [_outcome(result) for result in results])
        actions = []
        for i, cut in zip((immediate_index, waited_index), cuts):
            matches = cut.get("matching_calls", [])
            link = '<a href="#live-cut-%d">Cut details</a>' % i
            states = {positions[j]["state"] for j in matches if 0 <= j < len(positions)}
            if (matches and 0 <= matches[0] < len(positions) and cut["analysed"]
                    and cut.get("match") == "exact" and not cut.get("ack_differences")
                    and None not in states and len(states) == 1):
                j = matches[0]
                label = "Inspect candidate at call %d" % j if j else "Inspect initial candidate"
                link += '<div><button class="small inspect" data-k="%d">%s</button></div>' % (j, label)
            actions.append(link)
        row("Evidence", actions)
        w("</tbody></table></details>")
    w("</section>")
    return rows


def render_compare(doc_a, doc_b, dir_a, dir_b, link_a=None, link_b=None):
    """One page with two runs of the same kind of workload, for a before-and-after view."""
    h = []
    w = h.append
    name_a, name_b = doc_a["scenario"]["name"], doc_b["scenario"]["name"]
    w('<!doctype html><html lang="en"><head><meta charset="utf-8">')
    w('<meta name="viewport" content="width=device-width,initial-scale=1">')
    w("<title>Blackout: %s and %s</title><style>%s</style></head><body>%s<main>"
      % (_e(name_a), _e(name_b), CSS, ICONS))
    w('<p class="eyebrow">Blackout comparison</p><h1>%s <span style="font-weight:400">and</span> %s</h1>'
      % (_e(name_a), _e(name_b)))

    def rule_signature(doc):
        scn = doc["scenario"]
        rules = doc.get("rule_templates", scn["rules"]) + scn.get("retry_rules", [])
        return [(r["name"], r["check"], r.get("after_ack")) for r in rules], scn["acks"]

    rules_a, acks_a = rule_signature(doc_a)
    rules_b, acks_b = rule_signature(doc_b)
    w('<div class="card"><dl class="meta">')
    target = doc_a.get("target", {})
    w("<dt>Target</dt><dd>%s, %s, in QEMU. Power-Safe filesystem (fs-qnx6).</dd>" %
      (_e(target.get("os", "QNX 8.0")), _e(target.get("arch", "x86_64"))))
    if (rules_a, acks_a) == (rules_b, acks_b):
        w("<dt>Rules</dt><dd>Both runs were judged by the same rules: %s.</dd>"
          % ", ".join("%s (<code>%s</code>)" % (_e(name), _e(check)) for name, check, _ in rules_a))
    else:
        w("<dt>Rules</dt><dd>The two runs were judged by different rules, so read each on its own.</dd>")
    w("<dt>Reading it</dt><dd>Call numbers are each program's own. A fix usually changes what a "
      "program writes and in which order, so the two timelines are not aligned call by call.</dd>")
    w("</dl></div>")

    for doc, out_dir, link in ((doc_a, dir_a, link_a), (doc_b, dir_b, link_b)):
        scn = doc["scenario"]
        n = len(doc["calls"])
        positions = _positions(doc, out_dir)
        cells = cell_statuses(doc)
        w('<h2 style="margin:26px 0 10px">%s</h2>' % _e(scn["name"]))
        w(_verdict(doc))
        h.extend(_facts(doc, positions))
        w('<section class="card"><p class="hint">Workload: <code>%s</code>%s</p>'
          % (_e(scn["workload"]),
             ' &middot; <a href="%s">open the full report</a>' % _e(link) if link else ""))
        h.extend(_timeline_grid(doc, positions, cells, interactive=False))
        h.extend(_legend(doc, cells))
        w("</section>")
        if doc["findings"]:
            # A compact list keeps the two timelines close together; the full report has the detail.
            w('<section class="card"><ul class="flist">')
            for f in doc["findings"]:
                live = f.get("live") or {}
                w('<li><span class="badge %s">%s%s</span><span>Rule &ldquo;%s&rdquo; is broken. %s%s</span></li>'
                  % ("" if f["certain"] else "timer", _icon("x" if f["certain"] else "clock"),
                     _e(f["class"]), _e(f["rule"]), _e(" ".join(finding_sentences(f, n))),
                     ' <b class="seen">Confirmed by a real power cut.</b>'
                     if live.get("status") == "confirmed" else ""))
            w("</ul></section>")

    w("<footer><p><b>Scope.</b> Each half covers the candidate snapshots for one "
      "recorded Power-Safe workload. A finding "
      "says something about the program under test and how it uses the filesystem, nothing "
      "else.</p><p>Generated by Blackout %s.</p></footer>" % _e(__version__))
    w("</main><script>%s</script></body></html>" % COPY_JS)
    return "\n".join(h)



def render_html(doc, out_dir):
    scn, calls = doc["scenario"], doc["calls"]
    n = len(calls)
    positions = _positions(doc, out_dir)
    cells = cell_statuses(doc)
    findings = doc["findings"]
    incomplete = doc.get("incomplete") or []
    cuts = doc.get("live_cuts", [])
    pairs = _cut_pairs(cuts)

    h = []
    w = h.append
    w('<!doctype html><html lang="en"><head><meta charset="utf-8">')
    w('<meta name="viewport" content="width=device-width,initial-scale=1">')
    w("<title>Blackout: %s</title><style>%s</style></head><body>%s<main>" % (_e(scn["name"]), CSS, ICONS))

    w('<p class="eyebrow">Blackout report</p><h1>%s</h1>' % _e(scn["name"]))
    w(_verdict(doc))
    w('<nav class="report-nav" aria-label="Report sections"><a href="#timeline">Timeline</a>')
    if pairs:
        w('<a href="#live-comparison">Compare live cuts</a>')
    elif cuts:
        w('<a href="#live-cuts">Live cuts</a>')
    w('<a href="results.json">JSON</a><a href="junit.xml">JUnit</a></nav>')
    for reason in incomplete:
        w('<p class="hint"><b>Incomplete</b> · %s</p>' % _e(reason))
    if pairs:
        h.extend(_paired_outcomes(doc, pairs, positions))
    if findings:
        h.extend(_problems_card(doc))
        w('<h2>Findings</h2>')
    for i, f in enumerate(findings, 1):
        if i == 6:
            w('<details class="card"><summary>More findings (%d)</summary>' % (len(findings) - 5))
        h.extend(_finding_card(f, i, n, out_dir, interactive=True))
    if len(findings) > 5:
        w("</details>")
    if doc.get("recovery_cuts"):
        w('<section class="card"><h2>Power cuts during recovery</h2>')
        for cut in doc["recovery_cuts"]:
            w("<h3>Workload state %d · workload cut %d · recovery cut %d%s</h3>"
              % (cut["state_after"], cut["workload_cut"], cut["recovery_after"],
                 " · timer wait" if cut["waited_for_timer"] else ""))
            if cut["analysed"]:
                for name, result in cut["rules"].items():
                    w("<p><b>%s</b> %s · %s</p>" % ("Pass" if result["ok"] else "Fail",
                                                     _e(name), _e(result["output"])))
            else:
                w("<p>%s</p>" % _e(cut["unanalysed_reason"]))
            replay = replay_command(out_dir, cut["trial"])
            w('<div class="cmd"><code>%s</code><button class="small" data-copy="%s">Copy</button></div>'
              % (_e(replay), _e(replay)))
        w("</section>")
    h.extend(_facts(doc, positions))
    w('<details class="card"><summary>Workload details</summary><dl class="meta">')
    target = doc.get("target", {})
    w("<dt>Target</dt><dd>%s, %s, in QEMU. Power-Safe filesystem (fs-qnx6) on a %d MiB disk "
      "mounted at <code>%s</code>.</dd>" % (_e(target.get("os", "QNX 8.0")),
                                             _e(target.get("arch", "x86_64")),
                                             scn["disk_mib"], _e(scn["mount"])))
    w("<dt>Workload</dt><dd><code>%s</code></dd>" % _e(scn["workload"]))
    if scn["recover"]:
        w("<dt>Recovery</dt><dd><code>%s</code></dd>" % _e(scn["recover"]))
    if scn.get("retry"):
        w("<dt>Retry</dt><dd><code>%s</code></dd>" % _e(scn["retry"]))
    w("</dl></details>")

    # ---- timeline
    w('<section class="card" id="timeline"><h2>Timeline</h2>')
    w('<p class="hint">Each column shows a potential snapshot at one call. '
      'Select a column to see the calls around it and what the rules found there.</p>')
    h.extend(_timeline_grid(doc, positions, cells, interactive=True))
    h.extend(_legend(doc, cells))
    w("</section>")

    w('<section class="card" id="detail" tabindex="-1"><p class="hint">Select a column on the timeline.</p></section>')

    for note in doc["notes"]:
        if note not in incomplete:
            w('<p class="hint">Note: %s</p>' % _e(note))
    if doc["not_analysed"]:
        w('<p class="hint"><b>Not analysed:</b> %d state(s) could not be checked, mounted or recovered and are left out '
          "of every verdict: %s.</p>" % (len(doc["not_analysed"]), _e(", ".join(doc["not_analysed"]))))

    # ---- live power cuts
    if cuts:
        w('<section class="card" id="live-cuts"><details><summary>Live VM cuts (%d)'
          "</summary>" % len(cuts))
        w('<p class="hint" style="margin-top:8px">Each of these ran the workload again on a fresh QNX '
          "guest. Blackout terminated the VM at a call boundary and booted a fresh guest on the surviving disk.</p>")
        for index, cut in enumerate(cuts, 1):
            t = cut["after_call"]
            w('<div class="live-cut" id="live-cut-%d">' % index)
            w("<h3>Power cut %s%s</h3>" % (_e(cut_range(t, t, n)), _e(cut_timing(cut))))
            w('<dl class="says"><dt>program had printed</dt><dd>%s</dd>'
              % _e(cut["program_output"].strip() or "(nothing)"))
            if not cut["analysed"]:
                w("<dt>Result unavailable</dt><dd>%s</dd></dl></div>"
                  % _e(cut.get("unanalysed_reason", "The disk could not be checked or mounted.")))
                continue
            w("<dt>recovery says</dt><dd>%s</dd>" % _e(cut["recover"]["output"] or "(nothing)"))
            acks = _cut_acks(cut, scn)
            for rule in scn["rules"]:
                result = _rule_result(cut, rule, acks)
                outcome = cut["rules"].get(rule["name"], {})
                output = outcome.get("output") if result[0] != "untested" else None
                w("<dt>%s</dt><dd>%s</dd>" % (_e(rule["name"]), _e(output or result[1])))
            if cut.get("matching_calls"):
                names = " and ".join("before the workload" if k == 0 else "after call %d" % k
                                     for k in cut["matching_calls"])
                w("<dt>reconstruction</dt><dd>matching %s for %s. Disk bytes were not compared.</dd>"
                  % ("output" if cut.get("match") == "exact" else "verdicts", _e(names)))
            else:
                w("<dt>reconstruction</dt><dd>no rebuilt state the model allows here gives this outcome</dd>")
            w("</dl></div>")
        w("</details></section>")

    # ---- table view
    w('<section class="card"><details><summary>All calls as a table</summary><table><thead><tr>'
      "<th>k</th><th>call</th><th></th><th>state</th>")
    for rule in scn["rules"]:
        w("<th>%s</th>" % _e(rule["name"]))
    w("</tr></thead><tbody>")
    for p in positions:
        tags = ", ".join((["own sync"] if p["sync"] else []) + (["under hold"] if p["held"] else [])
                         + ["ack '%s' after" % a for a in p["acks"]])
        w('<tr><td>%d</td><td class="mono">%s</td><td>%s</td><td class="mono">%s</td>'
          % (p["k"], _e(p["label"]), _e(tags), _e(p["state"] or "none")))
        for rule in p["rules"]:
            w('<td><span class="cell %s">%s</span> %s</td>'
              % (rule["status"], _icon(ICON[rule["status"]]) if ICON[rule["status"]] else "",
                 _e({"ok": "holds", "certain": "broken", "timer": "broken (timer)", "na": "n/a",
                     "hold": "no state", "unknown": "not analysed"}[rule["status"]])))
        w("</tr>")
    w("</tbody></table></details></section>")

    w('<section class="card"><details><summary>Scenario and program output</summary>')
    w('<dl class="meta" style="margin-top:8px">')
    if scn["setup"]:
        w("<dt>Setup</dt><dd><code>%s</code></dd>" % _e(scn["setup"]))
    for rule in scn["rules"]:
        w("<dt>Rule</dt><dd>%s: <code>%s</code>%s</dd>"
          % (_e(rule["name"]), _e(rule["check"]),
             " (must hold once ack '%s' has gone out)" % _e(rule["after_ack"]) if rule["after_ack"] else ""))
    for name, pattern in scn["acks"].items():
        w("<dt>Ack</dt><dd>%s: output matching <code>%s</code></dd>" % (_e(name), _e(pattern)))
    w("</dl><h3 style='margin-top:12px'>What the program printed while it was recorded</h3><pre>%s</pre>"
      % _e(doc["program_output"] or "(nothing)"))
    w("</details></section>")

    w("<footer><p><b>How to read this.</b> A sync can make a partial update durable. "
      "A later periodic snapshot can change the outcome at the same cut boundary. "
      "Replay opens a reconstructed candidate before application recovery. "
      "A live cut compares recovery output and rule verdicts. Several images can match.</p>"
      "<p><b>Scope.</b> Blackout models one recorded trace on QNX Power-Safe. It treats "
      "supported calls as atomic. Coverage excludes other inputs, concurrent writers, "
      "untraced writes and hardware faults. Check incomplete evidence before releasing.</p>"
      "<p>Generated by Blackout %s from <code>%s</code>.</p></footer>"
      % (_e(__version__), _e(scn.get("source") or scn.get("file", ""))))

    data = {"positions": positions, "paired_calls": list(pairs),
            "recover": scn["recover"], "retry": scn.get("retry", ""),
            "first": findings[0]["calls"][0] if findings else 0}
    w('</main><div id="tip"></div><script type="application/json" id="data">%s</script>'
      % json.dumps(data).replace("</", "<\\/"))
    w("<script>%s</script></body></html>" % JS)
    return "\n".join(h)


def render_junit(doc, out_dir):
    """JUnit XML: one test case per rule that holds, one failure per finding, error for incomplete evidence."""
    scn = doc["scenario"]
    n = len(doc["calls"])
    suite = ET.Element("testsuite", name="blackout." + scn["name"])
    classname = "blackout." + scn["name"]
    failed = {f["rule"] for f in doc["findings"]}
    unchecked = {r["name"] for r in scn["rules"] if r.get("applies_from") is None}
    tests = failures = errors = skipped = 0
    if doc.get("workload_status") not in (0, None):
        case = ET.SubElement(suite, "testcase", classname=classname, name="workload")
        ET.SubElement(case, "error", type="workload_failed",
                      message="the workload exited with status %d" % doc["workload_status"])
        tests += 1
        errors += 1
    for rule in scn["rules"] + scn.get("retry_rules", []):
        if rule["name"] in failed:
            continue
        case = ET.SubElement(suite, "testcase", classname=classname, name=rule["name"])
        tests += 1
        if rule["name"] in unchecked:
            ET.SubElement(case, "error", type="missing_ack",
                          message="the ack %r never appeared in the program's output"
                                  % rule["after_ack"])
            errors += 1
    for f in doc["findings"]:
        k = f["calls"][0]
        case = ET.SubElement(suite, "testcase", classname=classname,
                             name="%s [%s, call %d]" % (f["rule"], f["class"], k))
        sentences = finding_sentences(f, n)
        failure = ET.SubElement(case, "failure", type=f["class"], message=" ".join(sentences))
        lines = sentences + [""]
        if f.get("recovery"):
            lines.append("recovery says: " + f["recovery"])
        if f.get("detail"):
            lines.append("check says:    " + f["detail"])
        lines.append(replay_command(out_dir, k))
        failure.text = "\n".join(lines)
        tests += 1
        failures += 1
    for sid in doc["not_analysed"]:
        state = doc["states"].get(sid, {})
        reason = state.get("unanalysed_reason") or "the state could not be checked or mounted"
        case = ET.SubElement(suite, "testcase", classname=classname, name="state %s" % sid)
        ET.SubElement(case, "error", type="not_analysed",
                      message="not analysed: %s" % reason)
        tests += 1
        errors += 1
    for reason in doc.get("incomplete") or []:
        if " was not checked: the ack " in reason or reason.startswith("the workload exited"):
            continue
        issue = "retry_not_analysed" if reason.startswith("retry check") else "incomplete"
        case = ET.SubElement(suite, "testcase", classname=classname, name=reason)
        ET.SubElement(case, "error", type=issue, message=reason)
        tests += 1
        errors += 1
    for cut in doc.get("recovery_cuts", []):
        if not cut["analysed"]:
            continue
        for name, outcome in cut["rules"].items():
            case = ET.SubElement(suite, "testcase", classname=classname,
                                 name="%s [%s]" % (name, cut["trial"]))
            tests += 1
            if not outcome["ok"]:
                ET.SubElement(case, "failure", type="recovery_cut", message="Rule failed after recovery cut").text = (
                    outcome["output"] + "\n" + replay_command(out_dir, cut["trial"]))
                failures += 1
    suite.set("tests", str(tests))
    suite.set("failures", str(failures))
    suite.set("errors", str(errors))
    suite.set("skipped", str(skipped))
    ET.indent(suite)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n"
