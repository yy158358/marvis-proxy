/* ============================================================
   pages/accounts.js —— 账号池
   一行一个号：左边身份 + 额度条（条在名字下面），中间今日用量与健康信息，右边操作。
   号一多就折叠：正常的号压成一行（约 52px），有问题的（失效/停用/3 天内到期）
   默认展开成完整版；列表头可「全部展开 / 全部收起」。
   ============================================================ */

import {
  api, h, esc, fmtInt, fmtAgo, fmtTime, fmtPct, fmtTok, fmtPts,
  ledTag, toast, toastError, copyBox, countUp, accSeqMap, seqNo,
  openModal, closeModal,
} from '../core.js';

const STATE_KIND = { active: 'ok', disabled: 'warn', expired: 'bad' };
// 接口给的是原始英文状态词，界面上要说人话
const STATE_LABEL = { active: '正常', disabled: '已停用', expired: '已失效' };


/* 有问题的号排前面：失效 → 停用 → 正常；同组按 id */
function rank(a) {
  if (a.status === 'expired') return 0;
  if (a.status === 'disabled') return 1;
  return 2;
}

/* 额度条：没拿到上游数据时先占位，别显示 0 骗人 */
function quotaHtml(w) {
  if (!w) return `<div class="acc-bar"><i style="width:0%"></i></div>
    <div class="acc-quota-num"><span class="cell-mute">额度读取中…</span></div>`;
  if (!w.ok || w.used === null || w.total === null) {
    return `<div class="acc-bar"><i style="width:0%"></i></div>
      <div class="acc-quota-num"><span class="cell-mute">额度读取失败 · 上游没给数</span></div>`;
  }
  const pct = Number(w.percent) || 0;
  const cls = pct > 90 ? ' is-alert' : pct > 70 ? ' is-warn' : '';
  return `<div class="acc-bar${cls}"><i style="width:${Math.min(100, pct).toFixed(1)}%"></i></div>
    <div class="acc-quota-num">${esc(fmtPts(w.used))} / ${esc(fmtPts(w.total))}
      <em>${esc(fmtPct(pct))}</em></div>`;
}

function usageHtml(t) {
  if (!t) return '今日用量读取中…';
  if (!t.requests) return '今日还没有请求';
  return `今日 ${esc(fmtInt(t.requests))} 次 · 输入 ${esc(fmtTok(t.prompt))} · 输出 ${esc(fmtTok(t.completion))} · 消耗 ${esc(fmtPts(t.spend))}`;
}

/* 卡片只放这几样：是谁、额度用掉多少、还剩多久、启停。
   今日用量、上次使用、在途、完整指纹、凭证、备注都收进点开的详情弹窗。 */
function rowHtml(a, seq) {
  const kind = STATE_KIND[a.status] || 'idle';
  const stateText = a.status === 'active' ? '正常' : (STATE_LABEL[a.status] || a.status);
  const tag = ledTag(stateText, kind);
  const bad = a.status === 'expired' ? ' is-bad' : '';
  const q36 = String(a.qimei36 || '').toLowerCase();
  const q36Short = q36 ? q36.slice(0, 8) + '…' + q36.slice(-4) : '全局';
  const days = a.days_left;
  const expText = days === null || days === undefined
    ? '有效期未知'
    : days < 0 ? `有效期已过 ${Math.abs(days).toFixed(0)} 天` : `有效期 ${days.toFixed(0)} 天`;
  const expCls = (days !== null && days !== undefined && days < 0) ? ' is-bad'
    : (days !== null && days !== undefined && days < 4) ? ' is-warn' : '';
  const cur = a.current ? ' is-current' : '';
  return `<article class="acc-item${bad}${cur}" data-id="${a.id}" role="button" tabindex="0" title="点击查看详情">
      <div class="acc-idline">
        <span class="acc-id">${esc(seqNo(seq, a.id, '#' + a.id))}</span>
        <span class="acc-oid" title="OpenID 前 6 位（脱敏）">${esc(a.openid || a.tail || '')}</span>
        <span class="acc-q36${q36 ? '' : ' is-global'}" title="${esc(q36 || '未单独设置，沿用全局 marvis_qimei36')}">指纹 <span class="acc-q36-val">${esc(q36Short)}</span></span>
        ${tag}
        ${a.current ? '<span class="acc-cur">使用中</span>' : ''}
        <span class="acc-exp${expCls}">${esc(expText)}</span>
      </div>
      <div class="acc-quota" data-slot="quota">${quotaHtml(a.wallet)}</div>
      <div class="acc-acts">
        <button class="btn btn-xs btn-ghost" data-act="toggle" type="button">${a.status === 'active' ? '停用' : '启用'}</button>
        <button class="btn btn-xs btn-ghost" data-act="switch" type="button"${a.current ? ' disabled' : ''}>切到此号</button>
        <button class="btn btn-xs btn-ghost acc-more" data-act="detail" type="button" title="账号详情" aria-label="账号详情">⋯</button>
      </div>
    </article>`;
}

