/* Gewinnspiel-Radar – Frontend-Logik (Vanilla JS) */

const state = {
  meta: null,
  giveaways: [],
  sources: [],
  friends: [],
  filters: { status: 'new', platform: '', region: '', sort: 'score', q: '', hideStory: true, maxTags: true },
  primaryHandle: '',
  scanning: false,
};

const $ = (id) => document.getElementById(id);

const PLATFORM_STYLES = {
  Instagram: 'bg-pink-500/10 text-pink-200 ring-pink-400/30',
  Facebook: 'bg-blue-500/10 text-blue-200 ring-blue-400/30',
  TikTok: 'bg-cyan-500/10 text-cyan-200 ring-cyan-400/30',
  YouTube: 'bg-red-500/10 text-red-200 ring-red-400/30',
  Web: 'bg-indigo-500/10 text-indigo-200 ring-indigo-400/30',
  Sonstige: 'bg-slate-500/10 text-slate-200 ring-slate-400/30',
};

const STATUS_STYLES = {
  new: ['Neu', 'bg-emerald-500/10 text-emerald-200 ring-emerald-400/30'],
  taken: ['Teilgenommen', 'bg-sky-500/10 text-sky-200 ring-sky-400/30'],
  skipped: ['Übersprungen', 'bg-slate-500/10 text-slate-300 ring-slate-400/30'],
};

/* ---------- Utils ---------- */

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

