/* 直播弹幕智能采集回复系统 · 前端逻辑 */
(function () {
  'use strict';

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));
  const ESCAPE_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const esc = (value) => String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (ch) => ESCAPE_MAP[ch]);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  const ICONS = {
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>'
  };

  const THEME_KEY = 'live-danmu-theme';
  const THEME_COLORS = { light: '#f4f2ee', dark: '#0b0b0c' };
  let themeBound = false;

  function syncTheme() {
    const theme = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
    const next = theme === 'dark' ? '白色' : '黑色';
    const label = $('#theme-label');
    const button = $('#theme-toggle');
    const meta = $('meta[name="theme-color"]');
    if (label) label.textContent = next;
    if (button) {
      const title = '切换到' + next + '主题';
      button.setAttribute('aria-label', title);
      button.setAttribute('title', title);
    }
    if (meta) meta.setAttribute('content', THEME_COLORS[theme]);
  }

  function setTheme(theme) {
    const value = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.dataset.theme = value;
    try { localStorage.setItem(THEME_KEY, value); } catch (err) {}
    syncTheme();
  }

  function bindTheme() {
    syncTheme();
    if (themeBound) return;
    const button = $('#theme-toggle');
    if (!button) return;
    button.addEventListener('click', () => {
      const current = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
      setTheme(current === 'dark' ? 'light' : 'dark');
    });
    themeBound = true;
  }

  const PAGE_META = {
    dashboard: { eyebrow: 'CONTROL ROOM', title: '控制台' },
    library: { eyebrow: 'SCRIPT LIBRARY', title: '话术库' },
    ai: { eyebrow: 'AI & HOST', title: 'AI 与主播' },
    hook: { eyebrow: 'LIVE HOOK API', title: '无人直播接口' },
    records: { eyebrow: 'REPLY LOG', title: '回复记录' }
  };

  const VIA_LABELS = { live: '直播间', sim: '示例', hook: '接口', web: '网页' };
  const SOURCE_LABELS = { ai: 'AI 生成', local: '本地规则', cache: '缓存', filter: '已过滤' };
  const COLLECTOR_LABELS = {
    idle: '未开始', connecting: '连接中', live: '采集中', reconnecting: '重连中',
    error: '连接异常', stopped: '已停止', ended: '直播结束'
  };

  const SCENARIOS = [
    {
      id: 'shopping',
      name: '带货直播 · 常见问题',
      items: [
        { user: '小鹿', content: '这个多少钱，有优惠吗' },
        { user: '阿哲', content: '什么时候发货，发什么快递' },
        { user: 'Mia', content: '这个材质怎么样，适合敏感肌吗' },
        { user: '老王', content: '今天有什么活动' },
        { user: '路人甲', content: '666' },
        { user: '晴天', content: '收到货不合适可以退吗' },
        { user: '夜猫子', content: '主播今晚上吃什么' },
        { user: '木子', content: '这个可以开发票吗' },
        { user: '小鱼', content: '关注了，主播讲得挺实在' }
      ]
    },
    {
      id: 'warmup',
      name: '开播暖场 · 互动',
      items: [
        { user: '晚风', content: '晚上好，主播好' },
        { user: '橙子', content: '来了来了，关注了' },
        { user: 'Kevin', content: '主播讲话好实在' },
        { user: '小满', content: '点赞点赞，辛苦了' },
        { user: '阿飞', content: '今天怎么这么晚开播' },
        { user: '安安', content: '在吗在吗，想问个问题' }
      ]
    },
    {
      id: 'aftersale',
      name: '售后高峰 · 问题处理',
      items: [
        { user: '栗子', content: '收到的盒子破损了，能换货吗' },
        { user: '大白', content: '想退货，怎么操作' },
        { user: '小柯', content: '退款多久到账' },
        { user: '七七', content: '质量有问题怎么办' },
        { user: '阿蒙', content: '颜色不合适，可以换吗' },
        { user: '路人乙', content: '哈哈哈' }
      ]
    }
  ];

  const FEED_EXAMPLES = [
    { user: '示例观众', content: '这个多少钱，有优惠吗' },
    { user: '示例观众', content: '什么时候发货' },
    { user: '示例观众', content: '今天有什么活动' },
    { user: '示例观众', content: '主播今晚上吃什么' }
  ];

  const state = {
    bound: false,
    page: 'dashboard',
    settings: null,
    runtime: null,
    library: null,
    records: [],
    seen: new Set(),
    lastSeq: 0,
    stats: null,
    collector: null,
    ai: null,
    selectedIntentId: null,
    libraryQuery: '',
    feedShowFiltered: true,
    simRunning: false,
    simRunId: 0,
    polling: false,
    pollTimer: null,
    connected: true,
    collectorBusy: false,
    clearKeyOnSave: false,
    hookTab: 'curl',
    modalOpen: false,
    modalCloser: null
  };

  // ------------------------------------------------------------------ //
  // 基础工具
  // ------------------------------------------------------------------ //
  function toast(message, kind) {
    const wrap = $('#toasts');
    const el = document.createElement('div');
    el.className = 'toast' + (kind === 'success' ? ' toast--success' : kind === 'error' ? ' toast--error' : '');
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(() => {
      el.style.transition = 'opacity .25s ease, transform .25s ease';
      el.style.opacity = '0';
      el.style.transform = 'translateY(-4px)';
      setTimeout(() => el.remove(), 260);
    }, 3200);
  }

  function setHTMLIfChanged(el, html) {
    if (!el) return;
    if (el.dataset.lastHtml !== html) {
      el.innerHTML = html;
      el.dataset.lastHtml = html;
    }
  }

  function splitList(value) {
    const seen = new Set();
    return String(value || '')
      .split(/[,，、\n\r]+/)
      .map((item) => item.trim())
      .filter((item) => {
        if (!item || seen.has(item)) return false;
        seen.add(item);
        return true;
      });
  }

  function firstChar(name) {
    const chars = Array.from(String(name || '观'));
    return chars[0] || '观';
  }

  function timeOnly(timeText) {
    return String(timeText || '').slice(11, 19);
  }

  async function copyText(text) {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (err) { /* 继续走兼容方案 */ }
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand('copy');
      area.remove();
      return ok;
    } catch (err) {
      return false;
    }
  }

  async function api(path, options) {
    const opts = options || {};
    const init = { method: opts.method || 'GET', headers: {} };
    if (opts.method && opts.method !== 'GET') init.headers['Content-Type'] = 'application/json';
    if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
    let response;
    try {
      response = await fetch(path, init);
    } catch (err) {
      throw new Error('本地服务没有响应，请确认程序还在运行');
    }
    let payload;
    try {
      payload = await response.json();
    } catch (err) {
      throw new Error('服务返回了无法解析的内容（' + response.status + '）');
    }
    if (!payload || !payload.ok) {
      throw new Error((payload && payload.error) || ('请求失败（' + response.status + '）'));
    }
    return payload;
  }

  // ------------------------------------------------------------------ //
  // 弹窗
  // ------------------------------------------------------------------ //
  function openModal(options) {
    const opts = options || {};
    return new Promise((resolve) => {
      const root = $('#modal-root');
      if (state.modalOpen && state.modalCloser) {
        const prev = state.modalCloser;
        state.modalCloser = null;
        prev(null);
      }
      state.modalOpen = true;
      const submitButton = opts.onSubmit
        ? '<button type="submit" class="btn ' + (opts.danger ? 'btn--danger-solid' : 'btn--accent') + '" id="modal-submit">' + esc(opts.submitText || '保存') + '</button>'
        : '';
      root.innerHTML =
        '<div class="modal-backdrop" data-modal-close></div>' +
        '<form class="modal-card" id="modal-form" novalidate>' +
          '<div class="modal-head">' +
            '<div>' +
              (opts.eyebrow ? '<span class="eyebrow">' + esc(opts.eyebrow) + '</span>' : '') +
              '<h3>' + esc(opts.title || '') + '</h3>' +
              (opts.sub ? '<p class="modal-sub">' + opts.sub + '</p>' : '') +
            '</div>' +
            '<button type="button" class="close-btn" data-modal-close aria-label="关闭">' + ICONS.close + '</button>' +
          '</div>' +
          (opts.body || '') +
          '<p class="form-error" id="modal-error" hidden></p>' +
          '<div class="modal-foot">' +
            '<button type="button" class="btn btn--ghost" data-modal-close>' + esc(opts.cancelText || '取消') + '</button>' +
            submitButton +
          '</div>' +
        '</form>';
      root.hidden = false;
      requestAnimationFrame(() => root.classList.add('is-open'));

      const finish = (value) => {
        if (!state.modalOpen) return;
        state.modalOpen = false;
        state.modalCloser = null;
        root.classList.remove('is-open');
        setTimeout(() => {
          if (!state.modalOpen) {
            root.hidden = true;
            root.innerHTML = '';
          }
        }, 190);
        resolve(value);
      };
      state.modalCloser = finish;

      $$('[data-modal-close]', root).forEach((el) => {
        el.addEventListener('click', (event) => {
          event.preventDefault();
          finish(null);
        });
      });

      const form = $('#modal-form', root);
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!opts.onSubmit) {
          finish(true);
          return;
        }
        const errorBox = $('#modal-error', root);
        const button = $('#modal-submit', root);
        errorBox.hidden = true;
        button.classList.add('is-busy');
        button.disabled = true;
        try {
          const result = await opts.onSubmit(new FormData(form), form);
          button.classList.remove('is-busy');
          button.disabled = false;
          finish(result === undefined ? true : result);
        } catch (err) {
          button.classList.remove('is-busy');
          button.disabled = false;
          errorBox.textContent = err.message || '操作失败，请重试';
          errorBox.hidden = false;
        }
      });

      const firstField = form.querySelector('input:not([type=hidden]):not([type=checkbox]):not([type=radio]), textarea, select');
      if (firstField) {
        setTimeout(() => {
          try { firstField.focus(); } catch (err) { /* 忽略 */ }
        }, 70);
      }
    });
  }

  async function confirmDialog(options) {
    const opts = options || {};
    const result = await openModal({
      eyebrow: 'CONFIRM',
      title: opts.title || '请确认',
      body: '<p class="modal-sub" style="margin:0 0 4px">' + (opts.message || '') + '</p>',
      submitText: opts.confirmText || '确定',
      cancelText: opts.cancelText || '取消',
      danger: !!opts.danger,
      onSubmit: async () => true
    });
    return result === true;
  }

  // ------------------------------------------------------------------ //
  // 数据状态
  // ------------------------------------------------------------------ //
  function applyServerState(res) {
    if (!res) return;
    if (res.stats) state.stats = res.stats;
    if (res.collector) state.collector = res.collector;
    if (res.ai) state.ai = res.ai;
  }

  function replaceRecords(res) {
    const records = res.data || [];
    state.records = records.slice();
    state.seen = new Set(records.map((r) => r.seq));
    state.lastSeq = records.reduce((max, r) => Math.max(max, r.seq || 0), 0);
    applyServerState(res);
  }

  function trimRecords() {
    if (state.records.length > 600) {
      const dropped = state.records.splice(600);
      dropped.forEach((r) => state.seen.delete(r.seq));
    }
  }

  function addLocalRecord(record) {
    if (!record || state.seen.has(record.seq)) return false;
    state.seen.add(record.seq);
    state.records.unshift(record);
    trimRecords();
    return true;
  }

  function ingestPollRecords(list) {
    const fresh = [];
    for (const record of list) {
      if (!record || state.seen.has(record.seq)) continue;
      state.seen.add(record.seq);
      state.records.unshift(record);
      fresh.push(record);
    }
    trimRecords();
    return fresh;
  }

  async function pollOnce() {
    if (state.polling) return;
    state.polling = true;
    try {
      const res = await api('/api/records?since_seq=' + state.lastSeq + '&limit=200');
      const list = res.data || [];
      const fresh = ingestPollRecords(list);
      for (const record of list) {
        if ((record.seq || 0) > state.lastSeq) state.lastSeq = record.seq;
      }
      applyServerState(res);
      if (!state.connected) state.connected = true;
      updateStatusUI();
      if (state.page === 'dashboard') {
        updateDashboardDynamic();
        if (fresh.length) renderFeed(new Set(fresh.map((r) => r.seq)));
        else if (!state.records.length) renderFeed();
      }
    } catch (err) {
      if (state.connected) {
        state.connected = false;
        updateStatusUI();
      }
    } finally {
      state.polling = false;
    }
  }

  async function refreshRecords() {
    try {
      const res = await api('/api/records?limit=500');
      replaceRecords(res);
      updateStatusUI();
      if (state.page === 'records') renderRecords();
      if (state.page === 'dashboard') {
        renderFeed();
        renderStats();
        renderIntentBars();
      }
      return true;
    } catch (err) {
      toast(err.message, 'error');
      return false;
    }
  }

  // ------------------------------------------------------------------ //
  // 状态展示
  // ------------------------------------------------------------------ //
  function updateStatusUI() {
    const ai = state.ai || {};
    const pill = $('#ai-pill');
    let dotClass = 'dot';
    let text = '正在读取状态…';
    let title = '';
    if (!state.connected) {
      dotClass = 'dot dot--red';
      text = '本地服务未连接，正在重试…';
    } else if (ai.last_ai_error) {
      dotClass = 'dot dot--amber';
      text = 'AI 调用异常 · 已自动降级';
      title = ai.last_ai_error;
    } else if (ai.mode === 'ai') {
      dotClass = 'dot dot--green';
      text = 'AI 已启用 · ' + (ai.model || '模型');
      title = ai.base_url || '';
    } else if (ai.configured && ai.enabled === false) {
      dotClass = 'dot dot--amber';
      text = 'AI 已关闭 · 本地规则';
      title = '在「AI 与主播」里重新启用 AI 回复';
    } else if (ai.mode === 'local') {
      dotClass = 'dot dot--amber';
      text = '本地规则模式 · 未配置 Key';
      title = '在「AI 与主播」里填写 API Key 后启用 AI 回复';
    }
    if (pill) {
      setHTMLIfChanged(pill, '<span class="' + dotClass + '"></span><span>' + esc(text) + '</span>');
      pill.className = 'status-pill' + (dotClass.indexOf('green') >= 0 ? ' status-pill--live' : '');
      pill.title = title;
    }

    const sideAI = $('#side-ai');
    if (sideAI) {
      const sideText = ai.mode === 'ai' ? 'AI 模型' : (ai.mode === 'local' ? '本地规则' : '读取中…');
      const sideDot = ai.mode === 'ai' ? (ai.last_ai_error ? 'dot dot--amber' : 'dot dot--green') : 'dot dot--amber';
      setHTMLIfChanged(sideAI, '<span class="' + sideDot + '"></span><span>' + esc(sideText) + '</span>');
      sideAI.title = ai.mode === 'ai' ? (ai.model || '') : '';
    }

    const banner = $('#ai-error-banner');
    if (banner) {
      if (state.connected && ai.last_ai_error) {
        banner.hidden = false;
        banner.textContent = '最近一次 AI 调用没有成功：' + ai.last_ai_error + '。系统已经自动改用本地规则回复，问题解决后会自动回到 AI。';
      } else {
        banner.hidden = true;
      }
    }
    updateCollectorUI();
    renderSetupList();
  }

  function updateCollectorUI() {
    const collector = state.collector || { state: 'idle', message: '', running: false };
    const chip = $('#collector-chip');
    if (chip) {
      chip.textContent = COLLECTOR_LABELS[collector.state] || '未开始';
      chip.className = 'state-chip' + (
        collector.state === 'live' ? ' is-live' :
        collector.state === 'error' ? ' is-error' :
        (collector.state === 'connecting' || collector.state === 'reconnecting') ? ' is-warn' : ''
      );
    }
    const button = $('#btn-collector');
    if (button && !state.collectorBusy) {
      if (collector.running) {
        button.textContent = '停止采集';
        button.className = 'btn btn--ghost btn--danger';
      } else {
        button.textContent = '开始采集';
        button.className = 'btn btn--accent';
      }
    }
    const hint = $('#collector-hint');
    if (hint) {
      if (collector.running) {
        hint.textContent = (collector.message || '正在采集弹幕…') + (collector.room_id ? ' · 房间号 ' + collector.room_id : '');
        hint.style.color = collector.state === 'error' ? 'var(--red)' : '';
      } else if (collector.state === 'ended') {
        hint.textContent = '直播已结束，弹幕采集已停止。';
        hint.style.color = '';
      } else if (collector.state === 'stopped') {
        hint.textContent = '采集已停止，需要时重新点击「开始采集」。';
        hint.style.color = '';
      } else {
        hint.textContent = '支持 https://live.douyin.com/xxx 或纯数字房间号，请填写正在直播的直播间。';
        hint.style.color = '';
      }
    }
    const side = $('#side-collector');
    if (side) {
      const dotClass = collector.running
        ? (collector.state === 'live' ? 'dot dot--live' : 'dot dot--amber')
        : (collector.state === 'error' ? 'dot dot--red' : 'dot');
      const label = COLLECTOR_LABELS[collector.state] || '未开始';
      setHTMLIfChanged(side, '<span class="' + dotClass + '"></span><span>' + esc(label) + '</span>');
    }
  }

  function libraryCounts() {
    const library = state.library || { intents: [] };
    let scripts = 0;
    let enabled = 0;
    library.intents.forEach((intent) => {
      scripts += intent.scripts.length;
      enabled += intent.scripts.filter((s) => s.enabled).length;
    });
    return { intents: library.intents.length, scripts, enabled };
  }

  function renderSetupList() {
    const el = $('#setup-list');
    if (!el) return;
    if (!state.settings || !state.library) {
      el.innerHTML = '<li><span>正在读取配置</span><b>…</b></li>';
      return;
    }
    const ai = state.ai || {};
    const counts = libraryCounts();
    const settings = state.settings;
    const modeText = ai.mode === 'ai'
      ? 'AI 模型 · ' + esc(ai.model || '已配置')
      : (ai.configured && ai.enabled === false ? '本地规则（AI 已关闭）' : '本地关键词规则');
    const hookText = settings.hook.enabled
      ? (settings.hook.token ? '已开启 · 令牌校验' : '已开启 · 未设令牌')
      : '未开启';
    el.innerHTML =
      '<li><span>回复引擎</span><b>' + modeText + '</b></li>' +
      '<li><span>话术库</span><b>' + counts.intents + ' 个意图 · ' + counts.enabled + ' 条可用话术</b></li>' +
      '<li><span>兜底回复</span><b>' + esc(settings.reply.fallback) + '</b></li>' +
      '<li><span>无人直播接口</span><b>' + hookText + '</b></li>';
  }

  function updateDashboardDynamic() {
    renderStats();
    renderIntentBars();
    renderSetupList();
    updateCollectorUI();
  }

  function renderStats() {
    const stats = state.stats || {};
    const setText = (selector, value) => {
      const el = $(selector);
      if (el) el.textContent = value;
    };
    setText('#stat-today', stats.today || 0);
    setText('#stat-today-meta', '累计处理 ' + (stats.total || 0) + ' 条' + (stats.filtered ? ' · 已过滤 ' + stats.filtered + ' 条' : ''));
    setText('#stat-matched', stats.matched || 0);
    setText('#stat-matched-meta', '今日命中 ' + (stats.today_matched || 0) + ' 条');
    setText('#stat-fallback', stats.fallback || 0);
    setText('#stat-fallback-meta', stats.ai_errors ? '其中 AI 异常降级 ' + stats.ai_errors + ' 次' : '话术库未命中时使用');
    setText('#stat-latency', stats.avg_latency_ms || 0);
    setText('#stat-latency-meta', 'AI 调用 ' + (stats.ai_calls || 0) + ' 次 · 缓存 ' + (stats.cache_hits || 0) + ' 次');
  }

  function renderIntentBars() {
    const el = $('#intent-bars');
    if (!el) return;
    const intents = (state.stats && state.stats.intents) || [];
    if (!intents.length) {
      el.innerHTML = '<div class="empty-note">还没有数据。播放几条示例弹幕，或者接入直播间试试。</div>';
      return;
    }
    const top = intents.slice(0, 6);
    const max = Math.max.apply(null, top.map((item) => item.count).concat([1]));
    el.innerHTML = top.map((item) =>
      '<div class="bar-row">' +
        '<div class="bar-row__head"><span>' + esc(item.name) + '</span><b>' + item.count + '</b></div>' +
        '<div class="bar"><div class="bar__fill" style="width:' + Math.max(6, Math.round(item.count / max * 100)) + '%"></div></div>' +
      '</div>'
    ).join('');
  }

  // ------------------------------------------------------------------ //
  // 控制台：弹幕流
  // ------------------------------------------------------------------ //
  function feedItemHTML(record, isFresh) {
    const freshClass = isFresh ? ' is-fresh' : '';
    const viaLabel = VIA_LABELS[record.via] || '网页';
    const meta =
      '<div class="feed-item__meta">' +
        '<span class="avatar">' + esc(firstChar(record.user)) + '</span>' +
        '<span class="feed-user">' + esc(record.user || '观众') + '</span>' +
        '<span class="via-badge">' + esc(viaLabel) + '</span>' +
        '<time>' + esc(timeOnly(record.time)) + '</time>' +
      '</div>';
    if (record.filtered) {
      return (
        '<article class="feed-item is-filtered' + freshClass + '">' +
          meta +
          '<p class="feed-text" style="font-size:12.5px;color:var(--muted)">' + esc(record.content) + '</p>' +
          '<p class="filtered-note" style="margin-left:0">已跳过：' + esc(record.filter_reason || '命中过滤规则') + '</p>' +
        '</article>'
      );
    }
    const tags = [];
    tags.push('<span class="chip chip--intent">' + esc(record.intent || '未匹配') + '</span>');
    tags.push('<span class="chip">' + esc(SOURCE_LABELS[record.source] || record.source || '') + '</span>');
    if (record.fallback) tags.push('<span class="chip chip--warn">话术库未命中 · 兜底</span>');
    if (record.matched && record.confidence > 0) tags.push('<span class="chip chip--ghost">置信度 ' + Math.round(record.confidence * 100) + '%</span>');
    if (record.ai_error) tags.push('<span class="chip chip--danger" title="' + esc(record.ai_error) + '">AI 异常，已降级</span>');
    tags.push('<span class="chip chip--ghost">' + (record.latency_ms || 0) + ' ms</span>');
    return (
      '<article class="feed-item' + freshClass + '">' +
        meta +
        '<p class="feed-text">' + esc(record.content) + '</p>' +
        '<div class="reply' + (record.fallback ? ' reply--fallback' : '') + '">' +
          '<div class="reply__label">' + (record.fallback ? '兜底回复' : '智能回复') + '</div>' +
          '<p class="reply__text">' + esc(record.reply || '') + '</p>' +
          '<div class="feed-tags">' + tags.join('') + '</div>' +
        '</div>' +
      '</article>'
    );
  }

  function emptyFeedHTML(message, withExamples) {
    const chips = withExamples
      ? '<div class="example-chips">' + FEED_EXAMPLES.map((item) =>
          '<button type="button" class="example-chip" data-sample-user="' + esc(item.user) + '" data-sample-content="' + esc(item.content) + '">' + esc(item.content) + '</button>'
        ).join('') + '</div>'
      : '';
    return (
      '<div class="feed-empty">' +
        '<div class="feed-empty__mark">“</div>' +
        '<h4>' + (withExamples ? '还没有弹幕进来' : '暂时没有可显示的弹幕') + '</h4>' +
        '<p>' + esc(message) + '</p>' +
        chips +
      '</div>'
    );
  }

  function renderFeed(freshSeqs) {
    const feed = $('#feed');
    if (!feed) return;
    const fresh = freshSeqs || new Set();
    const all = state.records;
    const visible = all.filter((r) => state.feedShowFiltered || !r.filtered).slice(0, 80);
    if (!visible.length) {
      if (all.length && !state.feedShowFiltered) {
        feed.innerHTML = emptyFeedHTML('刚才的弹幕都命中了过滤规则，打开右上角的“显示已过滤”可以查看。', false);
      } else {
        feed.innerHTML = emptyFeedHTML('点一条示例直接发送，或者在上方播放整套示例弹幕。', true);
      }
      return;
    }
    const atTop = feed.scrollTop < 40;
    feed.innerHTML = visible.map((record) => feedItemHTML(record, fresh.has(record.seq))).join('');
    if (atTop || (fresh && fresh.size)) feed.scrollTop = 0;
  }

  // ------------------------------------------------------------------ //
  // 控制台行为
  // ------------------------------------------------------------------ //
  function updateSimButton() {
    const button = $('#btn-sim-play');
    const select = $('#sim-scenario');
    if (button) {
      button.textContent = state.simRunning ? '停止演示' : '播放示例';
      button.classList.toggle('btn--danger', state.simRunning);
    }
    if (select) select.disabled = state.simRunning;
  }

  function ensureSimScenarioOptions() {
    const select = $('#sim-scenario');
    if (!select) return;
    if (!select.options.length) {
      select.innerHTML = SCENARIOS.map((item) => '<option value="' + esc(item.id) + '">' + esc(item.name) + '</option>').join('');
    }
    updateSimButton();
  }

  function stopSimulation() {
    state.simRunning = false;
    state.simRunId += 1;
    updateSimButton();
  }

  async function startSimulation() {
    if (state.simRunning) {
      stopSimulation();
      return;
    }
    const select = $('#sim-scenario');
    const scenario = SCENARIOS.find((item) => item.id === (select ? select.value : '')) || SCENARIOS[0];
    state.simRunning = true;
    state.simRunId += 1;
    const runId = state.simRunId;
    updateSimButton();
    for (const item of scenario.items) {
      if (!state.simRunning || state.simRunId !== runId) break;
      try {
        const res = await api('/api/simulate/message', { method: 'POST', body: { user: item.user, content: item.content } });
        const record = res.data;
        addLocalRecord(record);
        pollOnce();
        if (state.page === 'dashboard') renderFeed(new Set([record.seq]));
      } catch (err) {
        toast(err.message, 'error');
        break;
      }
      if (!state.simRunning || state.simRunId !== runId) break;
      await sleep(1050);
    }
    if (state.simRunId === runId) {
      state.simRunning = false;
      updateSimButton();
    }
  }

  async function sendSimMessage(user, content, options) {
    const opts = options || {};
    const button = opts.button || null;
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    try {
      const res = await api('/api/simulate/message', {
        method: 'POST',
        body: { user: user || '观众', content: content, force: !!opts.force }
      });
      const record = res.data;
      addLocalRecord(record);
      pollOnce();
      if (state.page === 'dashboard') renderFeed(new Set([record.seq]));
      return record;
    } catch (err) {
      toast(err.message, 'error');
      return null;
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
    }
  }

  async function toggleCollector() {
    if (state.collectorBusy) return;
    const running = !!(state.collector && state.collector.running);
    const button = $('#btn-collector');
    state.collectorBusy = true;
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    try {
      if (running) {
        const res = await api('/api/collector/stop', { method: 'POST' });
        state.collector = res.data;
        updateStatusUI();
        toast('已停止采集');
      } else {
        const room = ($('#room-input') ? $('#room-input').value : '').trim();
        if (!room) {
          toast('请先填写直播间地址或房间号', 'error');
          if ($('#room-input')) $('#room-input').focus();
          return;
        }
        const res = await api('/api/collector/start', { method: 'POST', body: { room: room } });
        state.collector = res.data;
        if (state.settings) state.settings.collector.room = room;
        updateStatusUI();
        toast('正在连接直播间…', 'success');
      }
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      state.collectorBusy = false;
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
      updateCollectorUI();
      pollOnce();
    }
  }

  // ------------------------------------------------------------------ //
  // 话术库
  // ------------------------------------------------------------------ //
  function findIntent(intentId) {
    const library = state.library || { intents: [] };
    return library.intents.find((intent) => intent.id === intentId) || null;
  }

  function findScript(scriptId) {
    const library = state.library || { intents: [] };
    for (const intent of library.intents) {
      const script = intent.scripts.find((item) => item.id === scriptId);
      if (script) return { intent, script };
    }
    return null;
  }

  function setLibraryQuery(value) {
    state.libraryQuery = value || '';
    const input = $('#library-search');
    if (input && input.value !== state.libraryQuery) input.value = state.libraryQuery;
  }

  function clearLibrarySearch() {
    setLibraryQuery('');
  }

  function filteredLibrary() {
    const q = state.libraryQuery.trim().toLowerCase();
    const library = state.library || { intents: [] };
    const items = [];
    for (const intent of library.intents) {
      const haystack = [intent.name, intent.description || ''].concat(intent.keywords || []).join(' ').toLowerCase();
      const intentMatches = !q || haystack.indexOf(q) >= 0;
      let scripts = intent.scripts;
      if (q && !intentMatches) {
        scripts = scripts.filter((script) => {
          const text = (script.content + ' ' + (script.note || '')).toLowerCase();
          return text.indexOf(q) >= 0;
        });
      }
      if (!q || intentMatches || scripts.length) {
        items.push({ intent, scripts });
      }
    }
    return items;
  }

  function updateAfterLibraryChange() {
    renderSetupList();
    if (state.page === 'dashboard') {
      renderStats();
      renderIntentBars();
    }
  }

  function renderLibrary() {
    if (!state.library) return;
    const items = filteredLibrary();
    const listEl = $('#intent-list');
    const detailEl = $('#intent-detail');
    const scriptEl = $('#script-list');
    const all = state.library.intents;
    const totalScripts = all.reduce((sum, intent) => sum + intent.scripts.length, 0);
    setText('#intent-count', state.libraryQuery.trim() ? items.length + ' / ' + all.length + ' 个意图' : all.length + ' 个意图 · ' + totalScripts + ' 条话术');

    if (!items.length) {
      if (!all.length) {
        listEl.innerHTML = '<div class="empty-note">还没有意图</div>';
        detailEl.innerHTML =
          '<div class="empty-state">' +
            '<div class="empty-state__mark">' + ICONS.plus + '</div>' +
            '<h4>先建一个意图</h4>' +
            '<p>比如“价格咨询”，再把对应的回复话术放进去。AI 会根据意图选择话术。</p>' +
            '<button class="btn btn--accent btn--sm" type="button" data-action="new-intent">＋ 新增意图</button>' +
          '</div>';
      } else {
        listEl.innerHTML = '<div class="empty-note">没有匹配的意图</div>';
        detailEl.innerHTML =
          '<div class="empty-state">' +
            '<div class="empty-state__mark">?</div>' +
            '<h4>没有找到匹配的内容</h4>' +
            '<p>换个关键词，或者清空搜索重新看看整个话术库。</p>' +
            '<button class="btn btn--ghost btn--sm" type="button" data-action="clear-query">清空搜索</button>' +
          '</div>';
      }
      scriptEl.innerHTML = '';
      return;
    }

    if (!state.selectedIntentId || !items.some((item) => item.intent.id === state.selectedIntentId)) {
      state.selectedIntentId = items[0].intent.id;
    }
    const selected = items.find((item) => item.intent.id === state.selectedIntentId) || items[0];

    listEl.innerHTML = items.map(({ intent }) => {
      const keywords = (intent.keywords || []).slice(0, 4).map((kw) => '<span>' + esc(kw) + '</span>').join('');
      return (
        '<button type="button" class="intent-item' + (intent.id === selected.intent.id ? ' is-active' : '') + '" data-intent-id="' + esc(intent.id) + '">' +
          '<div class="intent-item__top"><b>' + esc(intent.name) + '</b><span class="intent-item__count">' + intent.scripts.length + '</span></div>' +
          '<p>' + esc(intent.description || '未填写说明') + '</p>' +
          '<div class="intent-item__keywords">' + keywords + '</div>' +
        '</button>'
      );
    }).join('');

    const intent = selected.intent;
    const keywords = (intent.keywords || []).map((kw) => '<span class="chip">' + esc(kw) + '</span>').join('');
    const queryNote = state.libraryQuery.trim() && selected.scripts.length !== intent.scripts.length
      ? ' · 搜索匹配 ' + selected.scripts.length + ' 条'
      : '';
    detailEl.innerHTML =
      '<div class="intent-detail__top">' +
        '<div>' +
          '<h3>' + esc(intent.name) + ' <span class="chip chip--ghost">' + intent.scripts.length + ' 条话术' + queryNote + '</span></h3>' +
          '<p class="intent-detail__desc">' + esc(intent.description || '还没有填写说明，点右侧的编辑按钮补一句，AI 判断意图会更准。') + '</p>' +
          '<div class="intent-detail__keywords">' + (keywords || '<span class="count">还没有配置关键词</span>') + '</div>' +
        '</div>' +
        '<div class="intent-detail__actions">' +
          '<button class="btn btn--accent btn--sm" type="button" data-action="new-script">＋ 新增话术</button>' +
          '<button class="icon-btn" type="button" data-action="edit-intent" title="编辑意图">' + ICONS.edit + '</button>' +
          '<button class="icon-btn icon-btn--danger" type="button" data-action="delete-intent" title="删除意图">' + ICONS.trash + '</button>' +
        '</div>' +
      '</div>';

    if (!selected.scripts.length) {
      scriptEl.innerHTML =
        '<div class="empty-state">' +
          '<div class="empty-state__mark">' + ICONS.plus + '</div>' +
          '<h4>' + (state.libraryQuery.trim() && intent.scripts.length ? '当前搜索下没有匹配的话术' : '这个意图下还没有话术') + '</h4>' +
          '<p>' + (state.libraryQuery.trim() && intent.scripts.length ? '清空搜索，或者换个关键词再找找。' : '写下观众问这类问题时，主播可以怎么回。') + '</p>' +
          '<button class="btn btn--accent btn--sm" type="button" data-action="' + (state.libraryQuery.trim() && intent.scripts.length ? 'clear-query' : 'new-script') + '">' + (state.libraryQuery.trim() && intent.scripts.length ? '清空搜索' : '＋ 新增话术') + '</button>' +
        '</div>';
      return;
    }

    scriptEl.innerHTML = selected.scripts.map((script) =>
      '<article class="script-card' + (script.enabled ? '' : ' is-disabled') + '">' +
        '<div class="script-card__body">' +
          '<p class="script-content">' + esc(script.content) + '</p>' +
          '<div class="script-card__meta">' +
            '<span class="chip">' + esc(script.note || '未备注') + '</span>' +
            '<span class="chip ' + (script.enabled ? 'chip--intent' : 'chip--ghost') + '">' + (script.enabled ? '已启用' : '已停用') + '</span>' +
          '</div>' +
        '</div>' +
        '<div class="script-card__actions">' +
          '<label class="switch-label" title="启用 / 停用">' +
            '<input type="checkbox" data-action="toggle-script" data-script-id="' + esc(script.id) + '"' + (script.enabled ? ' checked' : '') + '>' +
            '<span class="switch"></span>' +
          '</label>' +
          '<button class="icon-btn" type="button" data-action="edit-script" data-script-id="' + esc(script.id) + '" title="编辑">' + ICONS.edit + '</button>' +
          '<button class="icon-btn icon-btn--danger" type="button" data-action="delete-script" data-script-id="' + esc(script.id) + '" title="删除">' + ICONS.trash + '</button>' +
        '</div>' +
      '</article>'
    ).join('');
  }

  function setText(selector, value) {
    const el = $(selector);
    if (el) el.textContent = String(value);
  }

  function openIntentModal(intent) {
    const isEdit = !!intent;
    openModal({
      eyebrow: isEdit ? 'EDIT INTENT' : 'NEW INTENT',
      title: isEdit ? '编辑意图' : '新增意图',
      sub: '意图名称会出现在 AI 的判断结果和回复记录里；关键词用于没有 AI 接口时的本地规则匹配。',
      body:
        '<div class="field"><label for="mi-name">意图名称</label><input class="input" id="mi-name" name="name" maxlength="40" placeholder="例如：价格咨询" value="' + esc(intent ? intent.name : '') + '"></div>' +
        '<div class="field"><label for="mi-desc">意图说明</label><textarea class="input" id="mi-desc" name="description" rows="2" maxlength="200" placeholder="观众在问什么，AI 什么时候该选这个意图">' + esc(intent ? intent.description || '' : '') + '</textarea></div>' +
        '<div class="field"><label for="mi-kw">关键词</label><input class="input" id="mi-kw" name="keywords" placeholder="用逗号分隔，例如：多少钱，价格，优惠" value="' + esc(intent ? (intent.keywords || []).join('，') : '') + '">' +
        '<p class="hint" style="margin-top:0">观众弹幕包含任意一个关键词时，会进入这个意图。</p></div>',
      submitText: isEdit ? '保存修改' : '创建意图',
      onSubmit: async (formData) => {
        const payload = {
          name: String(formData.get('name') || '').trim(),
          description: String(formData.get('description') || '').trim(),
          keywords: splitList(formData.get('keywords'))
        };
        if (!payload.name) throw new Error('请填写意图名称');
        const res = isEdit
          ? await api('/api/library/intents/' + encodeURIComponent(intent.id), { method: 'PUT', body: payload })
          : await api('/api/library/intents', { method: 'POST', body: payload });
        state.library = res.data;
        clearLibrarySearch();
        if (isEdit) {
          state.selectedIntentId = intent.id;
        } else {
          const created = state.library.intents.find((item) => item.name === payload.name);
          if (created) state.selectedIntentId = created.id;
        }
        renderLibrary();
        updateAfterLibraryChange();
        toast(isEdit ? '意图已更新' : '意图已创建', 'success');
        return true;
      }
    });
  }

  function openScriptModal(intentId, script) {
    const isEdit = !!script;
    const target = isEdit ? findScript(script.id) : null;
    const currentIntentId = target ? target.intent.id : intentId;
    const library = state.library || { intents: [] };
    if (!library.intents.length) {
      toast('请先创建一个意图', 'error');
      return;
    }
    const options = library.intents.map((intent) =>
      '<option value="' + esc(intent.id) + '"' + (intent.id === currentIntentId ? ' selected' : '') + '>' + esc(intent.name) + '</option>'
    ).join('');
    openModal({
      eyebrow: isEdit ? 'EDIT SCRIPT' : 'NEW SCRIPT',
      title: isEdit ? '编辑话术' : '新增话术',
      sub: '写下可以直接说出口的话。AI 会在这条话术的基础上改写，不会编造话术里没有的价格或承诺。',
      body:
        '<div class="field"><label for="ms-intent">所属意图</label><select class="input" id="ms-intent" name="intent_id">' + options + '</select></div>' +
        '<div class="field"><label for="ms-content">话术内容</label><textarea class="input" id="ms-content" name="content" rows="4" maxlength="2000" placeholder="例如：今天直播间下单有专属价，具体到手价可以点下方小黄车查看。">' + esc(script ? script.content : '') + '</textarea></div>' +
        '<div class="field"><label for="ms-note">备注（可选）</label><input class="input" id="ms-note" name="note" maxlength="60" placeholder="例如：标准版 / 引导下单" value="' + esc(script ? script.note || '' : '') + '"></div>',
      submitText: isEdit ? '保存修改' : '添加话术',
      onSubmit: async (formData) => {
        const content = String(formData.get('content') || '').trim();
        const note = String(formData.get('note') || '').trim();
        const intent = String(formData.get('intent_id') || '');
        if (!content) throw new Error('请填写话术内容');
        if (!intent) throw new Error('请选择所属意图');
        const res = isEdit
          ? await api('/api/library/scripts/' + encodeURIComponent(script.id), { method: 'PUT', body: { intent_id: intent, content: content, note: note } })
          : await api('/api/library/intents/' + encodeURIComponent(intent) + '/scripts', { method: 'POST', body: { content: content, note: note } });
        state.library = res.data;
        state.selectedIntentId = intent;
        clearLibrarySearch();
        renderLibrary();
        updateAfterLibraryChange();
        toast(isEdit ? '话术已更新' : '话术已添加', 'success');
        return true;
      }
    });
  }

  async function deleteIntent(intentId) {
    const intent = findIntent(intentId);
    if (!intent) return;
    const ok = await confirmDialog({
      title: '删除意图',
      message: '删除意图「' + esc(intent.name) + '」以及下面的 ' + intent.scripts.length + ' 条话术？删除后无法恢复。',
      confirmText: '删除',
      danger: true
    });
    if (!ok) return;
    try {
      const res = await api('/api/library/intents/' + encodeURIComponent(intentId), { method: 'DELETE' });
      state.library = res.data;
      if (state.selectedIntentId === intentId) {
        state.selectedIntentId = state.library.intents.length ? state.library.intents[0].id : null;
      }
      renderLibrary();
      updateAfterLibraryChange();
      toast('意图已删除', 'success');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function deleteScript(scriptId) {
    const found = findScript(scriptId);
    if (!found) return;
    const ok = await confirmDialog({
      title: '删除话术',
      message: '删除这条话术？<br><span style="color:var(--muted)">' + esc(found.script.content.slice(0, 80)) + (found.script.content.length > 80 ? '…' : '') + '</span>',
      confirmText: '删除',
      danger: true
    });
    if (!ok) return;
    try {
      const res = await api('/api/library/scripts/' + encodeURIComponent(scriptId), { method: 'DELETE' });
      state.library = res.data;
      renderLibrary();
      updateAfterLibraryChange();
      toast('话术已删除', 'success');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function toggleScript(scriptId, enabled) {
    try {
      const res = await api('/api/library/scripts/' + encodeURIComponent(scriptId), { method: 'PUT', body: { enabled: enabled } });
      state.library = res.data;
      renderLibrary();
      updateAfterLibraryChange();
      toast(enabled ? '话术已启用' : '话术已停用', 'success');
    } catch (err) {
      toast(err.message, 'error');
      renderLibrary();
    }
  }

  function handleLibraryClick(event) {
    const target = event.target.closest('[data-action], [data-intent-id]');
    if (!target) return;
    if (target.classList.contains('intent-item')) {
      state.selectedIntentId = target.dataset.intentId;
      renderLibrary();
      return;
    }
    const action = target.dataset.action;
    switch (action) {
      case 'new-intent':
        openIntentModal(null);
        break;
      case 'edit-intent':
        openIntentModal(findIntent(state.selectedIntentId));
        break;
      case 'delete-intent':
        deleteIntent(state.selectedIntentId);
        break;
      case 'new-script':
        openScriptModal(state.selectedIntentId, null);
        break;
      case 'edit-script':
        openScriptModal(state.selectedIntentId, findScript(target.dataset.scriptId) ? findScript(target.dataset.scriptId).script : null);
        break;
      case 'delete-script':
        deleteScript(target.dataset.scriptId);
        break;
      case 'clear-query':
        clearLibrarySearch();
        renderLibrary();
        break;
      default:
        break;
    }
  }

  async function handleLibraryFile(event) {
    const input = event.target;
    const file = input.files && input.files[0];
    input.value = '';
    if (!file) return;
    let raw;
    try {
      raw = JSON.parse(await file.text());
    } catch (err) {
      toast('这个文件不是有效的 JSON 文件', 'error');
      return;
    }
    const list = Array.isArray(raw) ? raw : (raw && Array.isArray(raw.intents) ? raw.intents : null);
    if (!list) {
      toast('文件里没有找到 intents 话术列表', 'error');
      return;
    }
    let intentCount = 0;
    let scriptCount = 0;
    list.forEach((item) => {
      if (item && typeof item === 'object') {
        intentCount += 1;
        scriptCount += Array.isArray(item.scripts) ? item.scripts.length : 0;
      }
    });
    const result = await openModal({
      eyebrow: 'IMPORT LIBRARY',
      title: '导入话术库',
      sub: '导入前请确认文件内容。合并会保留现有话术库；替换会清空当前所有意图和话术。',
      body:
        '<div class="modal-file">' + ICONS.plus + '<div><b>' + esc(file.name) + '</b><div>' + intentCount + ' 个意图 · ' + scriptCount + ' 条话术</div></div></div>' +
        '<div class="radio-list">' +
          '<label class="radio-card"><input type="radio" name="mode" value="merge" checked><div><b>合并到现有话术库</b><small>同名意图会合并关键词和话术，新意图直接追加。</small></div></label>' +
          '<label class="radio-card"><input type="radio" name="mode" value="replace"><div><b>替换整个话术库</b><small>现有意图和话术会被清空，只保留导入文件里的内容。</small></div></label>' +
        '</div>',
      submitText: '开始导入',
      onSubmit: async (formData) => {
        const mode = formData.get('mode') === 'replace' ? 'replace' : 'merge';
        const res = await api('/api/library/import', { method: 'POST', body: { data: raw, mode: mode } });
        state.library = res.data;
        state.selectedIntentId = state.library.intents.length ? state.library.intents[0].id : null;
        clearLibrarySearch();
        renderLibrary();
        updateAfterLibraryChange();
        return { mode: mode };
      }
    });
    if (result && result.mode) {
      toast(result.mode === 'replace' ? '话术库已替换' : '话术已合并导入', 'success');
    }
  }

  async function resetLibrary() {
    const ok = await confirmDialog({
      title: '恢复示例话术库',
      message: '当前所有意图和话术会被替换成内置的示例话术库，自定义的内容会丢失，确定继续吗？',
      confirmText: '恢复示例',
      danger: true
    });
    if (!ok) return;
    try {
      const res = await api('/api/library/reset', { method: 'POST' });
      state.library = res.data;
      state.selectedIntentId = state.library.intents.length ? state.library.intents[0].id : null;
      clearLibrarySearch();
      renderLibrary();
      updateAfterLibraryChange();
      toast('已恢复示例话术库', 'success');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ------------------------------------------------------------------ //
  // AI 与主播设置
  // ------------------------------------------------------------------ //
  function fillSettingsForm() {
    const settings = state.settings;
    if (!settings) return;
    const ai = settings.ai;
    $('#s-ai-enabled').checked = !!ai.enabled;
    $('#s-ai-base-url').value = ai.base_url || '';
    $('#s-ai-model').value = ai.model || '';
    $('#s-ai-key').value = '';
    $('#s-ai-key').type = 'password';
    $('#btn-toggle-key').textContent = '显示';
    const keyInput = $('#s-ai-key');
    if (state.clearKeyOnSave) {
      keyInput.placeholder = '保存设置后将清除已保存的 Key';
      $('#key-hint').textContent = '保存设置后会清除已保存的 API Key，并切换到本地规则模式。';
      $('#btn-clear-key').hidden = true;
    } else if (ai.has_api_key) {
      keyInput.placeholder = '已保存' + (ai.key_hint ? '（尾号 ' + ai.key_hint + '）' : '') + '，留空不修改';
      $('#key-hint').textContent = '已保存一个 API Key' + (ai.key_hint ? '（尾号 ' + ai.key_hint + '）' : '') + '，只保存在本机数据目录。';
      $('#btn-clear-key').hidden = false;
    } else {
      keyInput.placeholder = '填写 API Key';
      $('#key-hint').textContent = 'Key 只保存在本机数据目录，不会上传到任何其他地方。';
      $('#btn-clear-key').hidden = true;
    }
    $('#s-ai-temp').value = ai.temperature;
    $('#s-ai-temp-val').textContent = Number(ai.temperature).toFixed(1);
    $('#s-ai-max-tokens').value = ai.max_tokens;
    $('#s-ai-timeout').value = ai.timeout;

    const host = settings.host;
    $('#s-host-name').value = host.name || '';
    $('#s-host-type').value = host.live_type || '';
    $('#s-host-intro').value = host.intro || '';
    $('#s-host-persona').value = host.persona || '';
    $('#s-host-style').value = host.reply_style || '';
    $('#s-host-maxlen').value = host.max_reply_length;

    const reply = settings.reply;
    $('#s-fallback').value = reply.fallback || '';
    $('#s-mention').checked = !!reply.mention_user;

    const flt = settings.filter;
    $('#s-ignore-users').value = (flt.ignore_users || []).join('，');
    $('#s-ignore-keywords').value = (flt.ignore_keywords || []).join('，');
    $('#s-min-length').value = flt.min_length;
    const result = $('#ai-test-result');
    if (result) {
      result.textContent = '保存前也可以先用当前填写的参数测一下。';
      result.className = 'test-result';
    }
  }

  function readSettingsForm() {
    return {
      ai: {
        enabled: $('#s-ai-enabled').checked,
        base_url: $('#s-ai-base-url').value.trim(),
        model: $('#s-ai-model').value.trim(),
        api_key: $('#s-ai-key').value.trim(),
        temperature: Number($('#s-ai-temp').value),
        max_tokens: Number($('#s-ai-max-tokens').value),
        timeout: Number($('#s-ai-timeout').value)
      },
      host: {
        name: $('#s-host-name').value.trim(),
        live_type: $('#s-host-type').value.trim(),
        intro: $('#s-host-intro').value.trim(),
        persona: $('#s-host-persona').value.trim(),
        reply_style: $('#s-host-style').value.trim(),
        max_reply_length: Number($('#s-host-maxlen').value)
      },
      filter: {
        ignore_users: splitList($('#s-ignore-users').value),
        ignore_keywords: splitList($('#s-ignore-keywords').value),
        min_length: Number($('#s-min-length').value)
      },
      reply: {
        fallback: $('#s-fallback').value.trim(),
        mention_user: $('#s-mention').checked
      },
      hook: state.settings && state.settings.hook ? Object.assign({}, state.settings.hook) : { enabled: true, token: '' },
      collector: state.settings && state.settings.collector ? Object.assign({}, state.settings.collector) : { room: '' }
    };
  }

  async function saveSettings(button) {
    const payload = readSettingsForm();
    if (!payload.reply.fallback) {
      toast('兜底回复不能为空', 'error');
      $('#s-fallback').focus();
      return;
    }
    if (state.clearKeyOnSave && !payload.ai.api_key) payload.ai.clear_key = true;
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    try {
      const res = await api('/api/settings', { method: 'PUT', body: payload });
      state.settings = res.data;
      state.runtime = res.runtime || state.runtime;
      state.clearKeyOnSave = false;
      fillSettingsForm();
      updateAfterSettingsChange();
      toast('设置已保存', 'success');
      pollOnce();
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
    }
  }

  function updateAfterSettingsChange() {
    updateStatusUI();
    renderSetupList();
    if (state.page === 'dashboard') {
      renderStats();
      renderIntentBars();
    }
  }

  async function testAI(button) {
    const resultEl = $('#ai-test-result');
    const payload = {
      enabled: $('#s-ai-enabled').checked,
      base_url: $('#s-ai-base-url').value.trim(),
      model: $('#s-ai-model').value.trim(),
      temperature: Number($('#s-ai-temp').value),
      max_tokens: Number($('#s-ai-max-tokens').value),
      timeout: Number($('#s-ai-timeout').value)
    };
    const key = $('#s-ai-key').value.trim();
    if (key) payload.api_key = key;
    if (state.clearKeyOnSave && !key) payload.clear_key = true;
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    if (resultEl) {
      resultEl.textContent = '正在连接模型接口…';
      resultEl.className = 'test-result';
    }
    try {
      const res = await api('/api/ai/test', { method: 'POST', body: { ai: payload } });
      if (resultEl) {
        resultEl.textContent = '连接正常：' + res.data.reply + ' · ' + res.data.latency_ms + ' ms';
        resultEl.className = 'test-result is-ok';
      }
      toast('模型接口连接正常', 'success');
    } catch (err) {
      if (resultEl) {
        resultEl.textContent = err.message;
        resultEl.className = 'test-result is-error';
      }
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
    }
  }

  async function clearSavedKeyFlow() {
    const ok = await confirmDialog({
      title: '清除 API Key',
      message: '清除后会切换到本地关键词规则，保存设置后生效。确定清除吗？',
      confirmText: '清除',
      danger: true
    });
    if (!ok) return;
    state.clearKeyOnSave = true;
    $('#s-ai-key').value = '';
    fillSettingsForm();
    toast('保存设置后将清除 API Key');
  }

  // ------------------------------------------------------------------ //
  // 无人直播接口
  // ------------------------------------------------------------------ //
  function hookSamples() {
    const origin = window.location.origin;
    const url = origin + '/api/hook/message';
    const token = (state.settings && state.settings.hook && state.settings.hook.token) || '';
    return {
      curl:
        'curl -X POST "' + url + '" \\\n' +
        '  -H "Content-Type: application/json" \\\n' +
        '  -H "X-Danmu-Token: ' + token + '" \\\n' +
        '  -d \'{"user":"小鹿","content":"这个多少钱，有优惠吗"}\'',
      python:
        'import requests\n\n' +
        'resp = requests.post(\n' +
        '    "' + url + '",\n' +
        '    headers={"X-Danmu-Token": "' + token + '"},\n' +
        '    json={"user": "小鹿", "content": "这个多少钱，有优惠吗"},\n' +
        '    timeout=30,\n' +
        ')\n' +
        'data = resp.json()["data"]\n' +
        'print(data["intent"], data["matched"], data["reply"])',
      javascript:
        'const response = await fetch("' + url + '", {\n' +
        '  method: "POST",\n' +
        '  headers: {\n' +
        '    "Content-Type": "application/json",\n' +
        '    "X-Danmu-Token": "' + token + '",\n' +
        '  },\n' +
        '  body: JSON.stringify({ user: "小鹿", content: "这个多少钱，有优惠吗" }),\n' +
        '});\n' +
        'const payload = await response.json();\n' +
        'const data = payload.data;\n' +
        'console.log(data.intent, data.matched, data.reply);'
    };
  }

  function renderHookCode() {
    const el = $('#code-sample');
    if (!el) return;
    const samples = hookSamples();
    el.textContent = samples[state.hookTab] || samples.curl;
    $$('#code-tabs button').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.tab === state.hookTab);
    });
  }

  function renderHookPage() {
    const settings = state.settings;
    if (!settings) return;
    const hook = settings.hook;
    $('#s-hook-enabled').checked = !!hook.enabled;
    $('#s-hook-token').value = hook.token || '';
    $('#endpoint-url').textContent = window.location.origin + '/api/hook/message';
    let status = '令牌只保存在本机设置中。无人直播工具和本系统在同一台电脑时，直接请求本机地址即可。';
    if (!hook.enabled) {
      status = '接口当前未开启。保存后外部工具才能调用，开启前 /api/hook/message 会返回 403。';
    } else if (hook.token) {
      status = '当前已设置访问令牌，调用时需要在请求头带上 X-Danmu-Token。';
    } else {
      status = '当前没有设置访问令牌，任何能访问本机地址的程序都可以调用。建议生成一个令牌。';
    }
    $('#hook-token-status').textContent = status;
    renderHookCode();
  }

  async function saveHookSettings(button) {
    const payload = {
      enabled: $('#s-hook-enabled').checked,
      token: $('#s-hook-token').value.trim()
    };
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    try {
      const res = await api('/api/settings', { method: 'PUT', body: { hook: payload } });
      state.settings = res.data;
      state.runtime = res.runtime || state.runtime;
      renderHookPage();
      updateAfterSettingsChange();
      toast('接口设置已保存', 'success');
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
    }
  }

  function generateToken() {
    let token = '';
    try {
      if (window.crypto && window.crypto.getRandomValues) {
        const bytes = new Uint8Array(18);
        window.crypto.getRandomValues(bytes);
        token = 'dm_' + Array.from(bytes).map((b) => b.toString(16).padStart(2, '0')).join('');
      }
    } catch (err) { /* 下面走兼容方案 */ }
    if (!token) token = 'dm_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
    $('#s-hook-token').value = token;
    toast('已生成新令牌，记得点「保存接口设置」', 'success');
  }

  async function sendHookTest(button) {
    const content = $('#hook-content').value.trim();
    if (!content) {
      toast('请填写弹幕内容', 'error');
      $('#hook-content').focus();
      return;
    }
    const box = $('#hook-result');
    if (button) {
      button.disabled = true;
      button.classList.add('is-busy');
    }
    try {
      const res = await api('/api/hook/test', {
        method: 'POST',
        body: { user: $('#hook-user').value.trim() || '观众', content: content, force: $('#hook-force').checked }
      });
      const record = res.data;
      addLocalRecord(record);
      box.hidden = false;
      box.classList.remove('code--error');
      box.textContent = JSON.stringify({ ok: true, data: record }, null, 2);
      pollOnce();
    } catch (err) {
      box.hidden = false;
      box.classList.add('code--error');
      box.textContent = JSON.stringify({ ok: false, error: err.message }, null, 2);
    } finally {
      if (button) {
        button.disabled = false;
        button.classList.remove('is-busy');
      }
    }
  }

  // ------------------------------------------------------------------ //
  // 回复记录
  // ------------------------------------------------------------------ //
  function recordRowHTML(record) {
    const searchParts = [record.user, record.content, record.intent, record.reply, record.script_content, record.filter_reason]
      .map((item) => String(item || '').toLowerCase());
    const tags = [];
    if (record.filtered) {
      tags.push('<span class="chip chip--ghost">已过滤</span>');
    } else {
      tags.push('<span class="chip">' + esc(SOURCE_LABELS[record.source] || record.source || '') + '</span>');
      if (record.fallback) tags.push('<span class="chip chip--warn">兜底</span>');
      if (record.ai_error) tags.push('<span class="chip chip--danger" title="' + esc(record.ai_error) + '">AI 异常</span>');
    }
    return {
      search: searchParts.join(' '),
      html:
        '<tr class="' + (record.filtered ? 'is-filtered' : '') + '">' +
          '<td class="cell-time">' + esc(String(record.time || '').slice(5, 19)) + '</td>' +
          '<td>' +
            '<div class="cell-user">' + esc(record.user || '观众') + '</div>' +
            '<div class="cell-content">' + esc(record.content || '') + '</div>' +
          '</td>' +
          '<td>' + (record.filtered
            ? '<span class="chip chip--ghost">—</span>'
            : '<span class="chip chip--intent">' + esc(record.intent || '未匹配') + '</span>') + '</td>' +
          '<td>' +
            '<div class="cell-reply">' + (record.filtered ? '—' : esc(record.reply || '')) + '</div>' +
            (record.filtered ? '<div class="cell-sub">' + esc(record.filter_reason || '命中过滤规则') + '</div>' : '') +
          '</td>' +
          '<td><div class="cell-tags">' + tags.join('') + '</div></td>' +
          '<td class="cell-time">' + (record.latency_ms || 0) + ' ms</td>' +
        '</tr>'
    };
  }

  function renderRecords() {
    const body = $('#records-body');
    if (!body) return;
    const query = ($('#records-search') ? $('#records-search').value : '').trim().toLowerCase();
    const source = $('#records-source') ? $('#records-source').value : '';
    const showFiltered = $('#records-show-filtered') ? $('#records-show-filtered').checked : true;
    const rows = [];
    for (const record of state.records) {
      if (!showFiltered && record.filtered) continue;
      if (source && record.source !== source) continue;
      const row = recordRowHTML(record);
      if (query && row.search.indexOf(query) < 0) continue;
      rows.push(row.html);
      if (rows.length >= 500) break;
    }
    const countEl = $('#records-count');
    if (countEl) countEl.textContent = '显示 ' + rows.length + ' / 共 ' + state.records.length + ' 条';
    if (!rows.length) {
      let message;
      if (!state.records.length) message = '还没有记录，去控制台播放示例弹幕，或者从无人直播接口发一条测试弹幕。';
      else message = '没有符合筛选条件的记录，换个关键词或清空筛选再试试。';
      body.innerHTML =
        '<tr class="empty-row"><td colspan="6">' +
          '<h4>' + (state.records.length ? '没有匹配的记录' : '还没有回复记录') + '</h4>' +
          '<p>' + esc(message) + '</p>' +
        '</td></tr>';
      return;
    }
    body.innerHTML = rows.join('');
  }

  async function clearRecords() {
    const ok = await confirmDialog({
      title: '清空回复记录',
      message: '所有弹幕与回复记录会被删除，话术库和设置不受影响。确定清空吗？',
      confirmText: '清空',
      danger: true
    });
    if (!ok) return;
    try {
      await api('/api/records/clear', { method: 'POST' });
      const res = await api('/api/records?limit=500');
      replaceRecords(res);
      state.lastSeq = 0;
      updateStatusUI();
      renderRecords();
      toast('记录已清空', 'success');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ------------------------------------------------------------------ //
  // 页面切换与退出
  // ------------------------------------------------------------------ //
  function go(page) {
    if (!PAGE_META[page]) return;
    state.page = page;
    $$('.nav__item').forEach((el) => el.classList.toggle('is-active', el.dataset.page === page));
    $$('.page').forEach((el) => el.classList.toggle('is-active', el.dataset.page === page));
    $('#page-title').textContent = PAGE_META[page].title;
    $('#page-eyebrow').textContent = PAGE_META[page].eyebrow;
    document.title = PAGE_META[page].title + ' · 直播弹幕智能采集回复系统';
    if (page === 'dashboard') {
      renderStats();
      renderIntentBars();
      renderSetupList();
      updateCollectorUI();
      renderFeed();
    } else if (page === 'library') {
      renderLibrary();
    } else if (page === 'ai') {
      state.clearKeyOnSave = false;
      fillSettingsForm();
    } else if (page === 'hook') {
      renderHookPage();
    } else if (page === 'records') {
      renderRecords();
      refreshRecords();
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  async function exitApp() {
    const ok = await confirmDialog({
      title: '退出程序',
      message: '退出后本地网页将无法访问，正在进行的直播采集也会停止。确定退出吗？',
      confirmText: '退出',
      danger: true
    });
    if (!ok) return;
    try {
      await api('/api/app/shutdown', { method: 'POST' });
    } catch (err) { /* 程序可能已经开始退出 */ }
    if (state.pollTimer) clearInterval(state.pollTimer);
    const app = $('#app');
    if (app) {
      app.innerHTML =
        '<div class="exit-screen">' +
          '<div class="exit-screen__mark">' + ICONS.close + '</div>' +
          '<h2>程序已退出</h2>' +
          '<p>本地服务已经停止，可以关闭这个页面了。下次从桌面快捷方式或开始菜单重新打开。</p>' +
        '</div>';
    }
    document.title = '程序已退出';
  }

  // ------------------------------------------------------------------ //
  // 事件绑定与启动
  // ------------------------------------------------------------------ //
  function bindEvents() {
    $('#nav').addEventListener('click', (event) => {
      const button = event.target.closest('.nav__item');
      if (button) go(button.dataset.page);
    });
    $('#btn-exit').addEventListener('click', exitApp);

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && state.modalOpen && state.modalCloser) {
        state.modalCloser(null);
      }
    });

    // 控制台
    $('#btn-collector').addEventListener('click', toggleCollector);
    $('#room-input').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        toggleCollector();
      }
    });
    $('#btn-sim-play').addEventListener('click', startSimulation);
    $('#feed-show-filtered').checked = true;
    $('#feed-show-filtered').addEventListener('change', (event) => {
      state.feedShowFiltered = event.target.checked;
      renderFeed();
    });
    $('#feed').addEventListener('click', (event) => {
      const chip = event.target.closest('.example-chip');
      if (!chip) return;
      const content = chip.dataset.sampleContent;
      const user = chip.dataset.sampleUser || '示例观众';
      const contentInput = $('#sim-content');
      const userInput = $('#sim-user');
      if (contentInput) contentInput.value = content;
      if (userInput) userInput.value = user;
      sendSimMessage(user, content);
    });
    $('#composer').addEventListener('submit', async (event) => {
      event.preventDefault();
      const contentInput = $('#sim-content');
      const content = contentInput.value.trim();
      if (!content) {
        toast('请输入弹幕内容', 'error');
        contentInput.focus();
        return;
      }
      const user = $('#sim-user').value.trim() || '观众';
      const button = $('#btn-sim-send');
      const record = await sendSimMessage(user, content, { button: button });
      if (record) contentInput.value = '';
    });

    // 话术库
    $('#btn-new-intent').addEventListener('click', () => openIntentModal(null));
    $('#library-search').addEventListener('input', (event) => {
      state.libraryQuery = event.target.value;
      renderLibrary();
    });
    $('#page-library').addEventListener('click', handleLibraryClick);
    $('#page-library').addEventListener('change', (event) => {
      const checkbox = event.target.closest('input[data-action="toggle-script"]');
      if (checkbox) toggleScript(checkbox.dataset.scriptId, checkbox.checked);
    });
    $('#btn-library-export').addEventListener('click', () => {
      const anchor = document.createElement('a');
      anchor.href = '/api/library/export';
      anchor.download = '';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    });
    $('#btn-library-import').addEventListener('click', () => $('#library-file').click());
    $('#library-file').addEventListener('change', handleLibraryFile);
    $('#btn-library-reset').addEventListener('click', resetLibrary);

    // AI 与主播
    $('#settings-form').addEventListener('submit', (event) => event.preventDefault());
    $('#btn-ai-save').addEventListener('click', () => saveSettings($('#btn-ai-save')));
    $('#btn-ai-test').addEventListener('click', () => testAI($('#btn-ai-test')));
    $('#btn-toggle-key').addEventListener('click', () => {
      const input = $('#s-ai-key');
      const showing = input.type === 'text';
      input.type = showing ? 'password' : 'text';
      $('#btn-toggle-key').textContent = showing ? '显示' : '隐藏';
    });
    $('#btn-clear-key').addEventListener('click', clearSavedKeyFlow);
    $('#s-ai-temp').addEventListener('input', (event) => {
      $('#s-ai-temp-val').textContent = Number(event.target.value).toFixed(1);
    });

    // 无人直播接口
    $('#btn-hook-save').addEventListener('click', () => saveHookSettings($('#btn-hook-save')));
    $('#btn-gen-token').addEventListener('click', generateToken);
    $('#btn-copy-token').addEventListener('click', async () => {
      const token = $('#s-hook-token').value.trim();
      if (!token) {
        toast('令牌是空的', 'error');
        return;
      }
      const copied = await copyText(token);
      toast(copied ? '令牌已复制' : '复制失败，请手动选中复制', copied ? 'success' : 'error');
    });
    $('#code-tabs').addEventListener('click', (event) => {
      const button = event.target.closest('button[data-tab]');
      if (!button) return;
      state.hookTab = button.dataset.tab;
      renderHookCode();
    });
    $('#btn-copy-code').addEventListener('click', async () => {
      const copied = await copyText($('#code-sample').textContent);
      toast(copied ? '代码已复制' : '复制失败，请手动选中复制', copied ? 'success' : 'error');
    });
    $('#btn-copy-endpoint').addEventListener('click', async () => {
      const copied = await copyText($('#endpoint-url').textContent);
      toast(copied ? '接口地址已复制' : '复制失败，请手动选中复制', copied ? 'success' : 'error');
    });
    $('#btn-hook-send').addEventListener('click', () => sendHookTest($('#btn-hook-send')));
    $('#hook-content').addEventListener('keydown', (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        event.preventDefault();
        sendHookTest($('#btn-hook-send'));
      }
    });

    // 回复记录
    $('#btn-records-refresh').addEventListener('click', async () => {
      const ok = await refreshRecords();
      if (ok) toast('记录已刷新', 'success');
    });
    $('#btn-records-clear').addEventListener('click', clearRecords);
    $('#records-search').addEventListener('input', renderRecords);
    $('#records-source').addEventListener('change', renderRecords);
    $('#records-show-filtered').addEventListener('change', renderRecords);
  }

  async function loadAll() {
    const results = await Promise.all([
      api('/api/settings'),
      api('/api/library'),
      api('/api/records?limit=500')
    ]);
    const settingsRes = results[0];
    const libraryRes = results[1];
    const recordsRes = results[2];
    state.settings = settingsRes.data;
    state.runtime = settingsRes.runtime || {};
    state.library = libraryRes.data;
    state.clearKeyOnSave = false;
    replaceRecords(recordsRes);
    state.connected = true;
    if (!state.selectedIntentId || !findIntent(state.selectedIntentId)) {
      state.selectedIntentId = state.library.intents.length ? state.library.intents[0].id : null;
    }
    const roomInput = $('#room-input');
    if (roomInput) roomInput.value = (state.settings.collector && state.settings.collector.room) || '';
    const versionPill = $('#version-pill');
    if (versionPill) versionPill.textContent = 'v' + (state.runtime.version || '1.0.1');
    const dataDir = $('#data-dir');
    if (dataDir) dataDir.textContent = state.runtime.data_dir || '';
    ensureSimScenarioOptions();
    fillSettingsForm();
    renderHookPage();
    updateStatusUI();
    renderStats();
    renderIntentBars();
    renderFeed();
    renderLibrary();
    updateSimButton();
    if (state.page === 'records') renderRecords();
  }

  async function boot() {
    bindTheme();
    if (!state.bound) {
      bindEvents();
      state.bound = true;
    }
    try {
      await loadAll();
      if (!state.pollTimer) {
        state.pollTimer = setInterval(pollOnce, 1600);
      }
    } catch (err) {
      toast('连接本地服务失败：' + err.message, 'error');
      setTimeout(boot, 1600);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