/* 详情弹窗：卡片上省掉的那些信息，全在这里一次看全 */
function detailBody(a) {
  const t = a.today || {};
  const w = a.wallet || {};
  const q36 = String(a.qimei36 || '').toLowerCase();
  const days = a.days_left;
  const expText = days === null ? '未知' : days < 0 ? `已过期 ${Math.abs(days)} 天` : `${days.toFixed(0)} 天`;
  const walletText = (w.ok && w.used !== null && w.used !== undefined)
    ? `${fmtPts(w.used)} / ${fmtPts(w.total)}（${fmtPct(w.percent)}）`
    : (w.used === undefined ? '读取中…' : '读取失败 · 上游没给数');
  const todayText = t.requests
    ? `${fmtInt(t.requests)} 次 · 输入 ${fmtTok(t.prompt)} · 输出 ${fmtTok(t.completion)} · 消耗 ${fmtPts(t.spend)}`
    : (t.requests === undefined ? '读取中…' : '今日还没有请求');
  const probeRow = (() => {
    const pr = probeCache[String(a.id)];
    if (!pr) return [];
    const text = pr.ok
      ? `${pr.status} · ${fmtInt(pr.ms)}ms（${fmtTime(pr.at)}）`
      : `${pr.msg || '失败'}（${fmtTime(pr.at)}）`;
    return [['最近探活', text, pr.ok ? 'wide is-probe' : 'wide is-probe is-probe-bad']];
  })();
  /* 每个格子：k 是标签、v 是值，第三位控制附加类（wide=整行、mono=等宽）。
     手机上一行放两格，长文本（用量/额度/指纹/凭证）占整行，比原来一列到底短一半。 */
  const items = [
    ...probeRow,
    ['状态', (STATE_LABEL[a.status] || a.status) + (a.current ? ' · 在岗' : '')],
    ['剩余有效期', expText + (a.expiry_warn ? ` · ${a.expiry_warn}` : '')],
    ['在途请求', String(a.inflight === undefined ? 0 : a.inflight)],
    ['成功 / 失败', `${fmtInt(a.ok_count)} / ${fmtInt(a.fail_count)}`],
    ['上次使用', a.last_used ? `${fmtTime(a.last_used)}（${fmtAgo(a.last_used)}）` : '从未使用', 'wide'],
    ['今日用量', todayText, 'wide'],
    ['池内额度', walletText, 'wide'],
    ['设备指纹', q36 || '未单独设置，沿用全局', 'wide mono q36'],
    ['凭证', `token ${fmtInt(a.token_len)} 字符 · ${a.has_refresh ? '有 refresh' : '无 refresh'}`, 'wide'],
  ];
  return h(`<div class="acc-detail">
      <div class="acc-kv-list">${items.map(([k, v, cls]) => `<div class="acc-kv${cls ? ' ' + cls : ''}"><span class="k">${esc(k)}</span><span class="v">${cls && cls.includes('q36') ? `<span class="acc-q36-full">${esc(v)}</span><span class="acc-q36-acts"><button class="acc-q36-edit" data-act="qimei" data-id="${a.id}" title="填写真实设备指纹（36 位十六进制）" aria-label="填写设备指纹"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11.5 2.5l2 2-8 8H3.5v-2l8-8z"/></svg></button><button class="acc-q36-cloud" data-act="rotate_qimei" data-id="${a.id}" title="云端生成一枚新的合法指纹（约 30 秒）" aria-label="云端换指纹"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M13.5 8a5.5 5.5 0 1 1-1.6-3.9"/><path d="M13.5 2.5V5H11"/></svg></button></span>` : esc(v)}</span></div>`).join('')}</div>
      <div class="acc-detail-note">
        <span class="acc-detail-note-label">备注</span>
        <span class="acc-detail-note-text">${esc(a.note || '—')}</span>
      </div>
    </div>`);
}

/* 探活结果写到弹窗里：不依赖整页重绘，点完立刻能看到 */
function showProbeRow(id) {
  /* 探活结果写进 probeCache，任何一次重绘（paint → refreshOpenDetail）都会把它渲染成
     第一格；这里只做「不等重绘、立刻显示」，直接改已打开弹窗里那一格。 */
  const pr = probeCache[String(id)];
  const bodyEl = document.getElementById('modal-body');
  if (!pr || !bodyEl) return;
  const list = bodyEl.querySelector('.acc-kv-list');
  if (!list) return;
  const text = pr.ok
    ? `${pr.status} · ${fmtInt(pr.ms)}ms（${fmtTime(pr.at)}）`
    : `${pr.msg || '失败'}（${fmtTime(pr.at)}）`;
  let cell = list.querySelector('.acc-kv.is-probe');
  if (!cell) {
    cell = document.createElement('div');
    cell.innerHTML = '<span class="k">最近探活</span><span class="v"></span>';
    list.insertBefore(cell, list.firstChild);
  }
  cell.className = 'acc-kv wide is-probe' + (pr.ok ? '' : ' is-probe-bad');
  const v = cell.querySelector('.v');
  if (v) v.textContent = text;
}

/* 详情弹窗里「设备指纹」后面的编辑图标：填真实设备指纹（不再提供自动换码） */
document.addEventListener('click', (e) => {
  const btn = e.target.closest('.acc-q36-edit');
  if (!btn || btn.disabled) return;
  const a = rowsCacheRef().find((x) => String(x.id) === String(btn.dataset.id));
  if (!a) return;
  editQimei(a);
});

/* 详情弹窗里指纹旁的 ⟳：走云端（GitHub Actions）产一枚新 qimei36，约 30 秒 */
document.addEventListener('click', async (e) => {
  const btn = e.target.closest('.acc-q36-cloud');
  if (!btn || btn.disabled) return;
  const a = rowsCacheRef().find((x) => String(x.id) === String(btn.dataset.id));
  if (!a) return;
  btn.disabled = true;
  btn.classList.add('is-busy');
  const oldTitle = btn.title;
  btn.title = '云端产指纹中…（约 30 秒）';
  toast(`#${a.id} 正在云端产指纹，约 30 秒…`);
  try {
    const r = await api.post(`/admin/accounts/${a.id}/rotate_qimei`, {});
    const q = r.qimei36 || '';
    toast(`#${a.id} 云端换指纹成功：${q ? q.slice(0, 8) + '…' + q.slice(-4) : ''}`, 'good');
    await reloadRef();
    refreshOpenDetail();
  } catch (err) {
    toastError(err);
  } finally {
    btn.disabled = false;
    btn.classList.remove('is-busy');
    btn.title = oldTitle;
  }
});

let probeCache = {};   // id -> {status, ms, actual_model, at, ok, msg}
let rowsCacheRef = () => [];
let reloadRef = () => {};
let detailOpen = null;   // 当前详情弹窗对应的账号 id

/* 详情里的「今日用量 / 上游额度」要二次请求才有，数据晚到时把已打开的弹窗重画一遍 */
function refreshOpenDetail() {
  if (!detailOpen) return;
  const root = document.getElementById('modal-root');
  if (!root || root.hidden) { detailOpen = null; return; }
  const a = rowsCacheRef().find((x) => String(x.id) === String(detailOpen));
  if (!a) return;
  const bodyEl = document.getElementById('modal-body');
  if (!bodyEl) return;
  bodyEl.innerHTML = '';
  bodyEl.appendChild(detailBody(a));
}