async function api(path, options = {}) {
  const config = { headers: { 'Content-Type': 'application/json' }, ...options };
  const response = await fetch(path, config);
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const data = await response.json();
      if (data && data.detail) {
        message = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch (_) { /* ignore */ }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function toast(message, type = 'info') {
  const palette = {
    success: 'border-emerald-400/30 bg-emerald-500/15 text-emerald-50',
    error: 'border-rose-400/30 bg-rose-500/15 text-rose-50',
    warn: 'border-amber-400/30 bg-amber-500/15 text-amber-50',
    info: 'border-white/10 bg-slate-800/90 text-slate-50',
  };
  const node = document.createElement('div');
  node.className = `pointer-events-auto animate-fade-up rounded-xl border px-4 py-3 text-sm shadow-2xl backdrop-blur ${palette[type] || palette.info}`;
  node.textContent = message;
  $('toasts').appendChild(node);
  window.setTimeout(() => {
    node.style.transition = 'opacity .3s, transform .3s';
    node.style.opacity = '0';
    node.style.transform = 'translateY(6px)';
    window.setTimeout(() => node.remove(), 320);
  }, 4600);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) { /* Fallback unten */ }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch (_) { /* ignore */ }
  area.remove();
  return ok;
}

function formatDate(iso) {
  if (!iso) return '';
  const date = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString('de-AT', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function formatEuro(value) {
  if (value === null || value === undefined) return null;
  return new Intl.NumberFormat('de-AT', {
    style: 'currency', currency: 'EUR', maximumFractionDigits: 0,
  }).format(value);
}

function scoreTheme(score) {
  if (score >= 75) return { ring: 'rgb(52 211 153)', text: 'text-emerald-300', label: 'Sehr gute Chancen' };
  if (score >= 50) return { ring: 'rgb(251 191 36)', text: 'text-amber-300', label: 'Solide Chancen' };
  return { ring: 'rgb(251 113 133)', text: 'text-rose-300', label: 'Geringe Chancen' };
}

function deadlineMeta(giveaway) {
  if (!giveaway.deadline) {
    return { label: 'Kein Termin erkannt', cls: 'text-slate-400' };
  }
  const end = new Date(`${giveaway.deadline}T23:59:59`);
  const days = Math.ceil((end.getTime() - Date.now()) / 86400000);
  if (days < 0) return { label: `Abgelaufen (${formatDate(giveaway.deadline)})`, cls: 'text-rose-400' };
  if (days === 0) return { label: 'Heute ist letzter Tag', cls: 'text-amber-300' };
  if (days === 1) return { label: 'Noch 1 Tag', cls: 'text-amber-300' };
  if (days <= 7) return { label: `Noch ${days} Tage`, cls: 'text-amber-200' };
  return { label: `Noch ${days} Tage (bis ${formatDate(giveaway.deadline)})`, cls: 'text-slate-300' };
}

function todoLine(giveaway) {
  const parts = [];
  const tags = giveaway.tags_needed || 0;
  const tag = state.primaryHandle || '@name1';
  if (giveaway.like_required) parts.push('❤️ Liken');
  if (giveaway.follow_required) parts.push(`➕ ${giveaway.host_handle || 'Folgen'}`);
  if (giveaway.comment_required && tags === 1) parts.push(`💬 1 Tag (${tag})`);
  else if (giveaway.comment_required && tags > 1) parts.push(`💬 ${tags} Freunde`);
  else if (giveaway.comment_required) parts.push('💬 Kommentar');
  else if (tags === 1) parts.push(`👥 1 Tag (${tag})`);
  else if (tags > 1) parts.push(`👥 ${tags} Freunde`);
  if (giveaway.story_share_required) parts.push('📖 Story');
  return parts.length ? parts.join(' · ') : '✅ Keine Aktion nötig';
}

function conditionChips(giveaway) {
  const chips = [];
  if (giveaway.like_required) chips.push(['♥', 'Like']);
  if (giveaway.follow_required) chips.push(['＋', 'Follow']);
  if (giveaway.comment_required) chips.push(['💬', 'Kommentar']);
  if (giveaway.story_share_required) chips.push(['📖', 'Story teilen']);
  if (giveaway.tags_needed > 0) {
    chips.push(['👥', `${giveaway.tags_needed} ${giveaway.tags_needed === 1 ? 'Freund' : 'Freunde'} markieren`]);
  }
  for (const extra of giveaway.extra_requirements || []) chips.push(['•', extra]);
  if (!chips.length) chips.push(['✓', 'Keine Bedingung erkannt']);
  return chips.map(([icon, label]) => `
    <span class="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-slate-950/50 px-2 py-1 text-[11px] text-slate-300">
      <span aria-hidden="true">${icon}</span>${escapeHtml(label)}
    </span>`).join('');
}

/* ---------- Rendering ---------- */

function cardTemplate(giveaway) {
  const theme = scoreTheme(giveaway.score);
  const deadline = deadlineMeta(giveaway);
  const platformClass = PLATFORM_STYLES[giveaway.platform] || PLATFORM_STYLES.Sonstige;
  const [statusLabel, statusClass] = STATUS_STYLES[giveaway.status] || STATUS_STYLES.new;
  const value = formatEuro(giveaway.estimated_value_eur);
  const statusBadge = giveaway.status === 'new'
    ? ''
    : `<span class="rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${statusClass}">${statusLabel}${giveaway.skip_reason ? `: ${escapeHtml(giveaway.skip_reason)}` : ''}</span>`;
  const secondaryAction = giveaway.status === 'new'
    ? `<button data-action="skip" data-id="${giveaway.id}" class="rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/10">Überspringen</button>`
    : `<button data-action="reset" data-id="${giveaway.id}" class="rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-white/10">Zurücksetzen</button>`;

  return `
  <article class="animate-fade-up flex flex-col gap-4 rounded-2xl border ${giveaway.status === 'taken' ? 'border-emerald-400/25' : 'border-white/10'} bg-slate-900/60 p-5 shadow-xl shadow-slate-950/30 backdrop-blur">
    <div class="flex items-start gap-3">
      <div class="min-w-0 flex-1">
        <div class="mb-2 flex flex-wrap items-center gap-1.5">
          <span class="rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ${platformClass}">${escapeHtml(giveaway.platform)}</span>
          <span class="rounded-full bg-white/5 px-2 py-0.5 text-[11px] font-medium text-slate-300 ring-1 ring-white/10">${escapeHtml(giveaway.region)}</span>
          ${statusBadge}
        </div>
        <h2 class="text-[15px] font-semibold leading-snug">
          <a href="${escapeAttr(giveaway.target_url)}" target="_blank" rel="noopener noreferrer" class="transition hover:text-emerald-300">${escapeHtml(giveaway.title)}</a>
        </h2>
        <p class="mt-1 truncate text-xs text-slate-500">Quelle: ${escapeHtml(giveaway.source_name || 'unbekannt')}</p>
      </div>
      <div class="grid h-16 w-16 shrink-0 place-items-center rounded-full"
           style="background: conic-gradient(${theme.ring} ${giveaway.score * 3.6}deg, rgba(255,255,255,.07) 0);"
           title="${theme.label}: ${escapeAttr(giveaway.score_reason)}">
        <div class="grid h-[52px] w-[52px] place-items-center rounded-full bg-slate-950 text-center">
          <span class="text-lg font-bold leading-none ${theme.text}">${giveaway.score}</span>
          <span class="text-[8px] uppercase tracking-widest text-slate-500">Score</span>
        </div>
      </div>
    </div>

    <div class="rounded-xl border border-white/5 bg-white/[.03] p-3">
      <p class="text-[10px] uppercase tracking-widest text-slate-500">Preis</p>
      <p class="mt-1 text-sm leading-relaxed text-slate-200 line-clamp-3">${escapeHtml(giveaway.prize_description || 'Keine Preisbeschreibung erkannt')}</p>
      <div class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <span class="text-slate-300">💶 ${value ? `~ ${value}` : 'Wert unklar'}</span>
        <span class="${deadline.cls}">⏳ ${escapeHtml(deadline.label)}</span>
      </div>
    </div>

    <div class="flex flex-wrap gap-1.5">${conditionChips(giveaway)}</div>

    <div class="rounded-xl border border-white/5 bg-slate-950/40 px-3 py-2">
      <p class="text-[10px] uppercase tracking-widest text-slate-500">1-Sekunden-Checkliste</p>
      <p class="mt-1 text-xs text-slate-200">To-do: ${escapeHtml(todoLine(giveaway))}</p>
      ${giveaway.telegram_sent ? '<p class="mt-1 text-[10px] text-sky-300">📨 Per Telegram gesendet</p>' : ''}
    </div>

    <details class="rounded-xl border border-white/5 bg-slate-950/40 px-3 py-2">
      <summary class="flex items-center justify-between text-xs font-medium text-slate-400">
        <span>Warum dieser Score?</span><span aria-hidden="true">▾</span>
      </summary>
      <p class="mt-2 text-xs leading-relaxed text-slate-300">${escapeHtml(giveaway.score_reason)}</p>
      <p class="mt-1 text-[10px] uppercase tracking-wider text-slate-500">Analyse: ${escapeHtml(giveaway.analysis_source)}</p>
    </details>

    <div class="mt-auto">
      <label class="text-[10px] uppercase tracking-widest text-slate-500" for="comment-${giveaway.id}">Kommentarvorschlag</label>
      <textarea id="comment-${giveaway.id}" data-comment="${giveaway.id}" rows="3"
        class="mt-1.5 w-full resize-y rounded-xl border border-white/10 bg-slate-950/60 px-3 py-2 text-sm leading-relaxed text-slate-100 outline-none transition focus:ring-2 focus:ring-emerald-500/40">${escapeHtml(giveaway.suggested_comment)}</textarea>
      <div class="mt-2 flex flex-wrap gap-2">
        <button data-action="reroll" data-id="${giveaway.id}"
          class="rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-white/10">🎲 Neuen Kommentar würfeln</button>
        <button data-action="copy" data-id="${giveaway.id}" title="Kopiert den Kommentar und öffnet den Beitrag in einem neuen Tab"
          class="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-emerald-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400">📋 Kopieren &amp; öffnen</button>
        ${secondaryAction}
      </div>
    </div>
  </article>`;
}

function render() {
  const cards = $('cards');
  const list = state.giveaways;
  cards.innerHTML = list.map(cardTemplate).join('');
  $('empty-state').classList.toggle('hidden', list.length > 0);
  $('empty-state').classList.toggle('block', list.length === 0);
  $('result-line').textContent = list.length
    ? `${list.length} Gewinnspiel${list.length === 1 ? '' : 'e'} angezeigt · Ø Score ${Math.round(list.reduce((sum, item) => sum + item.score, 0) / list.length)}`
    : 'Keine Einträge für die aktuelle Auswahl.';
}

function renderStats() {
  const counts = (state.meta && state.meta.counts) || {};
  $('stat-new').textContent = counts.new ?? 0;
  $('stat-taken').textContent = counts.taken ?? 0;
  $('stat-skipped').textContent = counts.skipped ?? 0;
  if (state.giveaways.length) {
    const avg = Math.round(state.giveaways.reduce((sum, item) => sum + item.score, 0) / state.giveaways.length);
    $('stat-avg').textContent = avg;
  } else {
    $('stat-avg').textContent = '–';
  }
}

/* ---------- Daten laden ---------- */

function fillSelect(select, values, placeholder) {
  const current = select.value;
  select.innerHTML = `<option value="">${placeholder}</option>` + values
    .map((value) => `<option value="${escapeAttr(value)}">${escapeHtml(value)}</option>`)
    .join('');
  if (values.includes(current)) select.value = current;
}

async function loadMeta() {
  state.meta = await api('/api/meta');
  try {
    const settings = await api('/api/settings');
    state.primaryHandle = settings.primary_tag_handle || '';
  } catch (_) { /* Einstellungen sind optional */ }
  fillSelect($('filter-platform'), state.meta.platforms, 'Alle Plattformen');
  fillSelect($('filter-region'), state.meta.regions, 'Alle Regionen');
  const badge = $('llm-badge');
  if (state.meta.llm_enabled) {
    badge.textContent = `KI-Analyse: ${state.meta.llm_model}`;
    badge.className = 'hidden rounded-full border border-emerald-400/30 bg-emerald-500/10 px-3 py-1.5 text-xs text-emerald-200 sm:inline-block';
  } else {
    badge.textContent = 'Regel-Analyse (kein LLM-Key)';
    badge.className = 'hidden rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-slate-400 sm:inline-block';
  }
  renderStats();
}

async function loadGiveaways() {
  const params = new URLSearchParams({ sort: state.filters.sort });
  if (state.filters.status === 'all') params.set('include_skipped', 'true');
  else params.set('status', state.filters.status);
  if (state.filters.platform) params.set('platform', state.filters.platform);
  if (state.filters.region) params.set('region', state.filters.region);
  if (state.filters.q.trim()) params.set('q', state.filters.q.trim());
  if (state.filters.hideStory) params.set('hide_story', 'true');
  if (state.filters.maxTags) params.set('max_tags', '1');
  state.giveaways = await api(`/api/giveaways?${params.toString()}`);
  render();
  renderStats();
}

async function refreshAll() {
  await Promise.all([loadMeta(), loadGiveaways()]);
}

/* ---------- Aktionen ---------- */

function findGiveaway(id) {
  return state.giveaways.find((item) => item.id === Number(id));
}

async function rerollComment(id) {
  const result = await api(`/api/giveaways/${id}/comment`, { method: 'POST' });
  const textarea = document.querySelector(`textarea[data-comment="${id}"]`);
  const giveaway = findGiveaway(id);
  if (textarea) textarea.value = result.comment;
  if (giveaway) giveaway.suggested_comment = result.comment;
  if (result.warning) toast(result.warning, 'warn');
  else toast('Neuer Kommentarvorschlag erstellt.', 'success');
}

async function copyAndOpen(id) {
  const giveaway = findGiveaway(id);
  if (!giveaway) return;
  const textarea = document.querySelector(`textarea[data-comment="${id}"]`);
  const text = (textarea ? textarea.value : giveaway.suggested_comment || '').trim();
  if (!text) {
    toast('Der Kommentar ist leer. Würfle zuerst einen Vorschlag.', 'warn');
    return;
  }
  const copyPromise = copyText(text);
  window.open(giveaway.target_url, '_blank', 'noopener,noreferrer');
  const copied = await copyPromise;
  try {
    await api(`/api/giveaways/${id}/take`, { method: 'POST' });
  } catch (error) {
    toast(`Teilnahme konnte nicht gespeichert werden: ${error.message}`, 'error');
  }
  toast(copied
    ? 'Kommentar kopiert. Beitrag geöffnet – Status auf „Teilgenommen“ gesetzt.'
    : 'Beitrag geöffnet. Kopieren blockiert – Text bitte manuell markieren.', copied ? 'success' : 'warn');
  await loadGiveaways();
}

async function setStatus(id, action) {
  await api(`/api/giveaways/${id}/${action}`, { method: 'POST' });
  const labels = { skip: 'Übersprungen.', reset: 'Zurück in „Neu / Vorgeschlagen“.', take: 'Teilgenommen.' };
  toast(labels[action] || 'Status geändert.', 'info');
  await loadGiveaways();
}

const commentTimers = new Map();
function scheduleCommentSave(id, value) {
  window.clearTimeout(commentTimers.get(id));
  commentTimers.set(id, window.setTimeout(async () => {
    try {
      await api(`/api/giveaways/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ suggested_comment: value }),
      });
      const giveaway = findGiveaway(id);
      if (giveaway) giveaway.suggested_comment = value;
    } catch (error) {
      toast(`Kommentar nicht gespeichert: ${error.message}`, 'error');
    }
  }, 700));
}

/* ---------- Scan ---------- */

async function runScan() {
  if (state.scanning) return;
  state.scanning = true;
  const button = $('btn-scan');
  button.disabled = true;
  $('scan-icon').classList.add('inline-block', 'animate-spin');
  $('scan-label').textContent = 'Scanne Quellen …';
  try {
    const report = await api('/api/scan', { method: 'POST', body: JSON.stringify({}) });
    const parts = [
      `${report.new_giveaways} neu`,
      `${report.duplicates} Duplikate`,
      `${report.sources_scanned} Quellen`,
      `${report.duration_seconds}s`,
    ];
    toast(parts.join(' · '), report.errors.length ? 'warn' : 'success');
    if (report.errors.length) {
      console.warn('Scan-Fehler:', report.errors);
      toast(report.errors[0], 'warn');
    }
    await refreshAll();
  } catch (error) {
    toast(`Scan fehlgeschlagen: ${error.message}`, 'error');
  } finally {
    state.scanning = false;
    button.disabled = false;
    $('scan-icon').classList.remove('animate-spin');
    $('scan-label').textContent = 'Jetzt scannen';
  }
}

/* ---------- Einstellungen ---------- */

function renderSources() {
  $('sources-count').textContent = `${state.sources.filter((item) => item.enabled).length} aktiv / ${state.sources.length}`;
  $('sources-list').innerHTML = state.sources.length
    ? state.sources.map((source) => `
      <li class="rounded-xl border border-white/10 bg-slate-950/50 p-3">
        <div class="flex items-start gap-2">
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium">${escapeHtml(source.name)}</p>
            <p class="truncate text-[11px] text-slate-500">${escapeHtml(source.url)}</p>
            <p class="mt-1 flex flex-wrap items-center gap-2 text-[10px] uppercase tracking-wider text-slate-500">
              <span class="rounded bg-white/5 px-1.5 py-0.5">${escapeHtml(source.type)}</span>
              <span class="${source.enabled ? 'text-emerald-400' : 'text-slate-500'}">${source.enabled ? 'aktiv' : 'pausiert'}</span>
              ${source.last_error ? `<span class="text-amber-400 normal-case">${escapeHtml(source.last_error)}</span>` : ''}
            </p>
          </div>
          <div class="flex shrink-0 gap-1">
            <button data-source-toggle="${source.id}" data-enabled="${source.enabled ? '1' : '0'}"
              class="rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-[11px] hover:bg-white/10">${source.enabled ? 'Pause' : 'Aktiv'}</button>
            <button data-source-delete="${source.id}"
              class="rounded-lg border border-rose-400/20 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-200 hover:bg-rose-500/20">Löschen</button>
          </div>
        </div>
      </li>`).join('')
    : '<li class="rounded-xl border border-dashed border-white/15 p-4 text-center text-xs text-slate-500">Noch keine Quellen gespeichert.</li>';
}

function renderFriends() {
  $('friends-count').textContent = `${state.friends.length} gespeichert`;
  $('friends-chips').innerHTML = state.friends.length
    ? state.friends.map((friend) => `
      <span class="inline-flex items-center gap-1 rounded-full border border-white/10 bg-slate-950/60 px-3 py-1 text-xs text-slate-200">
        @${escapeHtml(friend.handle)}
        <button data-friend-delete="${friend.id}" class="text-slate-500 transition hover:text-rose-300" title="Entfernen">✕</button>
      </span>`).join('')
    : '<p class="text-xs text-slate-500">Noch keine Handles gespeichert. Ohne Freunde setzt der Generator Platzhalter (@name) ein.</p>';
}

function renderSystemInfo() {
  if (!state.meta) return;
  const rows = [
    ['Datenbank', 'SQLite (lokal)'],
    ['KI-Analyse', state.meta.llm_enabled ? `aktiv · ${state.meta.llm_model}` : 'aus · Regex-/Keyword-Fallback'],
    ['Scheduler', state.meta.scheduler_enabled ? `alle ${state.meta.scheduler_interval_minutes} Minuten` : 'inaktiv'],
    ['Telegram', state.meta.telegram_enabled ? `Push ab Score ${state.meta.telegram_min_score}` : 'nicht konfiguriert'],
    ['Quellen', `${state.meta.counts.sources_enabled ?? 0} aktiv / ${state.meta.counts.sources ?? 0}`],
    ['Freunde', String(state.meta.counts.friends ?? 0)],
    ['Teilnahmen', String(state.meta.counts.taken ?? 0)],
  ];
  $('system-info').innerHTML = rows.map(([key, value]) => `
    <div class="flex items-center justify-between gap-3 rounded-lg border border-white/5 bg-slate-950/40 px-3 py-2">
      <dt class="text-slate-400">${escapeHtml(key)}</dt>
      <dd class="text-right font-medium text-slate-200">${escapeHtml(value)}</dd>
    </div>`).join('');
}

async function loadSettingsData() {
  const [sources, friends] = await Promise.all([api('/api/sources'), api('/api/friends')]);
  state.sources = sources;
  state.friends = friends;
  renderSources();
  renderFriends();
  renderSystemInfo();
  await Promise.all([loadTelegramSettings(), loadPrimaryHandle()]);
}

/* ---------- Erstaccount (PRIMARY_TAG_HANDLE) ---------- */

async function loadPrimaryHandle() {
  const data = await api('/api/settings');
  state.primaryHandle = data.primary_tag_handle || '';
  $('primary-handle').value = state.primaryHandle;
  $('primary-hint').textContent = data.from_env
    ? 'Der Wert kommt aus .env (PRIMARY_TAG_HANDLE) und überschreibt die Eingabe hier.'
    : state.primaryHandle
      ? `Markierungen nutzen immer ${state.primaryHandle}.`
      : 'Noch kein Erstaccount gesetzt. Kommentare mit 1 Markierung nutzen dann Platzhalter.';
}

async function savePrimaryHandle() {
  try {
    const data = await api('/api/settings', {
      method: 'PUT',
      body: JSON.stringify({ primary_tag_handle: $('primary-handle').value.trim() }),
    });
    state.primaryHandle = data.primary_tag_handle || '';
    $('primary-handle').value = state.primaryHandle;
    toast(
      state.primaryHandle ? `Erstaccount gespeichert: ${state.primaryHandle}` : 'Erstaccount entfernt.',
      'success',
    );
    await loadPrimaryHandle();
    await loadGiveaways();
  } catch (error) {
    toast(`Erstaccount nicht gespeichert: ${error.message}`, 'error');
  }
}

/* ---------- Telegram ---------- */

async function loadTelegramSettings() {
  const data = await api('/api/telegram/settings');
  const token = $('telegram-token');
  token.value = '';
  token.placeholder = data.token_set ? 'Token gespeichert – leer lassen zum Behalten' : 'Bot-Token (123456:ABC…)';
  $('telegram-chat').value = data.chat_id || '';
  $('telegram-min').value = data.min_score ?? 70;
  const status = $('telegram-status');
  status.textContent = data.enabled ? 'Push aktiv' : 'nicht konfiguriert';
  status.className = `text-xs ${data.enabled ? 'text-emerald-400' : 'text-slate-500'}`;
  $('telegram-hint').textContent = data.enabled
    ? `Push ab Score ${data.min_score} · Klick-Listener ${data.listener_running ? 'läuft' : 'inaktiv'}`
    : 'Bot-Token und Chat-ID eintragen. Der Bot nutzt nur ausgehende Verbindungen – keine Domain, keine Portfreigabe.';
}

async function saveTelegramSettings() {
  const payload = {
    chat_id: $('telegram-chat').value.trim(),
    min_score: Number($('telegram-min').value || 70),
  };
  const token = $('telegram-token').value.trim();
  if (token) payload.bot_token = token;
  try {
    const data = await api('/api/telegram/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
    toast(
      data.enabled ? 'Telegram gespeichert. Push ist aktiv.' : 'Gespeichert. Token oder Chat-ID fehlen noch.',
      data.enabled ? 'success' : 'warn',
    );
    await loadTelegramSettings();
    await loadMeta();
  } catch (error) {
    toast(`Telegram nicht gespeichert: ${error.message}`, 'error');
  }
}

async function testTelegram() {
  const button = $('btn-telegram-test');
  button.disabled = true;
  try {
    const result = await api('/api/telegram/test', { method: 'POST' });
    toast(result.detail, result.ok ? 'success' : 'error');
  } catch (error) {
    toast(`Test fehlgeschlagen: ${error.message}`, 'error');
  } finally {
    button.disabled = false;
  }
}

async function openSettings() {
  $('settings-modal').classList.remove('hidden');
  try {
    await loadSettingsData();
  } catch (error) {
    toast(`Einstellungen konnten nicht geladen werden: ${error.message}`, 'error');
  }
}

function closeSettings() {
  $('settings-modal').classList.add('hidden');
}

/* ---------- Events ---------- */

function bindEvents() {
  $('btn-scan').addEventListener('click', runScan);
  $('btn-settings').addEventListener('click', openSettings);
  $('btn-telegram-save').addEventListener('click', saveTelegramSettings);
  $('btn-telegram-test').addEventListener('click', testTelegram);
  $('btn-primary-save').addEventListener('click', savePrimaryHandle);

  $('filter-status').addEventListener('change', (event) => {
    state.filters.status = event.target.value;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });
  $('filter-platform').addEventListener('change', (event) => {
    state.filters.platform = event.target.value;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });
  $('filter-region').addEventListener('change', (event) => {
    state.filters.region = event.target.value;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });
  $('filter-sort').addEventListener('change', (event) => {
    state.filters.sort = event.target.value;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });
  $('filter-hide-story').addEventListener('change', (event) => {
    state.filters.hideStory = event.target.checked;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });
  $('filter-max-tags').addEventListener('change', (event) => {
    state.filters.maxTags = event.target.checked;
    loadGiveaways().catch((error) => toast(error.message, 'error'));
  });

  let searchTimer;
  $('filter-q').addEventListener('input', (event) => {
    state.filters.q = event.target.value;
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      loadGiveaways().catch((error) => toast(error.message, 'error'));
    }, 280);
  });

  $('cards').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-action]');
    if (!button) return;
    const id = button.dataset.id;
    button.disabled = true;
    try {
      if (button.dataset.action === 'reroll') await rerollComment(id);
      else if (button.dataset.action === 'copy') await copyAndOpen(id);
      else if (button.dataset.action === 'skip') await setStatus(id, 'skip');
      else if (button.dataset.action === 'reset') await setStatus(id, 'reset');
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  });

  $('cards').addEventListener('input', (event) => {
    const textarea = event.target.closest('textarea[data-comment]');
    if (textarea) scheduleCommentSave(textarea.dataset.comment, textarea.value);
  });

  document.querySelectorAll('[data-action="close-settings"]').forEach((node) => {
    node.addEventListener('click', closeSettings);
  });

  $('empty-state').addEventListener('click', (event) => {
    if (event.target.closest('[data-action="scan"]')) runScan();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeSettings();
  });

  $('source-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const payload = {
      name: form.elements.name.value.trim(),
      url: form.elements.url.value.trim(),
      type: form.elements.type.value,
      enabled: true,
    };
    try {
      await api('/api/sources', { method: 'POST', body: JSON.stringify(payload) });
      form.reset();
      toast('Quelle hinzugefügt.', 'success');
      await loadSettingsData();
      await loadMeta();
    } catch (error) {
      toast(`Quelle nicht gespeichert: ${error.message}`, 'error');
    }
  });

  $('sources-list').addEventListener('click', async (event) => {
    const toggle = event.target.closest('[data-source-toggle]');
    const remove = event.target.closest('[data-source-delete]');
    try {
      if (toggle) {
        await api(`/api/sources/${toggle.dataset.sourceToggle}`, {
          method: 'PATCH',
          body: JSON.stringify({ enabled: toggle.dataset.enabled !== '1' }),
        });
        await loadSettingsData();
        await loadMeta();
      } else if (remove) {
        await api(`/api/sources/${remove.dataset.sourceDelete}`, { method: 'DELETE' });
        toast('Quelle gelöscht.', 'info');
        await loadSettingsData();
        await loadMeta();
      }
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  $('friend-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const raw = event.target.elements.handles.value || '';
    const handles = raw.split(/[\s,;]+/).map((item) => item.trim()).filter(Boolean);
    if (!handles.length) return;
    try {
      await api('/api/friends/bulk', {
        method: 'POST',
        body: JSON.stringify(handles.map((handle) => ({ handle }))),
      });
      event.target.reset();
      toast(`${handles.length} Handle(s) verarbeitet.`, 'success');
      await loadSettingsData();
      await loadMeta();
    } catch (error) {
      toast(`Handles nicht gespeichert: ${error.message}`, 'error');
    }
  });

  $('friends-chips').addEventListener('click', async (event) => {
    const remove = event.target.closest('[data-friend-delete]');
    if (!remove) return;
    try {
      await api(`/api/friends/${remove.dataset.friendDelete}`, { method: 'DELETE' });
      await loadSettingsData();
      await loadMeta();
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}

async function init() {
  bindEvents();
  try {
    await refreshAll();
  } catch (error) {
    toast(`Daten konnten nicht geladen werden: ${error.message}`, 'error');
  }
}

document.addEventListener('DOMContentLoaded', init);
