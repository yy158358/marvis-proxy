/* ============================================================
   pages/models.js —— 模型
   /v1/models 是客户端真正看到的那份清单。
   上半页画「槽位 → 指纹判定 → 上游回显」：
     · 指纹判定 = tools/qimei_trace.py 的数字指纹比对（真版本）
     · 上游回显 = 探测 POST /admin/models/probe 拿到的网关内部代号
   下半页「模型清单」表把模型名、能力、上下文、别名列出来。
   ============================================================ */

import {
  api, h, esc, fmtInt, fmtCompact, countUp, toast, toastError,
} from '../core.js';

const CAP_LABEL = { text: '文本', vision: '视觉', image: '出图', tools: '工具', reasoning: '推理' };

/* 探测时间只留「时:分」，今天以前补上日期，免得跨天看不出来。 */
function fmtProbeAt(at) {
  if (!at) return '';
  const m = String(at).match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!m) return String(at);
  const [, yy, mm, dd, hh, mi] = m;
  const now = new Date();
  const sameDay = now.getFullYear() === +yy && now.getMonth() + 1 === +mm && now.getDate() === +dd;
  return sameDay ? `${hh}:${mi}` : `${mm}-${dd} ${hh}:${mi}`;
}

export default {
  sub: '对外暴露的模型清单。多个名字可能落在同一个上游槽位上——那是刻意的路由，不是重复。',

  async render() {
    const root = h(`<div class="stack is-models-page"></div>`);
    let payload = null;

    async function load() {
      payload = await api.get('/v1/models');
    }

    try {
      await load();
    } catch (e) {
      return { node: h(`<div class="notice is-bad">读不到 /v1/models：${esc(e.message)}</div>`) };
    }

    function paint() {
      root.textContent = '';
      const models = payload.data || [];
      const probe = payload.slot_probe || {};
      const probedAt = probe.at || '';
      const probedSlots = probe.slots || [];
      const probeMap = new Map(probedSlots.map((it) => [it.slot, it]));

      const slots = new Set(models.map((m) => m.marvis_slot).filter(Boolean));
      const maxCtx = models.reduce((s, m) => Math.max(s, m.context_window || 0), 0);
      // 指纹：已测几个、最低置信度多少（<60% 在卡片上会标「存疑」）
      const fpCount = models.filter((m) => m.fingerprint && m.fingerprint.model).length;
      const fpWorst = models.map((m) => m.fingerprint).filter((f) => f && f.model)
        .reduce((lo, f) => (lo == null || (f.confidence || 0) < (lo.confidence || 0)) ? f : lo, null);

      const strip = h(`<div class="strip is-bento">
        <div class="readout"><span class="readout-label">模型</span>
          <span class="readout-value"><span class="rv-main">0</span><span class="readout-unit">个</span></span>
          <span class="readout-note">客户端看到的名字（表里按槽位合并）</span></div>
        <div class="readout"><span class="readout-label">上游槽位</span>
          <span class="readout-value"><span class="rv-main">0</span><span class="readout-unit">个</span></span>
          <span class="readout-note">真正的路由目的地</span></div>
        <div class="readout"><span class="readout-label">指纹已测</span>
          <span class="readout-value"><span class="rv-main">0</span><span class="readout-unit">/ ${models.length}</span></span>
          <span class="readout-note">${fpWorst ? `数字指纹比对 · 最低 ${(100 * (fpWorst.confidence || 0)).toFixed(1)}%` : '还没测（点「置信度检测」）'}</span></div>
        <div class="readout"><span class="readout-label">最大上下文</span>
          <span class="readout-value"><span class="rv-main">0</span></span>
          <span class="readout-note">按厂商公开规格填</span></div>
      </div>`);

      const cells = strip.querySelectorAll('.rv-main');
      countUp(cells[0], models.length, fmtInt);
      countUp(cells[1], slots.size, fmtInt);
      countUp(cells[2], fpCount, fmtInt);
      countUp(cells[3], maxCtx, fmtCompact);

      /* ---- 槽位 → 指纹判定 → 上游回显 ---- */
      const bySlot = new Map();
      models.forEach((m) => {
        const s = m.marvis_slot || '—';
        if (!bySlot.has(s)) bySlot.set(s, []);
        bySlot.get(s).push(m);
      });
      // 探测过但清单里没有的槽位（比如预算表里有、没挂别名）也先收进来。
      probedSlots.forEach((it) => {
        if (it.slot && !bySlot.has(it.slot)) bySlot.set(it.slot, []);
      });
      // 但它们如果没挂任何模型名，就不在这里列卡片：既不在 /v1/models 里，
      // 也没有模型名可显示，列出来只是一张写着「没有模型挂在这个槽位上」的空卡。
      // 数量与名字记到脚注。
      const hiddenSlots = [];
      bySlot.forEach((list, slot) => {
        if (!list.length) { hiddenSlots.push(slot); bySlot.delete(slot); }
      });

      const passed = probedSlots.filter((it) => it.ok).length;
      const metaText = probedAt
        ? `探测 ${probedSlots.length} 个槽位 · ${passed}/${probedSlots.length} 通 · 探于 ${fmtProbeAt(probedAt)}${probe.account ? `（#${probe.account.id}）` : ''}${probe.auto ? ' · 自动' : ' · 手动'}`
        : '还没探测过：等启动后的第一轮自动探测，或点右边的按钮';

      const probeBtn = h(`<button class="btn btn-ghost btn-sm" id="probe-slots">${probedAt ? '重新探测' : '探测槽位'}</button>`);
      const traceBtn = h(`<button class="btn btn-ghost btn-sm" id="trace-models" title="立刻跑一轮模型指纹（置信度）比对，不看自动开关和间隔">置信度检测</button>`);

      const slotList = h(`<div class="slot-grid">
        ${Array.from(bySlot.entries()).map(([slot, list]) => {
          const hit = probeMap.get(slot);
          /* 「上游回显」用响应体里的 model：网关回显的规范名字（deepseek-v4.1-flash-h20 这种，
             是内部代号/部署名，不是版本号——真正的版本看上一行的「指纹判定」）。
             Marvis-Actual-Model 头是内部代号（deepseek-v4.1-flash-external），只放 title 备查。 */
          const bodyName = hit ? (hit.body_model || hit.actual_model || '') : '';
          const hdrName = hit ? (hit.actual_model || '') : '';
          const hdrTitle = hdrName ? `响应头：${hdrName}` : '';
          let real;
          if (!hit) {
            real = `<span class="cell-mute">未探测</span>`;
          } else if (hit.ok && hit.odd) {
            real = `<span class="slot-real mono is-odd" title="${esc(hdrTitle || '上游没报出模型名')}">${esc(bodyName || '（上游没报名字）')}</span>
              <span class="micro">疑似非对话槽位</span>`;
          } else if (hit.ok) {
            real = `<span class="slot-real mono" title="${esc(hdrTitle)}">${esc(bodyName || '（上游没报名字）')}</span>`;
          } else {
            real = `<span class="slot-real is-bad" title="${esc(hit.msg || '')}">探测失败 · ${esc(String(hit.status || '—'))}${hit.msg ? ` · ${esc(hit.msg.slice(0, 60))}` : ''}</span>`;
          }
          const when = hit
            ? `<span class="slot-ms">${hit.ms != null ? `${hit.ms} ms` : ''}${hit.ok ? '' : ' · 没拿到'}</span>`
            : '';
          // 指纹：tools/qimei_trace.py 的数字指纹比对（LDA+重排+温度校准），
          // 回答的是「这个槽位背后到底是哪个具体版本」；probe 的「上游回显」只是网关内部代号
          // （deepseek-v4.1-flash-h20 这种，h20 是显卡），不是版本号 —— 两个都留着，但主次分明。
          const fph = (list.find((x) => x.fingerprint) || {}).fingerprint;
          const fpConf = fph ? (fph.confidence || 0) : 0;
          const fpPct = (100 * fpConf).toFixed(1);
          const fpLow = !!(fph && fph.model && fpConf < 0.6);     // <60% 标「存疑」
          const fpTitle = fph && fph.model
            ? `数字指纹比对 · ${fph.model} · 置信度 ${(100 * fpConf).toFixed(2)}% · ${fph.samples || 0} 题 · ${fph.at || ''}`
            : '';
          const fpTag = fph && fph.model
            ? `<span class="tag ${fpLow ? 'tag-warn' : (fpConf >= 0.9 ? 'tag-ok' : 'tag-idle')}" title="${esc(fpTitle)}">置信度 ${fpPct}%${fpLow ? ' · 存疑' : ''}</span>`
            : '<span class="tag tag-idle" title="还没做过数字指纹比对（槽位探测后会自动跑）">置信度未测</span>';
          // 存疑的卡左侧加一条琥珀竖条（.slot.is-fp-low），其余卡不加色条
          const slotCls = (fph && fph.model && fpLow) ? ' is-fp-low' : '';
          return `<div class="slot${slotCls}">
            <div class="slot-head">
              <span class="slot-name">${esc(slot)}</span>
              <span class="slot-tail">${fpTag}</span>
            </div>
            <div class="slot-fp">${fph && fph.model
              ? `<span class="slot-fp-model mono" title="${esc(fpTitle)}">${esc(fph.model)}</span>`
              : '<span class="cell-mute">指纹未测</span>'}</div>
            <div class="slot-foot">
              <span class="slot-meta">真实模型  ${real}</span>
              ${when ? `<span class="slot-when">${when}</span>` : ''}
            </div>
          </div>`;
        }).join('')}
      </div>`);

      /* ---- 模型表 ---- */
      // 一行一个槽位：同一个槽位挂多个名字时（HY-Vision-2.0-instruct / marvis-vision），
      // 它们是同一个上游模型的不同叫法，分行列会让人以为是两个模型。
      const rowGroups = [];
      const groupIndex = new Map();
      models.forEach((m) => {
        const key = m.marvis_slot || `id:${m.id}`;
        if (!groupIndex.has(key)) {
          groupIndex.set(key, rowGroups.length);
          rowGroups.push({ first: m, others: [] });
        } else {
          rowGroups[groupIndex.get(key)].others.push(m);
        }
      });

      const table = h(`<div class="tbl-wrap">
        <table class="tbl is-models">
          <thead><tr>
            <th style="width:24%">模型</th>
            <th style="width:22%">指纹判定</th>
            <th style="width:14%">能力</th>
            <th class="r" style="width:7%">上下文</th><th class="r" style="width:8%">输出上限</th>
            <th style="width:25%">别名</th>
          </tr></thead>
          <tbody>
            ${rowGroups.map(({ first: m, others }) => {
              const caps = [m, ...others].reduce((acc, x) => {
                Object.entries(x.capabilities || {}).forEach(([k, v]) => { if (v) acc[k] = true; });
                return acc;
              }, {});
              const capHtml = Object.keys(CAP_LABEL)
                .filter((k) => caps[k])
                .map((k) => `<span class="tag tag-ok">${esc(CAP_LABEL[k])}</span>`).join('');
              // 同一槽位下的其它名字（例如 marvis-vision 与 HY-Vision-2.0-instruct）
              // 和各自的友好别名一起进「别名」列，不再各占一行——它们本来就是一个模型。
              const alts = others.map((o) => o.id)
                .concat(...[m, ...others].map((x) => (x.alt_ids || []).filter(Boolean)));
              const dn = m.display_name || m.name || '';
              const desc = [m.description].concat(others.map((o) => o.description)).filter(Boolean).join(' / ');
              const hit = m.marvis_slot ? probeMap.get(m.marvis_slot) : null;
              const f = m.fingerprint;
              let realCell;
              if (f && f.model) {
                const low = (f.confidence || 0) < 0.6;
                const fpTitle = `数字指纹比对 · ${f.model} · 置信度 ${(100 * (f.confidence || 0)).toFixed(2)}% · ${f.samples || 0} 题 · ${f.at || ''}`;
                const echo = hit && hit.ok ? ` · 回显 ${hit.body_model || hit.actual_model || '—'}` : '';
                realCell = `<span class="mono" title="${esc(fpTitle + echo)}">${esc(f.model)}</span>`
                  + `<div class="cell-note" title="${esc(fpTitle + echo)}">置信度 ${(100 * (f.confidence || 0)).toFixed(1)}%${low ? ' · 存疑' : ''}</div>`;
              } else if (!hit) {
                realCell = '<span class="cell-mute">未探测</span>';
              } else if (hit.ok) {
                realCell = `<span class="mono${hit.odd ? ' cell-mute' : ''}" title="${esc(`响应头：${hit.actual_model || '—'} · 探于 ${m.probed_at || '—'}`)}">${esc(hit.body_model || hit.actual_model || '（上游没报名字）')}</span>`;
              } else {
                realCell = '<span class="cell-bad">探测失败</span>';
              }
              return `<tr>
                <td>
                  <div class="cell-strong mono nowrap">${esc(m.id)}</div>
                  ${dn ? `<div class="cell-note" title="${esc(desc)}">${esc(dn)}</div>` : ''}
                  ${(m.marvis_slot && m.marvis_slot !== m.id)
                    ? `<div class="cell-note cell-mute" title="上游槽位">→ ${esc(m.marvis_slot)}</div>` : ''}
                </td>
                <td class="nowrap">${realCell}</td>
                <td class="cell-caps">${capHtml || '<span class="cell-mute">—</span>'}</td>
                <td class="r">${esc(fmtCompact(m.context_window))}</td>
                <td class="r">${esc(fmtCompact(m.max_output_tokens))}</td>
                <td>
                  ${alts.length
                    ? `<div class="row-tight">${alts.map((a) =>
                        `<span class="tag tag-idle" title="${esc(a)}">${esc(a)}</span>`).join('')}</div>`
                    : '<span class="cell-mute">—</span>'}
                </td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>`);

      const head = h(`<div class="shead">
        <span class="shead-label">槽位 → 真实模型</span><span class="shead-rule"></span>
        <span class="shead-meta" id="probe-meta">${esc(metaText)}</span>
      </div>`);
      head.appendChild(traceBtn);
      head.appendChild(probeBtn);

      root.appendChild(strip);
      root.appendChild(head);
      root.appendChild(slotList);
      if (hiddenSlots.length) {
        root.appendChild(h(`<div class="slot-hidden-note">
          另有 ${hiddenSlots.length} 个槽位没挂任何模型名（${hiddenSlots.map((n) => esc(n)).join('、')}），不在 /v1/models 里，也不在这里列卡片。</div>`));
      }
      const listCard = h(`<div class="list-card">
        <div class="list-head">
          <span class="list-head-title">模型清单</span>
          <span class="list-head-meta">GET /v1/models</span>
        </div>
      </div>`);
      listCard.appendChild(table);
      root.appendChild(listCard);

      traceBtn.addEventListener('click', async () => {
        traceBtn.disabled = true;
        const old = traceBtn.textContent;
        traceBtn.textContent = '检测中…';
        try {
          const r = await api.post('/admin/models/trace', {});
          if (!r.ran) {
            toast(r.why || '没能启动置信度检测', 'warn');
            traceBtn.disabled = false;
            traceBtn.textContent = old;
            return;
          }
          let st = {};
          for (let i = 0; i < 450; i++) {
            await new Promise((ok) => setTimeout(ok, 2000));
            const hh = await api.get('/health');
            st = (hh && hh.qimei_trace) || {};
            if (!st.running) break;
            traceBtn.textContent = `检测中 ${st.done || 0}/${st.total || 0}`;
          }
          if (st.running) toast('置信度检测还在跑，稍后再看结果', 'warn');
          else if (st.error) toast('置信度检测失败：' + st.error, 'bad');
          else toast('置信度检测完成', 'good');
          await load();
          paint();
        } catch (e) {
          traceBtn.disabled = false;
          traceBtn.textContent = old;
          toastError(e);
        }
      });

      probeBtn.addEventListener('click', async () => {
        probeBtn.disabled = true;
        const old = probeBtn.textContent;
        probeBtn.textContent = '探测中…';
        const meta = root.querySelector('#probe-meta');
        if (meta) meta.textContent = '正在逐个槽位打上游（每发 max_tokens=1）…';
        try {
          const r = await api.post('/admin/models/probe', {});
          await load();
          paint();
          const bad = (r.slots || []).filter((x) => !x.ok);
          toast(bad.length
            ? `${r.passed}/${r.total} 个槽位通了，${bad.length} 个没探到（${bad.map((b) => b.slot).join('、')}）`
            : `${r.total} 个槽位全部探到（${(r.ms / 1000).toFixed(1)}s）`,
            bad.length ? 'warn' : 'good');
        } catch (e) {
          probeBtn.disabled = false;
          probeBtn.textContent = old;
          if (meta) meta.textContent = '探测失败：' + (e.message || e);
          toastError(e);
        }
      });
    }

    paint();
    return { node: root };
  },
};