function openDetail(id) {
  const a = rowsCacheRef().find((x) => String(x.id) === String(id));
  if (!a) return;
  detailOpen = String(a.id);
  const seq = accSeqMap(rowsCacheRef());
  const title = `${seqNo(seq, a.id, '#' + a.id)} 账号详情`;
  const body = detailBody(a);
  const fail = (e, btn) => { toastError(e); if (btn) btn.disabled = false; };
  const actions = [
    {
      label: a.current ? '使用中' : '切到此号',
      kind: a.current ? 'btn-ghost' : 'btn-primary',
      onClick: async (btn) => {
        if (a.current) return;
        btn.disabled = true;
        try { await api.post(`/admin/accounts/${a.id}/use`, {}); toast(`已切到 #${a.id}`, 'good'); closeModal(); await reloadRef(); }
        catch (e) { fail(e, btn); }
      },
    },
    {
      label: '探活',
      onClick: async (btn) => {
        btn.disabled = true;
        const label = btn.textContent;
        btn.textContent = '探测中…';
        try {
          const r = await api.post(`/admin/accounts/${a.id}/probe`, {});
          const pr = (r && r.probe) || {};
          probeCache[String(a.id)] = {
            ok: pr.ok !== false,
            status: pr.status || 0,
            ms: pr.ms || 0,
            actual_model: pr.actual_model || '',
            msg: pr.msg || pr.code || '',
            at: Math.floor(Date.now() / 1000),
          };
          if (probeCache[String(a.id)].ok) {
            toast(`#${a.id} 探活 ${pr.status} · ${fmtInt(pr.ms)}ms`, 'good');
          } else {
            toast(`#${a.id} 探活失败：${pr.msg || pr.code || '未知原因'}`, 'bad');
          }
          showProbeRow(a.id);
          try { await reloadRef(); } catch (_) { /* 列表刷新失败不影响弹窗里的结果 */ }
        } catch (e) { fail(e, btn); }
        finally { btn.textContent = label; btn.disabled = false; }
      },
    },
    {
      label: '续期',
      onClick: async (btn) => {
        btn.disabled = true;
        try { await api.post(`/admin/accounts/${a.id}/refresh`, {}); toast(`#${a.id} 已续期`, 'good'); closeModal(); await reloadRef(); }
        catch (e) { fail(e, btn); }
      },
    },
    {
      label: '启用',
      onClick: async (btn) => {
        btn.disabled = true;
        try {
          await api.post(`/admin/accounts/${a.id}/enable`);
          toast(`#${a.id} 已启用`, 'good');
          closeModal(); await reloadRef();
        } catch (e) { fail(e, btn); }
      },
    },
    {
      label: '停用',
      onClick: async (btn) => {
        btn.disabled = true;
        try {
          await api.post(`/admin/accounts/${a.id}/disable`);
          toast(`#${a.id} 已停用`, 'good');
          closeModal(); await reloadRef();
        } catch (e) { fail(e, btn); }
      },
    },
    { label: '改备注', onClick: () => editNote(a) },
    {
      label: '删除', kind: 'btn-danger',
      onClick: async (btn) => {
        if (!window.confirm(`确定删除 #${a.id}？这个号会连同凭证一起移除，撤不回来。`)) return;
        btn.disabled = true;
        try { await api.post(`/admin/accounts/${a.id}/delete`); toast(`已删除 #${a.id}`, 'good'); closeModal(); await reloadRef(); }
        catch (e) { fail(e, btn); }
      },
    },
  ];
  openModal({ title, body, actions });
}

function editNote(a) {
  detailOpen = null;
  const body = h(`<div class="stack" style="gap:10px">
      <div class="field">
        <label class="field-label" for="acc-note-in">备注</label>
        <input class="input" id="acc-note-in" type="text" maxlength="200"
               placeholder="这个号用在哪、怎么来的…" value="${esc(a.note || '')}">
      </div>
    </div>`);
  const input = body.querySelector('#acc-note-in');
  openModal({
    title: `#${a.id} 备注`,
    body,
    actions: [
      {
        label: '保存', kind: 'btn-primary',
        onClick: async (btn) => {
          btn.disabled = true;
          try {
            await api.post(`/admin/accounts/${a.id}/note`, { note: input.value.trim() });
            toast(`#${a.id} 备注已保存`, 'good');
            closeModal();
            await reloadRef();
          } catch (e) { toastError(e); btn.disabled = false; }
        },
      },
      { label: '取消', onClick: () => closeModal() },
    ],
  });
  setTimeout(() => { input.focus(); input.select(); }, 60);
}

function editQimei(a) {
  detailOpen = null;
  const cur = String(a.qimei36 || '');
  const body = h(`<div class="stack" style="gap:10px">
      <div class="field">
        <label class="field-label" for="acc-q36-in">真实设备指纹 qimei36</label>
        <input class="input mono" id="acc-q36-in" type="text" maxlength="36"
               placeholder="36 位十六进制（粘贴真实设备的指纹）"
               value="${esc(cur)}" spellcheck="false" autocomplete="off">
        <p class="field-hint">留空 = 沿用全局 <code>marvis_qimei36</code>。
          只填真机 / 官方客户端采集到的值：脚本生成的值会被上游风控，仅前 1~2 次可用。</p>
      </div>
    </div>`);
  const input = body.querySelector('#acc-q36-in');
  openModal({
    title: `#${a.id} 设备指纹`,
    body,
    actions: [
      {
        label: '保存', kind: 'btn-primary',
        onClick: async (btn) => {
          const q = input.value.trim().toLowerCase();
          if (q && !/^[0-9a-f]{36}$/.test(q)) {
            toast('必须是 36 位十六进制（或留空表示用全局值）', 'bad');
            return;
          }
          btn.disabled = true;
          try {
            await api.post(`/admin/accounts/${a.id}/qimei`, { qimei36: q });
            toast(q ? `#${a.id} 已填指纹 ${q.slice(0, 6)}…${q.slice(-4)}` : `#${a.id} 已改回全局指纹`, 'good');
            closeModal();
            await reloadRef();
          } catch (e) { toastError(e); btn.disabled = false; }
        },
      },
      { label: '取消', onClick: () => closeModal() },
    ],
  });
  setTimeout(() => { input.focus(); input.select(); }, 60);
}

