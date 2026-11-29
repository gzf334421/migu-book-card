(() => {
  'use strict';

  const state = {accounts: [], settings: {}, currentId: null, cards: [], accountQuery: '', countdown: 0, timer: null, busy: false};
  const $ = id => document.getElementById(id);
  const feedback = $('mb-feedback');

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
  }

  function toast(message, error = false) {
    feedback.hidden = false;
    feedback.textContent = message;
    feedback.classList.toggle('is-error', Boolean(error));
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { feedback.hidden = true; }, 6000);
  }

  function showLoginError(message, focus = false) {
    const node = $('mb-login-error');
    node.textContent = message || '';
    node.hidden = !message;
    if (message && focus) node.scrollIntoView({behavior: 'smooth', block: 'center'});
  }

  function fmtTime(epoch) {
    if (!epoch) return '—';
    const date = new Date(Number(epoch) * 1000);
    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('zh-CN', {hour12: false});
  }

  function fmtExpiry(value) {
    if (!value) return '—';
    return String(value).replace('T', ' ').slice(0, 19);
  }

  function remainingDays(value) {
    if (!value) return '—';
    const target = new Date(String(value).replace(' ', 'T'));
    if (Number.isNaN(target.getTime())) return '—';
    const days = Math.ceil((target.getTime() - Date.now()) / 86400000);
    return days >= 0 ? days + ' 天' : '已过期';
  }

  async function api(url, options = {}) {
    const response = await fetch(url, {
      credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', ...(options.headers || {})},
      ...options
    });
    let data = {};
    try { data = await response.json(); } catch (error) { data = {}; }
    if (!response.ok || data.error) {
      const message = data.error || data.message || ('请求失败（' + response.status + '）');
      const failure = new Error(message);
      failure.status = response.status;
      failure.code = data.code;
      throw failure;
    }
    return data;
  }

  function currentAccount() {
    return state.accounts.find(item => item.id === state.currentId) || null;
  }

  function renderSummary(summary = {}) {
    $('mb-stat-accounts').textContent = summary.accounts ?? state.accounts.length;
    $('mb-stat-active').textContent = (summary.active ?? 0) + ' 个在线';
    $('mb-stat-cards').textContent = summary.cards ?? 0;
    $('mb-stat-eligible').textContent = summary.eligible ?? 0;
    $('mb-stat-expiry').textContent = summary.next_expiry ? fmtExpiry(summary.next_expiry) : '—';
  }

  function renderSettings() {
    const settings = state.settings || {};
    $('mb-auto-enabled').checked = Boolean(settings.auto_enabled);
    const interval = Number(settings.interval_minutes || 360);
    const select = $('mb-interval');
    if (![...select.options].some(option => Number(option.value) === interval)) {
      const option = document.createElement('option');
      option.value = String(interval);
      option.textContent = '每 ' + Math.round(interval / 60) + ' 小时';
      select.append(option);
    }
    select.value = String(interval);
    const stateText = settings.auto_enabled
      ? '已开启 · 每 ' + (interval >= 1440 ? '24 小时' : Math.max(1, Math.round(interval / 60)) + ' 小时')
      : '未开启';
    $('mb-auto-status').textContent = stateText;
    $('mb-auto-hint').textContent = settings.last_run
      ? '上次检查：' + fmtTime(settings.last_run) + (settings.last_result ? ' · ' + settings.last_result : '')
      : '自动续期不会绕过书香校验；登录态失效时会记录失败，需重新登录。';
  }

  function renderAccounts() {
    const list = $('mb-account-list');
    const count = $('mb-account-filter-count');
    const query = String(state.accountQuery || '').replace(/\D/g, '');
    const matched = state.accounts.filter(account =>
      !query || String(account.phone || '').includes(query));
    if (count) count.textContent = query ? matched.length + '/' + state.accounts.length : state.accounts.length + ' 个账号';
    if (!state.accounts.length) {
      list.innerHTML = '<div class="mb-account-empty">还没有书香账号。<br>在左侧输入手机号并登录后，这里会显示账号和书卡。</div>';
      return;
    }
    if (!matched.length) {
      list.innerHTML = '<div class="mb-account-empty">没有匹配这个手机号的书香账号。</div>';
      return;
    }
    list.innerHTML = matched.map(account => {
      const active = account.id === state.currentId;
      const status = account.status === 'active' ? '在线' : (account.status === 'expired' ? '已过期' : '异常');
      const stateClass = account.status === 'active' ? 'active' : (account.status === 'expired' ? 'expired' : 'error');
      const label = account.phone || account.nick || '书香账号';
      return '<div class="mb-account-item' + (active ? ' is-active' : '') + '" data-account="' + esc(account.id) + '" role="button" tabindex="0">' +
        '<span class="mb-account-avatar">书</span>' +
        '<span class="mb-account-main"><strong>' + esc(label) + '</strong></span>' +
        '<span class="mb-account-state ' + stateClass + '">' + esc(status) + '</span>' +
        '<button type="button" class="mb-account-remove" data-remove="' + esc(account.id) + '" title="移除本地账号">移除</button>' +
        '</div>';
    }).join('');
  }

  function renderCards() {
    const account = currentAccount();
    const body = $('mb-card-body');
    $('mb-refresh-cards').disabled = !account;
    $('mb-renew-account').disabled = !account;
    $('mb-renew-all').disabled = !state.accounts.length;
    if (!account) {
      $('mb-cards-subtitle').textContent = '登录后选择账号查看书卡。';
      body.innerHTML = '<tr><td colspan="6" class="mb-empty">选择一个账号后显示书卡。</td></tr>';
      return;
    }
    $('mb-cards-subtitle').textContent = account.phone || '';
    if (!state.cards.length) {
      body.innerHTML = '<tr><td colspan="6" class="mb-empty">该账号暂时没有书卡，或书卡列表未同步。</td></tr>';
      return;
    }
    body.innerHTML = state.cards.map(card => {
      const eligible = Boolean(card.eligible);
      const status = eligible ? '<span class="mb-chip ok">可续期</span>' :
        (String(card.is_delay) === '1' ? '<span class="mb-chip warn">已延期</span>' :
          '<span class="mb-chip">不可续期</span>');
      const subLines = [];
      if (card.issued) subLines.push('生效：' + fmtExpiry(card.issued));
      if (card.effective) subLines.push('有效期至：' + fmtExpiry(card.effective));
      const sub = subLines.map(line => '<span>' + esc(line) + '</span>').join('');
      const reason = card.delay_copy || (String(card.is_delay) === '1' ? '这张书卡已延期过' : '当前不可续期');
      const action = '<button type="button" class="secondary mini mb-card-renew"'
        + (eligible ? ' data-renew-card="' + esc(card.id) + '"' : ' disabled title="' + esc(reason) + '"')
        + ' aria-label="续期这张书卡">续期</button>';
      return '<tr>' +
        '<td><div class="mb-card-name">' + esc(card.name || '兑书卡') + '</div>' +
        '<div class="mb-card-sub"' + (card.delay_copy ? ' title="' + esc(card.delay_copy) + '"' : '') + '>' + sub + '</div></td>' +
        '<td class="mb-expiry-cell"><span class="mb-expiry-label">预计下次续期有效期可至</span><span class="mb-expiry-date">' + esc(fmtExpiry(card.expires)) + '</span></td>' +
        '<td>' + esc(remainingDays(card.expires)) + '</td>' +
        '<td>' + esc(card.points ?? '—') + '</td>' +
        '<td>' + status + '</td>' +
        '<td><div class="mb-row-actions">' + action + '</div></td>' +
        '</tr>';
    }).join('');
  }

  async function load() {
    const data = await api('/api/migu-book/status');
    state.accounts = data.accounts || [];
    state.settings = data.settings || {};
    if (state.currentId && !state.accounts.some(item => item.id === state.currentId)) {
      state.currentId = null;
      state.cards = [];
    }
    if (!state.currentId && state.accounts.length) state.currentId = state.accounts[0].id;
    renderSummary(data.summary || {});
    renderSettings();
    renderAccounts();
    renderCards();
    if (state.currentId) {
      try { await loadCards(state.currentId, false); } catch (error) { /* 账号卡片由用户手动刷新 */ }
    }
    return data;
  }

  async function loadCards(accountId, showError = true) {
    const data = await api('/api/migu-book/accounts/' + encodeURIComponent(accountId) + '/cards');
    state.cards = data.cards || [];
    if (data.account) {
      const index = state.accounts.findIndex(item => item.id === data.account.id);
      if (index >= 0) state.accounts[index] = data.account;
    }
    renderAccounts();
    renderCards();
    if (showError) toast('书卡已刷新。');
  }

  async function selectAccount(accountId) {
    state.currentId = accountId;
    state.cards = [];
    renderAccounts();
    renderCards();
    try { await loadCards(accountId); } catch (error) { toast(error.message, true); }
  }

  function sendCountdown(seconds) {
    state.countdown = seconds;
    const button = $('mb-send');
    button.disabled = true;
    clearInterval(state.timer);
    const tick = () => {
      if (state.countdown <= 0) {
        clearInterval(state.timer);
        button.disabled = false;
        button.textContent = '发送验证码';
        return;
      }
      button.textContent = state.countdown + ' 秒后重发';
      state.countdown -= 1;
    };
    tick();
    state.timer = setInterval(tick, 1000);
  }

  async function sendCode() {
    const phone = $('mb-phone').value.trim();
    if (!/^1\d{10}$/.test(phone)) { toast('请输入 11 位手机号。', true); return; }
    $('mb-send').disabled = true;
    try {
      const data = await api('/api/migu-book/send-code', {method: 'POST', body: JSON.stringify({phone})});
      toast(data.message || '验证码已发送。');
      sendCountdown(Number(data.retry_after) || 60);
    } catch (error) {
      $('mb-send').disabled = false;
      toast(error.message, true);
    }
  }

  async function login() {
    const phone = $('mb-phone').value.trim();
    const code = $('mb-code').value.trim();
    showLoginError('');
    if (!/^1\d{10}$/.test(phone)) { showLoginError('请输入 11 位手机号。', true); return; }
    if (!/^\d{4,8}$/.test(code)) { showLoginError('请输入短信验证码。', true); return; }
    const button = $('mb-login');
    button.disabled = true;
    button.textContent = '登录中…';
    try {
      const data = await api('/api/migu-book/login', {method: 'POST', body: JSON.stringify({phone, code})});
      $('mb-code').value = '';
      toast(data.warning ? '登录成功，但会话校验未通过：' + data.warning : '书香账号已登录。', Boolean(data.warning));
      await load();
      if (data.account && data.account.id) await selectAccount(data.account.id);
    } catch (error) {
      showLoginError(error.message, true);
    } finally {
      button.disabled = false;
      button.textContent = '登录书香';
    }
  }

  async function renew(cardIds) {
    const account = currentAccount();
    if (!account) { toast('请先选择账号。', true); return; }
    if (!cardIds && !confirm('将续期“' + (account.phone || '当前账号') + '”全部可续期书卡，是否继续？')) return;
    $('mb-renew-account').disabled = true;
    try {
      const data = await api('/api/migu-book/accounts/' + encodeURIComponent(account.id) + '/renew', {
        method: 'POST', body: JSON.stringify(cardIds ? {card_ids: cardIds} : {})
      });
      if (data.message) toast(data.message, Boolean(data.failed));
      state.cards = (data.account && data.account.cards) || state.cards;
      await load();
      if (state.currentId) await loadCards(state.currentId, false);
    } catch (error) {
      toast(error.message, true);
    } finally {
      $('mb-renew-account').disabled = !currentAccount();
    }
  }

  async function renewAll() {
    if (!state.accounts.length) { toast('还没有书香账号。', true); return; }
    if (!confirm('将对所有书香账号的可续期书卡执行续期，是否继续？')) return;
    $('mb-renew-all').disabled = true;
    try {
      const data = await api('/api/migu-book/renew-all', {method: 'POST', body: '{}'});
      toast(data.message || ('完成：成功 ' + (data.renewed || 0) + '，失败 ' + (data.failed || 0)), Boolean(data.failed));
      await load();
      if (state.currentId) await loadCards(state.currentId, false);
    } catch (error) {
      toast(error.message, true);
    } finally {
      $('mb-renew-all').disabled = !state.accounts.length;
    }
  }

  async function checkNow() {
    $('mb-check').disabled = true;
    try {
      const data = await api('/api/migu-book/check', {method: 'POST', body: '{}'});
      toast(data.message || '检查完成。');
      await load();
    } catch (error) {
      toast(error.message, true);
    } finally {
      $('mb-check').disabled = false;
    }
  }

  async function saveSettings(silent = false) {
    const payload = {
      auto_enabled: $('mb-auto-enabled').checked,
      interval_minutes: Number($('mb-interval').value)
    };
    try {
      const data = await api('/api/migu-book/settings', {method: 'POST', body: JSON.stringify(payload)});
      state.settings = data.settings || payload;
      renderSettings();
      if (!silent) toast('自动检查设置已保存。');
    } catch (error) {
      toast(error.message, true);
      renderSettings();
    }
  }

  async function removeAccount(accountId) {
    const account = state.accounts.find(item => item.id === accountId);
    if (!account) return;
    if (!confirm('移除“' + (account.phone || '该账号') + '”的本地登录态？书香官方账号不受影响。')) return;
    try {
      await api('/api/migu-book/accounts/' + encodeURIComponent(accountId) + '/logout', {method: 'POST', body: '{}'});
      if (state.currentId === accountId) { state.currentId = null; state.cards = []; }
      toast('已移除本地书香账号。');
      await load();
    } catch (error) {
      toast(error.message, true);
    }
  }

  function boot() {
    $('mb-refresh').addEventListener('click', () => load().then(() => toast('已刷新。')).catch(error => toast(error.message, true)));
    $('mb-check').addEventListener('click', checkNow);
    $('mb-send').addEventListener('click', sendCode);
    $('mb-login').addEventListener('click', login);
    $('mb-refresh-cards').addEventListener('click', () => {
      if (state.currentId) loadCards(state.currentId).catch(error => toast(error.message, true));
    });
    $('mb-renew-account').addEventListener('click', () => renew());
    $('mb-renew-all').addEventListener('click', renewAll);
    $('mb-phone').addEventListener('input', () => showLoginError(''));
    $('mb-code').addEventListener('input', () => showLoginError(''));
    $('mb-save-settings').addEventListener('click', () => saveSettings(false));
    $('mb-auto-enabled').addEventListener('change', () => saveSettings(true));
    $('mb-interval').addEventListener('change', () => saveSettings(true));
    $('mb-account-filter').addEventListener('input', event => {
      state.accountQuery = event.target.value;
      renderAccounts();
      const digits = state.accountQuery.replace(/\D/g, '');
      if (digits.length !== 11) return;
      const exact = state.accounts.find(account => String(account.phone || '') === digits);
      if (exact && exact.id !== state.currentId) selectAccount(exact.id);
    });
    $('mb-account-list').addEventListener('click', event => {
      const remove = event.target.closest('[data-remove]');
      if (remove) { event.stopPropagation(); removeAccount(remove.dataset.remove); return; }
      const item = event.target.closest('[data-account]');
      if (item) selectAccount(item.dataset.account);
    });
    $('mb-account-list').addEventListener('keydown', event => {
      if ((event.key === 'Enter' || event.key === ' ') && event.target.matches('[data-account]')) {
        event.preventDefault(); selectAccount(event.target.dataset.account);
      }
    });
    $('mb-card-body').addEventListener('click', event => {
      const button = event.target.closest('[data-renew-card]');
      if (button) renew([button.dataset.renewCard]);
    });
    load().catch(error => toast(error.message, true));
  }

  document.addEventListener('DOMContentLoaded', boot);
})();