/* 加号/换指纹后：轮询后台产指纹进度，完成后刷新列表 */
async function pollQimeiTask(id, tries = 20) {
  for (let i = 0; i < tries; i++) {
    await new Promise((ok) => setTimeout(ok, 4000));
    try {
      const r = await api.post(`/admin/accounts/${id}/qimei_task`, {});
      if (r.state === 'done') {
        toast(`#${id} 指纹已就绪：${(r.qimei36 || '').slice(0, 8)}…`, 'good');
        if (typeof reloadRef === 'function') await reloadRef();
        refreshOpenDetail();
        return;
      }
      if (r.state === 'failed') {
        toast(`#${id} 云端产指纹失败：${r.reason || '未知'}`, 'warn');
        return;
      }
    } catch (_) { /* 忽略单次失败 */ }
  }
  toast(`#${id} 指纹仍在生成中，稍后刷新查看`, 'info');
}

function cloudPanel() {
  const box = h(`<details class="cloud-set">
    <summary class="cloud-set-head"><span class="cloud-set-title">云端产指纹</span>
      <button id="cloud-dev-help" class="cloud-help-btn" type="button" title="不会操作？点这里看设备码授权使用说明" aria-label="查看设备码授权使用说明">使用说明</button>
      <span class="cloud-set-state" id="cloud-state">检查中…</span></summary>
    <div class="cloud-set-body">
      <p class="cloud-set-tip">点 ⟳ 触发一次 CI，由官方 SDK 注册一枚新 qimei36（约 30 秒）。<br>
      仓库和 token 都用你自己的，不填就用不了这个按钮。</p>
      <label class="cloud-set-row"><span>仓库</span>
        <input id="cloud-repo" type="text" placeholder="你的用户名/runtime-bins" autocomplete="off"></label>
      <label class="cloud-set-row"><span>Token</span>
        <input id="cloud-token" type="password" placeholder="github_pat_…（已保存则留空）" autocomplete="off"></label>
      <label class="cloud-set-check">
        <input id="cloud-create" type="checkbox">
        <span>顺手帮我建仓库（需 Account → Administration 写权限；不勾就自己先建空仓库）</span>
      </label>
      <div class="cloud-dev-code" id="cloud-dev-code" hidden>
        <div class="cloud-dev-label">第 2 步 · 在 GitHub 页面输入这串配对码（已自动复制）</div>
        <div class="cloud-dev-value" id="cloud-dev-value">--------</div>
        <a class="cloud-dev-link" id="cloud-dev-link" href="https://github.com/login/device"
           target="_blank" rel="noopener">打不开页面？点这里手动打开 github.com/login/device →</a>
      </div>
      <div class="cloud-set-acts">
        <button id="cloud-gh" class="btn btn-sm" type="button" hidden>GitHub 网页授权</button>
        <button id="cloud-dev" class="btn btn-sm" type="button">GitHub 设备码授权</button>
        <button id="cloud-save" class="btn btn-sm" type="button">保存</button>
        <button id="cloud-init" class="btn btn-sm btn-primary" type="button">一键初始化</button>
        <button id="cloud-check" class="btn btn-sm" type="button">检查仓库</button>
        <span class="cloud-set-msg" id="cloud-msg"></span>
      </div>
      <p class="cloud-set-note">初始化会建仓库 → 提交 workflow → 建 release → 上传原生库。<br>
      需 token 有 Administration / Contents / Actions 权限，本机需装 Marvis 客户端。</p>
    </div>
  </details>`);

  const repoEl = box.querySelector('#cloud-repo');
  const tokEl = box.querySelector('#cloud-token');
  const msgEl = box.querySelector('#cloud-msg');
  const stEl = box.querySelector('#cloud-state');

  const setMsg = (t, cls) => { msgEl.textContent = t || ''; msgEl.className = 'cloud-set-msg' + (cls ? ' ' + cls : ''); };

  async function refresh() {
    try {
      const d = await api.get('/admin/qimei_cloud');
      if (d.repo && !repoEl.value) repoEl.value = d.repo;
      // 原生库：本地有就用本地，没有就看线上 release 是否已有 bins
      const parts = [];
      if (d.has_native) parts.push('原生库（本地）');
      else if (d.online_bins && d.online_bins.present) parts.push('原生库（线上 ' + (d.online_bins.size / 1048576).toFixed(1) + ' MB）');
      else parts.push('缺原生库');
      parts.push(d.has_token ? '已授权' : '未授权');
      parts.push(d.repo || '未填仓库');
      stEl.textContent = parts.join(' · ');
      stEl.dataset.ok = d.ready ? '1' : '0';

      if (d.ready) {
        setMsg(d.bins_source === 'online'
          ? '已就绪（用线上仓库里的原生库产指纹，本机不需要原生库）'
          : '已就绪', 'is-good');
      } else if (!d.has_native && !(d.online_bins && d.online_bins.present)
                 && d.missing_native && d.missing_native.length) {
        setMsg('本机缺：' + d.missing_native.join(', ') + '；线上也没有 bins —— 装一次 Marvis 客户端后点「一键初始化」', 'is-bad');
      } else if (d.reason) {
        setMsg(d.reason, 'is-bad');
      }
      // 网页授权需要 client_secret（只有部署者自己有），设备码只需要 client_id
      try {
        const g = await api.get('/admin/github/status');
        const ghBtn = box.querySelector('#cloud-gh');
        if (ghBtn) ghBtn.hidden = !g.ok;
        const devBtn = box.querySelector('#cloud-dev');
        if (devBtn) devBtn.disabled = !(g.client_id || g.ok);
        if (!g.ok && !g.client_id) {
          setMsg('未配置 github_oauth_client_id：请在 config.json 填上（OAuth App 还要勾 Enable Device Flow）', 'is-bad');
        }
      } catch (_) {}
    } catch (e) {
      stEl.textContent = '检查失败';
    }
  }

  // GitHub OAuth 授权（拿的是用户自己的 token，不涉及项目作者的账号）
  box.querySelector('#cloud-gh').addEventListener('click', async () => {
    try {
      const st = await api.get('/admin/github/status');
      if (!st.ok) {
        setMsg('未配置 OAuth App：需要主人先在 config.json 填 github_oauth_client_id / client_secret（见 README）', 'is-bad');
        return;
      }
      setMsg('正在跳转 GitHub 授权…');
      const w = window.open('/admin/github/login', '_blank', 'width=520,height=680');
      if (!w) { setMsg('弹窗被拦截，请允许弹窗后重试', 'is-bad'); return; }
      // 轮询：授权完成后 token 会被写入，state 会变为「token 已存」
      let n = 0;
      const timer = setInterval(async () => {
        n++;
        try {
          const d = await api.get('/admin/qimei_cloud');
          if (d.has_token) {
            clearInterval(timer);
            try { w.close(); } catch (_) {}
            setMsg('已用 GitHub 授权，token 已保存', 'is-good');
            await refresh();
          }
        } catch (_) {}
        if (n > 60) { clearInterval(timer); setMsg('等待授权超时（可手动填 token）', 'is-bad'); }
      }, 2000);
    } catch (err) { setMsg(err.message || '打开授权失败', 'is-bad'); }
  });

  // 设备码授权：用户只输 8 位码，不用给密码
  /* 设备码授权：不会操作的人点「?」看说明（步骤 + 弹窗被拦怎么办） */
  function openDeviceHelp() {
    const body = h(`<div class="stack" style="gap:10px">
      <p class="cloud-help-lead">授权 GitHub 有两种办法，任选其一。点开下面要用的那一种看步骤。</p>

      <details class="cloud-help-sec" open>
        <summary class="cloud-help-sec-title">方式 A · 设备码授权（推荐，不用自己建 token）</summary>
        <ol class="cloud-help-steps">
          <li>点「<b>GitHub 设备码授权</b>」。浏览器会自动打开 GitHub 的授权页，同时在按钮下方显示一串 8 位配对码（已自动复制）。</li>
          <li>在 GitHub 页面粘贴配对码，点 <b>Continue</b>。</li>
          <li>确认页面显示的权限请求后，点 <b>Authorize</b>。</li>
          <li>回到本页，等几秒 —— 状态会变成「授权成功，token 已保存」。</li>
        </ol>
        <div class="notice is-warn" style="margin:8px 0 0">
          <strong>页面没自动打开 / 被弹窗拦截？</strong>
          点完按钮后下方会出现一条链接 <code>github.com/login/device</code>，手动打开它，输入配对码即可。
        </div>
      </details>

      <details class="cloud-help-sec">
        <summary class="cloud-help-sec-title">方式 B · 手动填 Token（自己建一个 GitHub PAT）</summary>
        <div class="cloud-help-sub">创建 Token 的步骤：</div>
        <ol class="cloud-help-steps">
          <li>打开 <code>github.com/settings/personal-access-tokens</code>，点 <b>Generate new token</b>（Fine-grained personal access token）。</li>
          <li>Token name 随便起（如 <code>marvis-qimei</code>）；Expiration 设一个期限。</li>
          <li><b>Repository access</b> 选 <b>Only select repositories</b>，选中放 bins 的那个仓库；<b>仓库还没建</b>就先选 <b>All repositories</b>（建完仓库再回来改也行）。</li>
          <li><b>Permissions → Repository permissions</b> 里打开：<b>Contents</b>、<b>Workflows</b>、<b>Actions</b>，都选 <b>Read and write</b>；要用「顺手帮我建仓库」再加 <b>Administration</b>（Read and write）。</li>
          <li>点 <b>Generate token</b>，把生成的 <code>github_pat_…</code> 复制下来，粘到上面的 Token 框里，点「保存」。</li>
        </ol>
      </details>

      <details class="cloud-help-sec">
        <summary class="cloud-help-sec-title">仓库怎么来（二选一）</summary>
        <ul class="cloud-help-steps">
          <li><b>自己建</b>：GitHub 右上角 + → New repository → 选 Private、不要勾 README → 把「用户名/仓库名」填到上面的仓库框。</li>
          <li><b>让我建</b>：勾上「顺手帮我建仓库」，这时 Token 要带 Administration（Read and write）权限。</li>
        </ul>
      </details>

      <p class="field-hint">配对码约 15 分钟内有效，过期就再点一次按钮。token 只保存在本机 config.json，授权/使用的是你自己的 GitHub 账号；设备码授权不需要 client_secret。</p>
    </div>`);
    openModal({
      title: '云端产指纹 · 使用说明',
      body,
      actions: [
        { label: '用设备码开始授权', kind: 'btn-primary', onClick: () => {
          closeModal();
          box.open = true;                       // 展开面板，配对码要在下面看
          box.querySelector('#cloud-dev').click();
        } },
        { label: '知道了', kind: 'btn-ghost', onClick: closeModal },
      ],
    });
  }
  // 「?」在 <summary> 里：阻止冒泡，否则点它会连带把面板展开/收起
  box.querySelector('#cloud-dev-help').addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    openDeviceHelp();
  });

  box.querySelector('#cloud-dev').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    // 先同步开一个空白窗（必须在用户手势的同一帧里，否则会被弹窗拦截），
    // 拿到授权地址后再把它导过去 —— 这样点一下就能自动跳到 GitHub。
    let win = null;
    try { win = window.open('', '_blank'); } catch (_) {}
    try {
      const r = await api.post('/admin/github/device/start', {});
      if (!r.ok) {
        if (win) { try { win.close(); } catch (_) {} }
        setMsg(r.reason || '获取设备码失败', 'is-bad');
        return;
      }
      const code = r.user_code, uri = r.verification_uri;
      try { navigator.clipboard && navigator.clipboard.writeText(code); } catch (_) {}
      // 大号显示配对码 + 可点链接
      const codeBox = box.querySelector('#cloud-dev-code');
      const codeVal = box.querySelector('#cloud-dev-value');
      const codeLink = box.querySelector('#cloud-dev-link');
      if (codeVal) codeVal.textContent = code;
      if (codeLink) codeLink.href = uri;
      if (codeBox) { codeBox.hidden = false; codeBox.dataset.copied = '1'; }
      if (win && !win.closed) {
        try { win.location.href = uri; } catch (_) { win = null; }
      }
      setMsg(win ? '第 2 步：在 GitHub 页面输入上方配对码，点 Authorize（授权完这里会自动更新）…'
                 : '弹窗被拦截了：点上方那个链接手动打开 GitHub，输入配对码并点 Authorize…', '');
      let n = 0, stop = false;
      while (!stop && n++ < 120) {
        await new Promise((ok) => setTimeout(ok, Math.max(3000, (r.interval || 5) * 1000)));
        try {
          const p = await api.post('/admin/github/device/poll', { sid: r.sid });
          if (p.state === 'done') {
            setMsg('授权成功，token 已保存（' + (p.login || '') + '）', 'is-good');
            const cb = box.querySelector('#cloud-dev-code'); if (cb) cb.hidden = true;
            stop = true;
            await refresh();
          } else if (p.state === 'denied') { setMsg('你拒绝了授权', 'is-bad'); stop = true; }
          else if (p.state === 'expired') { setMsg('设备码过期，请重新点一次', 'is-bad'); stop = true; }
        } catch (_) {}
      }
      if (!stop) setMsg('等待授权超时', 'is-bad');
    } catch (err) { setMsg(err.message || '设备码授权失败', 'is-bad'); }
    finally { btn.disabled = false; }
  });

  box.querySelector('#cloud-save').addEventListener('click', async (e) => {
    const btn = e.currentTarget; btn.disabled = true;
    setMsg('保存中…');
    try {
      await api.post('/admin/qimei_cloud/save', { repo: repoEl.value.trim(), token: tokEl.value.trim() });
      tokEl.value = '';
      setMsg('已保存', 'is-good');
      await refresh();
    } catch (err) { setMsg(err.message || '保存失败', 'is-bad'); }
    finally { btn.disabled = false; }
  });

  // 只检查、不改动：仓库在不在 → release 里有没有 bins → 本机有没有原生库
  box.querySelector('#cloud-check').addEventListener('click', async (e) => {
    const btn = e.currentTarget; btn.disabled = true;
    setMsg('检查中…');
    try {
      const d = await api.get('/admin/qimei_cloud');
      const parts = [];
      parts.push(d.repo ? '仓库 ' + d.repo : '未填仓库');
      if (d.online_bins && d.online_bins.checked) {
        parts.push(d.online_bins.present
          ? '已有原生库 ' + (d.online_bins.size / 1048576).toFixed(1) + ' MB'
          : '仓库里还没有原生库');
      }
      parts.push(d.has_native ? '本机有原生库' : '本机无原生库');
      if (d.ready) {
        setMsg(parts.join(' · ') + ' —— 可直接出 qimei36', 'is-good');
      } else if (d.bins_source === 'none' && d.repo) {
        setMsg(parts.join(' · ') + ' —— 先在装过 Marvis 的机器上点一次「一键初始化」', 'is-bad');
      } else {
        setMsg(parts.join(' · ') + (d.reason ? ' —— ' + d.reason : ''), 'is-bad');
      }
      await refresh();
    } catch (err) { setMsg(err.message || '检查失败', 'is-bad'); }
    finally { btn.disabled = false; }
  });

  box.querySelector('#cloud-init').addEventListener('click', async (e) => {
    const btn = e.currentTarget; btn.disabled = true;
    setMsg('初始化中：建仓库 → 提交 workflow → 上传原生库（约 1 分钟）…');
    try {
      const repoNameEl = document.getElementById('cloud-create');
      const createRepo = !!(repoNameEl && repoNameEl.checked);
      const cur = (repoEl.value || '').trim();
      const nameOnly = cur || 'runtime-bins';   // 原样传后端，支持「用户名/仓库名」
      const r = await api.post('/admin/qimei_cloud/init', {
        repo_name: nameOnly, token: tokEl.value.trim(), create_repo: createRepo,
      });
      if (r.ok) {
        const m = r.mode === 'reused'
          ? '仓库里已有原生库，云端产指纹可直接用（这台机器不需要原生库）'
          : '已打包本机原生库并上传，之后任何设备都能复用';
        setMsg('完成：' + (r.repo || '') + ' —— ' + m, 'is-good');
        tokEl.value = '';
        if (r.repo) repoEl.value = r.repo;
      } else if (r.mode === 'need_native') {
        setMsg('这台机器没有原生库，仓库里也没有 bins-pack.tgz。'
             + '请在装过 Marvis 客户端的那台机器上点一次「一键初始化」，之后这台机器就能直接复用。', 'is-bad');
      } else if (r.need_repo) {
        setMsg('仓库不存在：先自己在 GitHub 建一个空私有仓库（不勾 README），'
             + '仓库名填进去再点一次；或勾上「顺手帮我建仓库」并给 token 加 Administration 权限。', 'is-bad');
      } else {
        setMsg((r.reason || '初始化失败') + ((r.steps || []).length ? '（' + r.steps.slice(-2).join(' → ') + '）' : ''), 'is-bad');
      }
      await refresh();
    } catch (err) { setMsg(err.message || '初始化失败', 'is-bad'); }
    finally { btn.disabled = false; }
  });

  refresh();
  return box;
}

export default {
  sub: '手动选号：服务端只用「使用中」那一个号，不做自动轮换（4100404 风控时会自动切一次号重试）。要换就在行上点「切到此号」。',

  async render() {
    const root = h(`<div class="stack"></div>`);

    /* ---------------- 读数带 ---------------- */
    const strip = h(`<div class="strip">
      <div class="readout is-good"><span class="readout-label">正常</span>
        <span class="readout-value"><span class="rv-main">0</span><span class="readout-unit">个</span></span>
        <span class="readout-note" data-note="act">—</span></div>
      <div class="readout"><span class="readout-label">在岗</span>
        <span class="readout-value"><span class="rv-main">—</span></span>
        <span class="readout-note" data-note="cur">—</span></div>
      <div class="readout"><span class="readout-label">已失效</span>
        <span class="readout-value"><span class="rv-main">0</span><span class="readout-unit">个</span></span>
        <span class="readout-note" data-note="exp">—</span></div>
      <div class="readout"><span class="readout-label">池内额度</span>
        <span class="readout-value"><span class="rv-main">—</span></span>
        <span class="readout-note" data-note="quota">读取上游额度…</span></div>
    </div>`);

    /* ---------------- 加号面板 ---------------- */
    const addPanel = h(`
      <div class="block" id="add-panel" style="display:none">
        <div class="shead"><span class="shead-label">加号</span><span class="shead-rule"></span>
          <span class="shead-meta">授权链接约 5 分钟有效</span></div>
        <div class="well" style="padding:16px">
          <p class="field-hint" style="margin:0 0 12px">
            ⚠️ <strong>别连着加号</strong>：短时间内加超过两个号会直接招来风控（新号一登录就
            <code>403 / 4100404</code>，严重时整池暂停）。加完一个先用它跑一句话，确认能出内容，再加下一个。
          </p>
          <div class="form-row">
            <div class="field" style="min-width:150px">
              <label class="field-label" for="login-type">登录方式</label>
              <select class="select" id="login-type">
                <option value="QC">QQ 登录</option>
                <option value="WX">微信登录</option>
              </select>
            </div>
            <button class="btn btn-primary" id="login-start">生成授权链接</button>
          </div>
          <div id="login-step2" style="display:none;margin-top:16px">
            <div class="field">
              <span class="field-label">在手机浏览器打开</span>
              <div id="login-url"></div>
              <p class="field-hint" id="login-hint"></p>
              <p class="field-hint" id="login-expire"></p>
            </div>
            <div class="field" style="margin-top:16px">
              <label class="field-label" for="login-text">把落地页整段内容粘回来</label>
              <textarea class="textarea" id="login-text" placeholder="JSON 正文优先；没有就贴地址栏整条 URL"></textarea>
              <p class="field-hint">回填后调用 <code>POST /admin/login/exchange</code>，凭证直接入库，不会回显明文。</p>
            </div>
            <div class="row" style="margin-top:12px">
              <button class="btn btn-primary" id="login-exchange">兑换并加入池子</button>
              <button class="btn btn-ghost" id="login-cancel">取消</button>
            </div>
          </div>
        </div>
      </div>`);

    const addBtn = h(`<button class="btn btn-xs btn-primary" id="add-open" type="button">＋ 加号</button>`);
    addBtn.addEventListener('click', () => {
      const open = addPanel.style.display === 'none';
      addPanel.style.display = open ? '' : 'none';
      addBtn.textContent = open ? '收起' : '＋ 加号';
      if (open) {
        addPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        document.getElementById('login-type').focus();
      }
    });

    /* 一键探测：以前每行一个「探测」，号多了要点 N 次；现在列表头一次全打（并发 4 路）。
       结果用列表上方居中的气泡弹一下，2 秒后自己消失——不用全局吐司（在右下角，离按钮太远）。 */
    const probeNote = h(`<div class="acc-probe-note" id="probe-note" style="display:none"><span class="acc-bubble"></span></div>`);
    const probeBubble = probeNote.querySelector('.acc-bubble');
    let probeTimer = 0;
    function sayBubble(text, kind, ms) {
      clearTimeout(probeTimer);
      /* 浮层贴到列表头的正下方、内容列居中，不挤动列表 */
      const hb = head.getBoundingClientRect();
      const cb = cardsWrap.getBoundingClientRect();
      probeNote.style.left = cb.left + 'px';
      probeNote.style.width = cb.width + 'px';
      probeNote.style.top = (hb.bottom + 6) + 'px';
      probeNote.style.display = '';
      probeBubble.className = 'acc-bubble' + (kind ? ' is-' + kind : '');
      probeBubble.textContent = text;
      probeBubble.classList.remove('is-out');
      /* 重新触发入场动画：摘掉节点再放回 */
      void probeBubble.offsetWidth;
      if (ms > 0) {
        probeTimer = setTimeout(() => {
          probeBubble.classList.add('is-out');
          probeTimer = setTimeout(() => { probeNote.style.display = 'none'; }, 220);
        }, ms);
      }
    }
    const probeAllBtn = h(`<button class="btn btn-xs btn-ghost" id="probe-all" type="button">一键探测</button>`);
    probeAllBtn.addEventListener('click', async () => {
      const label = probeAllBtn.textContent;
      probeAllBtn.disabled = true;
      probeAllBtn.textContent = '探测中…';
      sayBubble('正在探测（并发 4）…', '', 0);
      try {
        const r = await api.post('/admin/accounts/probe-all', {});
        const res = r.results || [];
        const secs = ((r.ms || 0) / 1000).toFixed(1);
        const at = new Date().toLocaleTimeString('zh-CN', { hour12: false });
        /* 一键探测的结果直接记进 probeCache：之后点开任一账号详情，
           「最近探活」那一格就是这次的结果，不用再单独点一次探活。 */
        const stamp = Math.floor(Date.now() / 1000);
        for (const x of res) {
          probeCache[String(x.id)] = {
            ok: x.ok !== false,
            status: x.status || 0,
            ms: x.ms || 0,
            actual_model: x.actual_model || '',
            msg: x.msg || x.code || '',
            at: stamp,
          };
        }
        if (res.length && detailOpen) refreshOpenDetail();
        if (!res.length) {
          sayBubble('池子里还没有号', 'bad', 2000);
        } else if (res.every((x) => x.ok)) {
          sayBubble(`探测 ${res.length}/${res.length} 全部通过 · ${secs}s · ${at}`, 'good', 2000);
        } else {
          const bad = res.filter((x) => !x.ok)
            .map((x) => `#${x.id}${x.status ? ' ' + x.status : ''}${x.msg ? ' ' + String(x.msg).slice(0, 60) : ''}`);
          sayBubble(`探测 ${r.passed}/${r.total} 通过 · ${secs}s · ${at} —— ${bad.join('；')}`, 'bad', 2000);
        }
        await reload();
      } catch (err) {
        sayBubble('探测失败：' + (err && err.message ? err.message : String(err)), 'bad', 2000);
      } finally {
        probeAllBtn.disabled = false;
        probeAllBtn.textContent = label;
      }
    });

    /* ---------------- 列表 ---------------- */
    const cardsWrap = h(`<div class="acc-list"></div>`);
    const detailMap = new Map();
    let rowsCache = [];
    let countsCache = {};

    function view(a) {
      const d = detailMap.get(a.id);
      return d ? { ...a, ...d } : a;
    }

    function paint(rows, counts) {
      rowsCache = rows;
      if (counts) countsCache = counts;
      const c = countsCache || {};
      const cells = strip.querySelectorAll('.rv-main');
      countUp(cells[0], c.active || 0, (v) => String(Math.round(v)));
      countUp(cells[2], c.expired || 0, (v) => String(Math.round(v)));
      strip.children[0].classList.toggle('is-alert', (c.expired || 0) > 0);
      strip.children[2].classList.toggle('is-alert', (c.expired || 0) > 0);

      const notes = strip.querySelectorAll('[data-note]');
      const expiring = rows.filter((a) => a.days_left !== null && a.days_left >= 0 && a.days_left < 4);
      notes[0].textContent = `共 ${c.total || 0} 个号在池子里`;
      /* 「在岗」这格放当前号：所有请求都走它（不再轮换） */
      const curRow = rows.find((a) => a.current) || rows.find((a) => a.id === c.active_id) || null;
      cells[1].textContent = curRow ? seqNo(accSeqMap(rows), curRow.id, '#' + curRow.id) : '—';
      notes[1].textContent = curRow ? '所有请求都走这个号' : '没有可用的在岗号';
      notes[2].textContent = (c.expired || 0) > 0 ? '需重新授权才能恢复' : '没有失效的号';
      if (expiring.length) notes[3].textContent = `${expiring.length} 个号即将到期`;

      const sorted = rows.slice().sort((x, y) => rank(x) - rank(y) || x.id - y.id);
      const seq = accSeqMap(rows);
      cardsWrap.innerHTML = sorted.map((a) => rowHtml(view(a), seq)).join('');
      refreshOpenDetail();
    }

    async function reload() {
      const data = await api.get('/admin/accounts');
      paint(data.accounts || [], data.counts);

      /* 额度与今日用量是第二次请求：上游钱包最慢 25 秒，
         先把状态、按钮放出来，别让整页等在那儿转圈。 */
      api.get('/admin/accounts?detail=1').then((d) => {
        const detail = (d && d.accounts) || [];
        if (!detail.length) return;
        let used = 0; let total = 0; let got = false;
        detail.forEach((a) => {
          detailMap.set(a.id, { today: a.today, wallet: a.wallet });
          if (a.wallet && a.wallet.ok) {
            used += Number(a.wallet.used) || 0;
            total += Number(a.wallet.total) || 0;
            got = true;
          }
        });
        /* 整排重画：折叠态与展开态的额度块结构不同，逐节点改容易漏 */
        paint(rowsCache, countsCache);

        const cells = strip.querySelectorAll('.rv-main');
        if (got && total) {
          countUp(cells[3], total, fmtPts);
          const pct = (used / total) * 100;
          strip.children[3].querySelector('[data-note="quota"]').textContent =
            `已用 ${fmtPts(used)} · ${fmtPct(pct)}`;
          strip.children[3].classList.toggle('is-alert', pct > 90);
        } else {
          cells[3].textContent = '—';
          strip.children[3].querySelector('[data-note="quota"]').textContent = '上游额度读取失败';
        }
      }).catch(() => {
        strip.children[3].querySelector('[data-note="quota"]').textContent = '上游额度读取失败';
      });
    }

    /* ---------------- 行交互：点开详情 ---------------- */
    rowsCacheRef = () => rowsCache.map((a) => view(a));
    reloadRef = reload;

    /* 卡片上的行内动作：启用 / 停用 / 切到此号 / ⋯（详情） */
    cardsWrap.addEventListener('click', async (e) => {
      const btn = e.target.closest('button[data-act]');
      if (btn && !btn.disabled) {
        const card = btn.closest('.acc-item');
        const id = card.dataset.id;
        const act = btn.dataset.act;
        if (act === 'detail') { openDetail(id); return; }
        btn.disabled = true;
        try {
          if (act === 'toggle') {
            const a = rowsCacheRef().find((x) => String(x.id) === String(id));
            const wasActive = a ? a.status === 'active' : true;
            await api.post(`/admin/accounts/${id}/${wasActive ? 'disable' : 'enable'}`);
            toast(`#${id} 已${wasActive ? '停用' : '启用'}`, 'good');
          } else if (act === 'switch') {
            await api.post(`/admin/accounts/${id}/use`, {});
            toast(`已切到 #${id}`, 'good');
          }
          await reloadRef();
        } catch (err) { toastError(err); btn.disabled = false; }
        return;
      }
      const card = e.target.closest('.acc-item');
      if (card) openDetail(card.dataset.id);
    });
    cardsWrap.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const card = e.target.closest('.acc-item');
      if (!card) return;
      e.preventDefault();
      openDetail(card.dataset.id);
    });

    /* ---------------- 加号交互 ---------------- */
    const typeSel = addPanel.querySelector('#login-type');
    const startBtn = addPanel.querySelector('#login-start');
    const step2 = addPanel.querySelector('#login-step2');
    const urlBox = addPanel.querySelector('#login-url');
    const hintEl = addPanel.querySelector('#login-hint');
    const expireEl = addPanel.querySelector('#login-expire');

    startBtn.addEventListener('click', async () => {
      startBtn.disabled = true;
      startBtn.textContent = '生成中…';
      try {
        const r = await api.post('/admin/login/start', { type: typeSel.value });
        urlBox.innerHTML = '';
        urlBox.appendChild(copyBox(r.url, '授权链接'));
        hintEl.textContent = r.hint || '';
        expireEl.textContent = r.expires_note || '';
        step2.style.display = '';
        addPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      } catch (err) {
        toastError(err);
      } finally {
        startBtn.disabled = false;
        startBtn.textContent = '重新生成链接';
      }
    });

    addPanel.querySelector('#login-cancel').addEventListener('click', () => {
      step2.style.display = 'none';
      urlBox.innerHTML = '';
      addPanel.querySelector('#login-text').value = '';
    });

    addPanel.querySelector('#login-exchange').addEventListener('click', async (e) => {
      const btn = e.target;
      const text = addPanel.querySelector('#login-text').value.trim();
      if (!text) { toast('先粘贴落地页内容', 'bad'); return; }
      btn.disabled = true;
      btn.textContent = '兑换中…';
      try {
        const r = await api.post('/admin/login/exchange', { text });
        const probe = r.probe || {};
        toast(`已加入池子 #${r.id}（${r.source}），探测${probe.ok ? '通过' : '未通过'}`, probe.ok ? 'good' : 'bad');
        step2.style.display = 'none';
        urlBox.innerHTML = '';
        addPanel.querySelector('#login-text').value = '';
        await reload();
        if (r && r.id) pollQimeiTask(r.id);
      } catch (err) {
        toastError(err);
      } finally {
        btn.disabled = false;
        btn.textContent = '兑换并加入池子';
      }
    });

    /* ---------------- 组装 ---------------- */
    const head = h(`<div class="shead">
      <span class="shead-label">账号池</span><span class="shead-rule"></span>
      <span class="shead-meta">点任意一行看详情、改备注、切号</span>
    </div>`);
    head.appendChild(probeAllBtn);
    head.appendChild(addBtn);

    root.appendChild(strip);
    root.appendChild(addPanel);
    root.appendChild(cloudPanel());
    root.appendChild(head);
    root.appendChild(probeNote);
    root.appendChild(cardsWrap);

    await reload();

    return { node: root };
  },
};
