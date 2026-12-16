// Transport Monitoring: RFID + IR sensor events, verified student activity, exceptions, journeys, devices,
// verification rules and the test-mode simulator. All data comes from /monitoring/* and /iot/* APIs.
(function () {
  const api = window.SafeRouteApi;
  if (!api || !document.getElementById('mon-cards')) return;

  const params = new URLSearchParams(window.location.search);
  let timezone = 'Asia/Kolkata';
  const state = {
    day: params.get('day') || '',
    tab: params.get('tab') || 'events',
    events: { q: '', event_type: params.get('event_type') || '', bus_code: '', source: '', scope: 'student', student_id: params.get('student') || '', sort: 'time', order: 'desc', page: 1, size: 50 },
    students: { filter: params.get('filter') || 'detected', q: '', bus_code: '', page: 1, size: 50 },
    exceptions: { status: 'OPEN', exception_type: params.get('exception_type') || '', q: '', date_from: '', date_to: '', page: 1, size: 50 },
    journeys: { mode: 'day', day: '', month: '', date_from: '', date_to: '', q: '', bus_code: '', route_code: '', view: params.get('view') || 'all', verified_only: false, page: 1, size: 50 },
    loaded: {},
    buses: [],
  };

  // ------------------------------------------------------------------ helpers
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const dash = (v) => (v === null || v === undefined || v === '' ? '<span class="text-muted">—</span>' : esc(v));
  const label = (code) => String(code || '').toLowerCase().replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
  const badge = (text, tone) => `<span class="badge text-bg-${tone}">${esc(text)}</span>`;
  const fmtTime = (iso) => (iso ? new Intl.DateTimeFormat('en-IN', { timeZone: timezone, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true }).format(new Date(iso)) : null);
  const fmtDateTime = (iso) => (iso ? new Intl.DateTimeFormat('en-IN', { timeZone: timezone, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(iso)) : null);
  const fmtDate = (d) => { if (!d) return null; const [y, m, dd] = d.split('-').map(Number); return new Date(y, m - 1, dd).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }); };
  const point = (lat, lng) => (lat === null || lat === undefined ? '' : `<a href="https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=17/${lat}/${lng}" target="_blank" rel="noopener">${Number(lat).toFixed(5)}, ${Number(lng).toFixed(5)}</a>`);
  const errText = (err) => { const d = Array.isArray(err.details) ? err.details.map((x) => x.issue).filter(Boolean).join('; ') : ''; return d ? `${err.message}. ${d}` : err.message; };
  const loading = (cols) => `<tr><td colspan="${cols}" class="text-center text-muted py-4"><span class="spinner-border spinner-border-sm me-2"></span>Loading…</td></tr>`;
  const empty = (cols, text) => `<tr><td colspan="${cols}" class="text-center text-muted py-4"><i class="bi bi-inbox fs-4 d-block mb-1"></i>${text}</td></tr>`;
  const qs = (obj) => { const p = new URLSearchParams(); Object.entries(obj).forEach(([k, v]) => { if (v !== '' && v !== null && v !== undefined && v !== false) p.set(k, v); }); return p.toString(); };
  function alertBox(kind, text) {
    const box = document.getElementById('mon-alert');
    box.className = `alert alert-${kind} alert-dismissible`;
    box.innerHTML = `${text}<button type="button" class="btn-close" aria-label="Close"></button>`;
    box.hidden = false;
    box.querySelector('.btn-close').addEventListener('click', () => { box.hidden = true; });
  }
  function pager(prefix, data) {
    const start = data.total ? (data.page - 1) * data.size + 1 : 0;
    return `<nav class="d-flex align-items-center gap-2 mt-2"><span class="small text-muted me-auto">${data.total ? `Showing ${start}–${Math.min(data.page * data.size, data.total)} of ${data.total}` : ''}</span>
      <div class="btn-group btn-group-sm"><button class="btn btn-outline-primary" data-pager="${prefix}:prev" ${data.page <= 1 ? 'disabled' : ''}>Prev</button><button class="btn btn-outline-primary" data-pager="${prefix}:next" ${data.has_next ? '' : 'disabled'}>Next</button></div></nav>`;
  }
  const STATUS_TONE = {
    NOT_YET_BOARDED: 'secondary', ENTRY_DETECTED: 'info', BOARDING_PENDING_VERIFICATION: 'warning', BOARDED: 'primary',
    TRAVELLING: 'primary', UNEXPECTED_BUS: 'danger', DROP_CONFIRMED: 'success', BOARDING_CANCELLED: 'secondary',
    AWAITING_DROP_VERIFICATION: 'warning', SENSOR_VERIFICATION_REQUIRED: 'danger',
    CORRELATED: 'success', AWAITING_IR: 'warning', AWAITING_RFID: 'warning', DUPLICATE_READ: 'light', DUPLICATE_IGNORED: 'light',
    UNPAIRED_RFID: 'danger', UNIDENTIFIED_CROSSING: 'danger', UNKNOWN_TAG: 'danger', REJECTED_FUTURE_TIMESTAMP: 'danger', REJECTED_TOO_OLD: 'danger',
    PROCESSED: 'light', BOARDING_PENDING: 'warning', SENSOR_ERROR: 'danger',
    CONFIRMED: 'success', MANUAL: 'success', PENDING: 'warning', NEEDS_REVIEW: 'danger', CANCELLED: 'secondary', NOT_VERIFIED: 'light',
    COMPLETED: 'success', MISSED: 'danger', PARKED: 'secondary', PREPARATION: 'info', DEPARTURE_VERIFICATION: 'warning',
    HIGH: 'danger', MEDIUM: 'warning', LOW: 'secondary', OPEN: 'danger', RESOLVED: 'success', DISMISSED: 'secondary',
  };
  const tone = (code) => STATUS_TONE[code] || 'light';
  const statusBadge = (code, text) => badge(text || label(code), tone(code));
  const flags = (row) => `${row.is_simulated ? ' <span class="badge text-bg-warning">Simulated</span>' : ''}${row.is_late_sync ? ' <span class="badge text-bg-light border" title="Delivered after connectivity was restored">Synced late</span>' : ''}`;

  function setUrl() {
    const p = new URLSearchParams();
    p.set('tab', state.tab);
    if (state.day) p.set('day', state.day);
    if (state.tab === 'students') p.set('filter', state.students.filter);
    history.replaceState(null, '', `${location.pathname}?${p}`);
  }

  // ------------------------------------------------------------------ summary cards
  const CARDS = [
    ['students_detected', 'Students detected today', 'bi-upc-scan', () => openStudents('detected')],
    ['confirmed_boardings', 'Confirmed boardings', 'bi-check2-circle', () => openStudents('confirmed')],
    ['pending_boarding', 'Pending boarding verification', 'bi-hourglass-split', () => openStudents('pending')],
    ['unexpected_bus', 'Unexpected bus boardings', 'bi-signpost-2', () => openStudents('unexpected')],
    ['cancelled_entries', 'Cancelled parked-bus entries', 'bi-x-circle', () => openStudents('cancelled')],
    ['travelling', 'Students currently travelling', 'bi-bus-front', () => openStudents('travelling')],
    ['confirmed_drops', 'Confirmed student drops', 'bi-house-check', () => openStudents('dropped')],
    ['pending_drop', 'Pending drop verification', 'bi-question-circle', () => openStudents('pending_drop')],
    ['unidentified_rfid', 'Unidentified RFID events', 'bi-person-x', () => { state.events.event_type = 'UNKNOWN_STUDENT'; state.events.page = 1; showTab('events', true); }],
    ['offline_devices', 'Offline bus devices', 'bi-wifi-off', () => showTab('devices', true)],
  ];
  function buildCards() {
    document.getElementById('mon-cards').innerHTML = CARDS.map(([key, text, icon]) => `
      <div class="col"><button type="button" class="card metric-card w-100 text-start border-0" data-card="${key}" aria-label="${esc(text)} - open list">
        <div class="card-body p-2"><span class="metric-icon mb-1"><i class="bi ${icon}"></i></span>
        <div class="metric-value" data-value>—</div><div class="metric-label small">${esc(text)}</div></div></button></div>`).join('');
    document.querySelectorAll('[data-card]').forEach((card) => card.addEventListener('click', () => CARDS.find((c) => c[0] === card.dataset.card)[3]()));
  }
  async function loadSummary() {
    try {
      const { data } = await api.request(`/monitoring/summary?${qs({ day: state.day })}`);
      if (!state.day) document.getElementById('mon-day').value = data.date;
      CARDS.forEach(([key]) => { document.querySelector(`[data-card="${key}"] [data-value]`).textContent = Number(data[key] || 0).toLocaleString(); });
      document.getElementById('mon-exc-count').textContent = data.open_exceptions || '';
      document.getElementById('mon-sim-banner').hidden = !data.simulated_activity;
    } catch (err) { alertBox('danger', `Summary unavailable: ${esc(errText(err))}`); }
  }
  function openStudents(filter) { state.students.filter = filter; state.students.page = 1; showTab('students', true); }

  // ------------------------------------------------------------------ tabs
  const loaders = { events: loadEvents, students: loadStudents, exceptions: loadExceptions, journeys: loadJourneys, trips: loadTrips, devices: loadDevices, rules: loadRules, simulator: loadSimulator };
  function showTab(name, force) {
    state.tab = name;
    const button = document.querySelector(`[data-tab="${name}"]`);
    bootstrap.Tab.getOrCreateInstance(button).show();
    if (force || !state.loaded[name]) loaders[name]();
    setUrl();
  }
  document.querySelectorAll('[data-tab]').forEach((button) => button.addEventListener('shown.bs.tab', () => {
    state.tab = button.dataset.tab;
    if (!state.loaded[state.tab]) loaders[state.tab]();
    setUrl();
  }));
  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-pager]');
    if (!button) return;
    const [prefix, dir] = button.dataset.pager.split(':');
    state[prefix].page += dir === 'next' ? 1 : -1;
    loaders[prefix]();
  });

  // ------------------------------------------------------------------ live events
  async function loadEvents() {
    state.loaded.events = true;
    const pane = document.getElementById('tab-events');
    const s = state.events;
    if (!pane.dataset.ready) {
      pane.dataset.ready = '1';
      pane.innerHTML = `
        <div class="card metric-card"><div class="card-body">
          <form class="row g-2 align-items-end mb-2" id="ev-form">
            <div class="col-md-3"><label class="form-label small" for="ev-q">Search</label><input class="form-control form-control-sm" id="ev-q" placeholder="Student, tag, bus, event"></div>
            <div class="col-md-2"><label class="form-label small" for="ev-type">Event</label><select class="form-select form-select-sm" id="ev-type"><option value="">All events</option></select></div>
            <div class="col-md-2"><label class="form-label small" for="ev-bus">Bus</label><select class="form-select form-select-sm" id="ev-bus"><option value="">All buses</option></select></div>
            <div class="col-md-2"><label class="form-label small" for="ev-source">Source</label><select class="form-select form-select-sm" id="ev-source"><option value="">All sources</option><option value="DEVICE">Real device</option><option value="SIMULATOR">Simulator</option><option value="SYSTEM">Verification engine</option><option value="MANUAL_TAP">Manual tap</option></select></div>
            <div class="col-md-2"><div class="form-check form-switch mb-1"><input class="form-check-input" type="checkbox" id="ev-all"><label class="form-check-label small" for="ev-all">Include GPS / ignition / heartbeat</label></div></div>
            <div class="col-md-1"><button type="button" class="btn btn-sm btn-outline-secondary w-100" id="ev-clear" title="Clear filters"><i class="bi bi-x-circle"></i></button></div>
          </form>
          <div id="ev-student-filter" class="small mb-2" hidden></div>
          <div class="table-responsive ss-results-scroll"><table class="table table-sm table-hover align-middle mb-0">
            <thead><tr>
              <th><button class="btn btn-link p-0 ss-sort" data-ev-sort="time">Time</button></th>
              <th><button class="btn btn-link p-0 ss-sort" data-ev-sort="student">Student</button></th>
              <th>Assigned bus</th>
              <th><button class="btn btn-link p-0 ss-sort" data-ev-sort="bus">Actual bus</button></th>
              <th><button class="btn btn-link p-0 ss-sort" data-ev-sort="event">Event</button></th>
              <th>Status</th></tr></thead>
            <tbody id="ev-body"></tbody></table></div>
          <div id="ev-pager"></div>
        </div></div>`;
      const debounce = (fn) => { let t; return () => { clearTimeout(t); t = setTimeout(fn, 250); }; };
      document.getElementById('ev-q').addEventListener('input', debounce(() => { s.q = document.getElementById('ev-q').value.trim(); s.page = 1; loadEvents(); }));
      [['ev-type', 'event_type'], ['ev-bus', 'bus_code'], ['ev-source', 'source']].forEach(([id, key]) => document.getElementById(id).addEventListener('change', (e) => { s[key] = e.target.value; s.page = 1; loadEvents(); }));
      document.getElementById('ev-all').addEventListener('change', (e) => { s.scope = e.target.checked ? 'all' : 'student'; s.page = 1; loadEvents(); });
      document.getElementById('ev-clear').addEventListener('click', () => { Object.assign(s, { q: '', event_type: '', bus_code: '', source: '', scope: 'student', student_id: '', page: 1 }); document.getElementById('ev-form').reset(); loadEvents(); });
      pane.querySelectorAll('[data-ev-sort]').forEach((b) => b.addEventListener('click', () => { s.order = s.sort === b.dataset.evSort && s.order === 'desc' ? 'asc' : 'desc'; s.sort = b.dataset.evSort; loadEvents(); }));
      document.getElementById('ev-body').addEventListener('click', (e) => { const row = e.target.closest('.ev-row'); if (row) row.nextElementSibling.hidden = !row.nextElementSibling.hidden; });
    }
    const body = document.getElementById('ev-body');
    body.innerHTML = loading(6);
    const filterNote = document.getElementById('ev-student-filter');
    filterNote.hidden = !s.student_id;
    filterNote.innerHTML = s.student_id ? '<span class="badge text-bg-primary">Filtered to one student</span> <a href="#" id="ev-unfilter">show all students</a>' : '';
    document.getElementById('ev-unfilter')?.addEventListener('click', (e) => { e.preventDefault(); s.student_id = ''; loadEvents(); });
    try {
      const { data } = await api.request(`/monitoring/events?${qs({ day: state.day, q: s.q, event_type: s.event_type, bus_code: s.bus_code, source: s.source, scope: s.scope, student_id: s.student_id, sort: s.sort, order: s.order, page: s.page, size: s.size })}`);
      timezone = data.timezone || timezone;
      const typeSelect = document.getElementById('ev-type');
      if (typeSelect.options.length === 1) {
        typeSelect.insertAdjacentHTML('beforeend', data.event_types.map((t) => `<option value="${t}">${esc(label(t))}</option>`).join(''));
        document.getElementById('ev-bus').insertAdjacentHTML('beforeend', data.bus_codes.map((b) => `<option>${esc(b)}</option>`).join(''));
      }
      typeSelect.value = s.event_type;
      body.innerHTML = data.items.length ? data.items.map((e) => `
        <tr class="ev-row" role="button" tabindex="0">
          <td class="text-nowrap small">${esc(fmtTime(e.time))}</td>
          <td>${e.student_name ? `<a href="students.html?student=${e.student_id}" onclick="event.stopPropagation()">${esc(e.student_name)}</a> <span class="small text-muted">${esc(e.student_code)}</span>` : (e.rfid_tag ? `<span class="text-danger">Unknown tag ${esc(e.rfid_tag)}</span>` : '<span class="text-muted">—</span>')}</td>
          <td>${dash(e.assigned_bus)}</td>
          <td>${dash(e.actual_bus)}${e.unexpected_bus ? ' <span class="badge text-bg-danger">Unexpected</span>' : ''}</td>
          <td>${esc(e.event_label)}${e.direction ? ` <span class="small text-muted">(${esc(label(e.direction))})</span>` : ''}</td>
          <td>${statusBadge(e.status)}${flags(e)}</td>
        </tr>
        <tr hidden><td colspan="6" class="bg-body-tertiary small">
          <div class="row g-2 p-1"><div class="col-md-3"><strong>Source:</strong> ${esc(label(e.source))}<br><strong>Received:</strong> ${esc(fmtDateTime(e.received_at))}</div>
          <div class="col-md-3"><strong>GPS:</strong> ${point(e.latitude, e.longitude) || '—'}<br><strong>Speed:</strong> ${e.speed_kmh !== null ? `${Math.round(e.speed_kmh)} km/h` : '—'}</div>
          <div class="col-md-3"><strong>Ignition:</strong> ${e.ignition_on === null ? 'Unknown' : e.ignition_on ? 'On' : 'Off'}<br><strong>Bus moving:</strong> ${e.is_moving === null ? 'Unknown' : e.is_moving ? 'Yes' : 'No'}</div>
          <div class="col-md-3"><strong>RFID tag:</strong> ${dash(e.rfid_tag)}<br>${e.details ? `<strong>Details:</strong> ${esc(Object.entries(e.details).map(([k, v]) => `${label(k)}: ${v}`).join(', '))}` : ''}</div></div>
        </td></tr>`).join('') : empty(6, 'No sensor events for these filters on this date.');
      document.getElementById('ev-pager').innerHTML = pager('events', data);
    } catch (err) { body.innerHTML = empty(6, `Could not load events: ${esc(errText(err))}`); }
  }

  // ------------------------------------------------------------------ student activity
  const PRESENCE_FILTERS = [['detected', 'All detected'], ['confirmed', 'Confirmed boardings'], ['pending', 'Pending verification'], ['unexpected', 'Unexpected bus'], ['cancelled', 'Cancelled parked-bus entries'], ['travelling', 'Currently travelling'], ['dropped', 'Drop confirmed'], ['pending_drop', 'Pending drop verification']];
  async function loadStudents() {
    state.loaded.students = true;
    const pane = document.getElementById('tab-students');
    const s = state.students;
    if (!pane.dataset.ready) {
      pane.dataset.ready = '1';
      pane.innerHTML = `
        <div class="card metric-card"><div class="card-body">
          <div class="row g-2 align-items-end mb-2">
            <div class="col-md-4"><label class="form-label small" for="st-filter">Show</label><select class="form-select form-select-sm" id="st-filter">${PRESENCE_FILTERS.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></div>
            <div class="col-md-4"><label class="form-label small" for="st-q">Search</label><input class="form-control form-control-sm" id="st-q" placeholder="Student name, ID or bus"></div>
          </div>
          <div class="table-responsive ss-results-scroll"><table class="table table-sm table-hover align-middle mb-0">
            <thead><tr><th>Student</th><th>Trip</th><th>Assigned bus</th><th>Actual bus</th><th>Status</th><th>Boarded</th><th>Dropped</th><th>Verification</th><th class="text-end">Actions</th></tr></thead>
            <tbody id="st-body"></tbody></table></div>
          <div id="st-pager"></div>
        </div></div>`;
      document.getElementById('st-filter').addEventListener('change', (e) => { s.filter = e.target.value; s.page = 1; setUrl(); loadStudents(); });
      let t;
      document.getElementById('st-q').addEventListener('input', (e) => { clearTimeout(t); t = setTimeout(() => { s.q = e.target.value.trim(); s.page = 1; loadStudents(); }, 250); });
      document.getElementById('st-body').addEventListener('click', (e) => {
        const action = e.target.closest('[data-correct]');
        if (action) correct(action.dataset.id, action.dataset.correct, action.dataset.name);
      });
    }
    document.getElementById('st-filter').value = s.filter;
    const body = document.getElementById('st-body');
    body.innerHTML = loading(9);
    try {
      const { data } = await api.request(`/monitoring/presences?${qs({ day: state.day, filter: s.filter, q: s.q, page: s.page, size: s.size })}`);
      body.innerHTML = data.items.length ? data.items.map((p) => {
        const actions = [];
        if (['BOARDING_PENDING', 'SENSOR_VERIFICATION_REQUIRED'].includes(p.state)) actions.push(['CONFIRM_BOARDING', 'Confirm boarding']);
        if (['BOARDING_PENDING', 'SENSOR_VERIFICATION_REQUIRED', 'BOARDED'].includes(p.state)) actions.push(['CANCEL_BOARDING', 'Cancel boarding']);
        if (['AWAITING_DROP_VERIFICATION', 'BOARDED'].includes(p.state)) actions.push(['CONFIRM_DROP', 'Confirm drop']);
        return `<tr>
          <td><a href="students.html?student=${p.student_id}">${esc(p.student_name)}</a><div class="small text-muted">${esc(p.student_code)} · ${esc(p.class_section)}</div></td>
          <td>${esc(label(p.direction))}</td>
          <td>${dash(p.assigned_bus)}</td>
          <td>${dash(p.actual_bus)}${p.is_unexpected_bus ? ' <span class="badge text-bg-danger">Unexpected</span>' : ''}</td>
          <td>${statusBadge(p.status, p.status_label)}${p.is_simulated ? ' <span class="badge text-bg-warning">Simulated</span>' : ''}<div class="small text-muted">${p.entry_count} entr${p.entry_count === 1 ? 'y' : 'ies'}${p.cancelled_count ? ` · ${p.cancelled_count} cancelled` : ''}</div>${p.note ? `<div class="small text-muted">${esc(p.note)}</div>` : ''}</td>
          <td class="small text-nowrap">${p.boarding_confirmed_at ? esc(fmtTime(p.last_entry_at)) : (p.last_entry_at ? `<span class="text-muted">Entry ${esc(fmtTime(p.last_entry_at))}</span>` : '—')}</td>
          <td class="small text-nowrap">${p.last_exit_at ? esc(fmtTime(p.last_exit_at)) : '—'}</td>
          <td class="small">Board: ${statusBadge(p.boarding_verification || 'PENDING')}<br>Drop: ${p.drop_verification ? statusBadge(p.drop_verification) : '—'}</td>
          <td class="text-end">${actions.length ? `<div class="dropdown"><button class="btn btn-sm btn-outline-secondary dropdown-toggle" data-bs-toggle="dropdown">Correct</button><ul class="dropdown-menu dropdown-menu-end">${actions.map(([a, t]) => `<li><button class="dropdown-item" data-correct="${a}" data-id="${p.id}" data-name="${esc(p.student_name)}">${t}</button></li>`).join('')}</ul></div>` : ''}</td>
        </tr>`;
      }).join('') : empty(9, 'No students match this status on this date.');
      document.getElementById('st-pager').innerHTML = pager('students', data);
    } catch (err) { body.innerHTML = empty(9, `Could not load student activity: ${esc(errText(err))}`); }
  }

  async function askReason(title, prompt) {
    return new Promise((resolve) => {
      let modal = document.getElementById('mon-reason-modal');
      if (!modal) {
        document.body.insertAdjacentHTML('beforeend', `<div class="modal fade" id="mon-reason-modal" tabindex="-1"><div class="modal-dialog"><div class="modal-content">
          <form id="mon-reason-form" novalidate><div class="modal-header"><h5 class="modal-title" id="mon-reason-title"></h5><button type="button" class="btn-close" data-bs-dismiss="modal"></button></div>
          <div class="modal-body"><p class="small" id="mon-reason-prompt"></p><label class="form-label" for="mon-reason-text">Reason (required, saved in the audit log)</label>
          <textarea class="form-control" id="mon-reason-text" rows="3" minlength="5" maxlength="500" required></textarea><div class="invalid-feedback">Enter at least 5 characters.</div></div>
          <div class="modal-footer"><button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Cancel</button><button type="submit" class="btn btn-primary">Save</button></div></form></div></div></div>`);
        modal = document.getElementById('mon-reason-modal');
        modal.__bs = new bootstrap.Modal(modal);
      }
      document.getElementById('mon-reason-title').textContent = title;
      document.getElementById('mon-reason-prompt').textContent = prompt;
      const form = document.getElementById('mon-reason-form');
      const text = document.getElementById('mon-reason-text');
      form.classList.remove('was-validated');
      text.value = '';
      let result = null;
      form.onsubmit = (e) => { e.preventDefault(); if (!form.checkValidity()) { form.classList.add('was-validated'); return; } result = text.value.trim(); modal.__bs.hide(); };
      modal.addEventListener('hidden.bs.modal', () => resolve(result), { once: true });
      modal.__bs.show();
      setTimeout(() => text.focus(), 300);
    });
  }

  async function correct(presenceId, action, name) {
    const reason = await askReason(label(action), `Manual correction for ${name}. This overrides the sensor result.`);
    if (!reason) return;
    try {
      await api.request(`/monitoring/presences/${presenceId}/correct`, { method: 'POST', body: { action, reason } });
      alertBox('success', `${esc(label(action))} saved for ${esc(name)}.`);
      refreshAll();
    } catch (err) { alertBox('danger', esc(errText(err))); }
  }

  // ------------------------------------------------------------------ exceptions
  async function loadExceptions() {
    state.loaded.exceptions = true;
    const pane = document.getElementById('tab-exceptions');
    const s = state.exceptions;
    if (!pane.dataset.ready) {
      pane.dataset.ready = '1';
      pane.innerHTML = `
        <div class="card metric-card"><div class="card-body">
          <div class="row g-2 align-items-end mb-2">
            <div class="col-md-2"><label class="form-label small" for="ex-status">Status</label><select class="form-select form-select-sm" id="ex-status"><option value="OPEN">Open</option><option value="RESOLVED">Resolved</option><option value="DISMISSED">Dismissed</option><option value="ALL">All</option></select></div>
            <div class="col-md-3"><label class="form-label small" for="ex-type">Type</label><select class="form-select form-select-sm" id="ex-type"><option value="">All types</option></select></div>
            <div class="col-md-2"><label class="form-label small" for="ex-from">From</label><input type="date" class="form-control form-control-sm" id="ex-from"></div>
            <div class="col-md-2"><label class="form-label small" for="ex-to">To</label><input type="date" class="form-control form-control-sm" id="ex-to"></div>
            <div class="col-md-3"><label class="form-label small" for="ex-q">Search</label><input class="form-control form-control-sm" id="ex-q" placeholder="Student, bus, message"></div>
          </div>
          <div class="d-flex flex-wrap gap-1 mb-2" id="ex-chips"></div>
          <div class="table-responsive ss-results-scroll"><table class="table table-sm table-hover align-middle mb-0">
            <thead><tr><th>When</th><th>Exception</th><th>Student</th><th>Assigned / actual bus</th><th>Details</th><th>Status</th><th class="text-end">Review</th></tr></thead>
            <tbody id="ex-body"></tbody></table></div>
          <div id="ex-pager"></div>
        </div></div>`;
      [['ex-status', 'status'], ['ex-type', 'exception_type'], ['ex-from', 'date_from'], ['ex-to', 'date_to']].forEach(([id, key]) => document.getElementById(id).addEventListener('change', (e) => { s[key] = e.target.value; s.page = 1; loadExceptions(); }));
      let t;
      document.getElementById('ex-q').addEventListener('input', (e) => { clearTimeout(t); t = setTimeout(() => { s.q = e.target.value.trim(); s.page = 1; loadExceptions(); }, 250); });
      pane.addEventListener('click', async (e) => {
        const chip = e.target.closest('[data-ex-type]');
        if (chip) { s.exception_type = chip.dataset.exType; document.getElementById('ex-type').value = s.exception_type; s.page = 1; loadExceptions(); return; }
        const button = e.target.closest('[data-resolve]');
        if (!button) return;
        const reason = await askReason(button.dataset.resolve === 'RESOLVED' ? 'Resolve exception' : 'Dismiss exception', button.dataset.title);
        if (!reason) return;
        try {
          await api.request(`/monitoring/exceptions/${button.dataset.id}/resolve`, { method: 'POST', body: { resolution: button.dataset.resolve, reason } });
          alertBox('success', 'Exception updated and recorded in the audit log.');
          loadExceptions(); loadSummary();
        } catch (err) { alertBox('danger', esc(errText(err))); }
      });
    }
    const body = document.getElementById('ex-body');
    body.innerHTML = loading(7);
    try {
      const { data } = await api.request(`/monitoring/exceptions?${qs({ status: s.status, exception_type: s.exception_type, date_from: s.date_from, date_to: s.date_to, q: s.q, page: s.page, size: s.size })}`);
      timezone = data.timezone || timezone;
      const typeSelect = document.getElementById('ex-type');
      if (typeSelect.options.length === 1) typeSelect.insertAdjacentHTML('beforeend', Object.entries(data.types).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join(''));
      typeSelect.value = s.exception_type;
      document.getElementById('ex-chips').innerHTML = Object.entries(data.open_by_type).map(([k, n]) => `<button type="button" class="btn btn-sm ${k === s.exception_type ? 'btn-danger' : 'btn-outline-danger'}" data-ex-type="${k}">${esc(data.types[k] || k)} <span class="badge text-bg-light">${n}</span></button>`).join('') + (s.exception_type ? '<button type="button" class="btn btn-sm btn-link" data-ex-type="">Show all types</button>' : '');
      body.innerHTML = data.items.length ? data.items.map((x) => `<tr>
          <td class="small text-nowrap">${esc(fmtDateTime(x.occurred_at))}${x.occurrences > 1 ? `<div class="text-muted">${x.occurrences}×</div>` : ''}</td>
          <td>${statusBadge(x.severity)} ${esc(x.title)}${x.is_simulated ? ' <span class="badge text-bg-warning">Simulated</span>' : ''}</td>
          <td>${x.student_id ? `<a href="students.html?student=${x.student_id}">${esc(x.student_name)}</a>` : '<span class="text-muted">—</span>'}</td>
          <td class="small">${dash(x.assigned_bus)} / ${dash(x.bus_code)}</td>
          <td class="small">${esc(x.message || '')}${x.details?.verification ? `<div>Verification: ${statusBadge(x.details.verification)}</div>` : ''}${x.resolution_reason ? `<div class="text-muted">${esc(label(x.resolution))}: ${esc(x.resolution_reason)}</div>` : ''}</td>
          <td>${statusBadge(x.status)}</td>
          <td class="text-end text-nowrap">${x.status === 'OPEN' ? `<button class="btn btn-sm btn-outline-success" data-resolve="RESOLVED" data-id="${x.id}" data-title="${esc(x.title)}">Resolve</button> <button class="btn btn-sm btn-outline-secondary" data-resolve="DISMISSED" data-id="${x.id}" data-title="${esc(x.title)}">Dismiss</button>` : ''}</td>
        </tr>`).join('') : empty(7, s.status === 'OPEN' ? 'No open exceptions. 🎉' : 'No exceptions for these filters.');
      document.getElementById('ex-pager').innerHTML = pager('exceptions', data);
    } catch (err) { body.innerHTML = empty(7, `Could not load exceptions: ${esc(errText(err))}`); }
  }

  // ------------------------------------------------------------------ journeys report
  const JOURNEY_COLS = [['student_code', 'Student ID'], ['student_name', 'Student'], ['trip_date', 'Date'], ['trip_type', 'Trip'], ['assigned_bus', 'Assigned bus'], ['actual_bus', 'Actual bus'], ['assigned_route', 'Assigned route'], ['actual_route', 'Actual route'], ['boarding_location', 'Boarding location'], ['boarding_time', 'Boarding time'], ['drop_location', 'Drop location'], ['drop_time', 'Drop time'], ['boarding_verification', 'Boarding verification'], ['drop_verification', 'Drop verification'], ['trip_status', 'Trip status']];
  function journeyQuery() {
    const s = state.journeys;
    const base = { q: s.q, bus_code: s.bus_code, route_code: s.route_code, view: s.view, verified_only: s.verified_only };
    if (s.mode === 'month' && s.month) return { ...base, month: s.month };
    if (s.mode === 'range') return { ...base, date_from: s.date_from, date_to: s.date_to };
    return { ...base, date_from: s.day || state.day, date_to: s.day || state.day };
  }
  async function loadJourneys() {
    state.loaded.journeys = true;
    const pane = document.getElementById('tab-journeys');
    const s = state.journeys;
    if (!pane.dataset.ready) {
      pane.dataset.ready = '1';
      const today = document.getElementById('mon-day').value;
      s.day = s.day || today; s.month = s.month || (today || '').slice(0, 7);
      pane.innerHTML = `
        <div class="card metric-card"><div class="card-body">
          <div class="row g-2 align-items-end mb-2">
            <div class="col-md-2"><label class="form-label small" for="jr-mode">Period</label><select class="form-select form-select-sm" id="jr-mode"><option value="day">Daily</option><option value="month">Monthly</option><option value="range">Date range</option></select></div>
            <div class="col-md-2" data-jr="day"><label class="form-label small" for="jr-day">Day</label><input type="date" class="form-control form-control-sm" id="jr-day" value="${s.day}"></div>
            <div class="col-md-2" data-jr="month" hidden><label class="form-label small" for="jr-month">Month</label><input type="month" class="form-control form-control-sm" id="jr-month" value="${s.month}"></div>
            <div class="col-md-2" data-jr="range" hidden><label class="form-label small" for="jr-from">From</label><input type="date" class="form-control form-control-sm" id="jr-from"></div>
            <div class="col-md-2" data-jr="range" hidden><label class="form-label small" for="jr-to">To</label><input type="date" class="form-control form-control-sm" id="jr-to"></div>
            <div class="col-md-2"><label class="form-label small" for="jr-q">Student</label><input class="form-control form-control-sm" id="jr-q" placeholder="Name or ID"></div>
            <div class="col-md-1"><label class="form-label small" for="jr-bus">Bus</label><select class="form-select form-select-sm" id="jr-bus"><option value="">All</option></select></div>
            <div class="col-md-1"><label class="form-label small" for="jr-route">Route</label><select class="form-select form-select-sm" id="jr-route"><option value="">All</option></select></div>
            <div class="col-md-2"><label class="form-label small" for="jr-view">View</label><select class="form-select form-select-sm" id="jr-view"><option value="all">All journeys</option><option value="unexpected">Unexpected bus journeys</option><option value="cancelled">Cancelled boarding attempts</option><option value="incomplete">Incomplete journeys</option></select></div>
          </div>
          <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
            <div class="form-check form-switch mb-0"><input class="form-check-input" type="checkbox" id="jr-verified"><label class="form-check-label small" for="jr-verified">Sensor-verified journeys only</label></div>
            <span class="small text-muted me-auto">Raw sensor events are kept separately in <em>Live events</em>.</span>
            <button type="button" class="btn btn-sm btn-success" id="jr-export"><i class="bi bi-filetype-csv me-1"></i>Export CSV</button>
          </div>
          <div class="table-responsive ss-results-scroll"><table class="table table-sm table-hover align-middle mb-0 small">
            <thead><tr>${JOURNEY_COLS.map(([, t]) => `<th class="text-nowrap">${t}</th>`).join('')}</tr></thead>
            <tbody id="jr-body"></tbody></table></div>
          <div id="jr-pager"></div>
        </div></div>`;
      const showMode = () => pane.querySelectorAll('[data-jr]').forEach((el) => { el.hidden = el.dataset.jr !== s.mode; });
      document.getElementById('jr-mode').addEventListener('change', (e) => { s.mode = e.target.value; showMode(); s.page = 1; loadJourneys(); });
      [['jr-day', 'day'], ['jr-month', 'month'], ['jr-from', 'date_from'], ['jr-to', 'date_to'], ['jr-bus', 'bus_code'], ['jr-route', 'route_code'], ['jr-view', 'view']].forEach(([id, key]) => document.getElementById(id).addEventListener('change', (e) => { s[key] = e.target.value; s.page = 1; loadJourneys(); }));
      document.getElementById('jr-verified').addEventListener('change', (e) => { s.verified_only = e.target.checked; s.page = 1; loadJourneys(); });
      let t;
      document.getElementById('jr-q').addEventListener('input', (e) => { clearTimeout(t); t = setTimeout(() => { s.q = e.target.value.trim(); s.page = 1; loadJourneys(); }, 300); });
      document.getElementById('jr-export').addEventListener('click', exportJourneys);
      document.getElementById('jr-view').value = s.view;
      try {
        const [{ data: buses }, { data: routes }] = await Promise.all([api.request('/buses'), api.request('/transport-routes')]);
        document.getElementById('jr-bus').insertAdjacentHTML('beforeend', buses.items.map((b) => b.bus_code).sort().map((c) => `<option>${esc(c)}</option>`).join(''));
        document.getElementById('jr-route').insertAdjacentHTML('beforeend', routes.items.map((r) => `<option>${esc(r.route_code)}</option>`).join(''));
      } catch { /* filters stay at "All" */ }
    }
    const body = document.getElementById('jr-body');
    body.innerHTML = loading(JOURNEY_COLS.length);
    try {
      const { data } = await api.request(`/monitoring/journeys?${qs({ ...journeyQuery(), page: s.page, size: s.size })}`);
      timezone = data.timezone || timezone;
      const cell = (row, key) => {
        const v = row[key];
        if (key.endsWith('_time')) return v ? esc(fmtDateTime(v)) : '<span class="text-muted">—</span>';
        if (key.endsWith('_verification')) return v ? statusBadge(v) : '—';
        if (key === 'trip_date') return esc(fmtDate(v));
        if (key === 'trip_status') return `${statusBadge(v, label(v))}${row.is_simulated ? ' <span class="badge text-bg-warning">Sim</span>' : ''}`;
        if (key === 'actual_bus') return `${dash(v)}${row.is_unexpected_bus ? ' <span class="badge text-bg-danger">Unexpected</span>' : ''}`;
        if (key === 'student_name') return `<a href="students.html?student=${row.student_id}">${esc(v)}</a>`;
        if (key === 'trip_type') return esc(label(v));
        return dash(v);
      };
      body.innerHTML = data.items.length ? data.items.map((row) => `<tr class="${row.is_unexpected_bus ? 'table-warning' : ''}">${JOURNEY_COLS.map(([k]) => `<td class="${k.includes('location') ? 'sp-ellipsis' : 'text-nowrap'}" title="${esc(row[k] || '')}">${cell(row, k)}</td>`).join('')}</tr>`).join('') : empty(JOURNEY_COLS.length, 'No journeys for this period and filters.');
      document.getElementById('jr-pager').innerHTML = pager('journeys', data);
    } catch (err) { body.innerHTML = empty(JOURNEY_COLS.length, `Could not load journeys: ${esc(errText(err))}`); }
  }
  async function exportJourneys() {
    const cfg = window.SAFEROUTE_CONFIG;
    const url = `${cfg.apiBaseUrl}/monitoring/journeys?${qs({ ...journeyQuery(), format: 'csv' })}`;
    try {
      let response = await fetch(url, { headers: { Authorization: `Bearer ${api.session.accessToken()}` } });
      if (response.status === 401) { await api.request('/auth/me'); response = await fetch(url, { headers: { Authorization: `Bearer ${api.session.accessToken()}` } }); }
      if (!response.ok) { const payload = await response.json().catch(() => ({})); throw new Error(payload.error?.message || `Export failed (${response.status})`); }
      const blob = await response.blob();
      const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'student-journeys.csv';
      const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name });
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (err) { alertBox('danger', esc(err.message)); }
  }

  // ------------------------------------------------------------------ bus trips
  const SESSION_STEPS = ['PARKED', 'PREPARATION', 'BOARDING_PENDING', 'DEPARTURE_VERIFICATION', 'TRAVELLING', 'COMPLETED'];
  async function loadTrips() {
    state.loaded.trips = true;
    const pane = document.getElementById('tab-trips');
    pane.innerHTML = '<div class="card metric-card"><div class="card-body"><div class="table-responsive"><table class="table table-sm align-middle mb-0"><thead><tr><th>Bus</th><th>Trip</th><th>Lifecycle</th><th>Ignition</th><th>Motion</th><th>Departure verified</th><th>Completed</th><th>Students</th></tr></thead><tbody id="tr-body">' + loading(8) + '</tbody></table></div><div class="small text-muted mt-2">Departure is verified only after ignition, sustained movement, minimum distance and leaving the school/parking geofence (see Rules).</div></div></div>';
    try {
      const { data } = await api.request(`/monitoring/sessions?${qs({ day: state.day })}`);
      document.getElementById('tr-body').innerHTML = data.items.length ? data.items.map((t) => {
        const reached = SESSION_STEPS.indexOf(t.state);
        const steps = SESSION_STEPS.map((step, i) => `<span class="badge ${i < reached ? 'text-bg-success' : i === reached ? 'text-bg-primary' : 'text-bg-light border'}" title="${label(step)}">${i + 1}</span>`).join(' ');
        const students = Object.entries(t.students).map(([k, n]) => `${statusBadge(k, `${label(k)}: ${n}`)}`).join(' ') || '<span class="text-muted">—</span>';
        return `<tr><td class="fw-semibold">${esc(t.bus_code)}${t.is_simulated ? ' <span class="badge text-bg-warning">Sim</span>' : ''}</td><td>${esc(label(t.direction))}</td>
          <td>${steps}<div class="small">${esc(label(t.state))}</div></td>
          <td>${t.ignition_on === null ? '<span class="text-muted">Unknown</span>' : t.ignition_on ? badge('On', 'success') : badge('Off', 'secondary')}</td>
          <td class="small">${t.is_moving ? badge('Moving', 'primary') : badge('Stationary', 'light')}${t.speed_kmh !== null ? ` ${Math.round(t.speed_kmh)} km/h` : ''}${t.location ? `<div>${point(t.location.latitude, t.location.longitude)}</div>` : ''}</td>
          <td class="small">${t.departure_verified_at ? esc(fmtTime(t.departure_verified_at)) : '—'}</td><td class="small">${t.completed_at ? esc(fmtTime(t.completed_at)) : '—'}</td><td class="small">${students}</td></tr>`;
      }).join('') : empty(8, 'No bus trip activity on this date.');
    } catch (err) { document.getElementById('tr-body').innerHTML = empty(8, esc(errText(err))); }
  }

  // ------------------------------------------------------------------ devices
  async function loadDevices() {
    state.loaded.devices = true;
    const pane = document.getElementById('tab-devices');
    pane.innerHTML = `<div class="row g-3"><div class="col-lg-8"><div class="card metric-card"><div class="card-body"><h2 class="h6">Registered bus devices</h2>
      <div class="table-responsive"><table class="table table-sm align-middle mb-0"><thead><tr><th>Device</th><th>Bus</th><th>Health</th><th>Last seen</th><th>Last GPS</th><th>Ignition</th><th>Last error</th><th class="text-end">Actions</th></tr></thead><tbody id="dv-body">${loading(8)}</tbody></table></div>
      <div class="small text-muted mt-2" id="dv-missing"></div></div></div></div>
      <div class="col-lg-4"><div class="card metric-card"><div class="card-body"><h2 class="h6">Register a device</h2>
        <form id="dv-form" class="row g-2" novalidate>
          <div class="col-12"><label class="form-label small" for="dv-bus">Bus</label><select class="form-select" id="dv-bus" required><option value="">Select bus</option></select><div class="invalid-feedback">Select a bus.</div></div>
          <div class="col-12"><label class="form-label small" for="dv-code">Device ID</label><input class="form-control" id="dv-code" required minlength="3" maxlength="64" pattern="[A-Za-z0-9._\\-]+" placeholder="e.g. RFID-IR-BUS05"><div class="invalid-feedback">3–64 letters, digits, dot, dash or underscore.</div></div>
          <div class="col-12"><div class="form-check"><input class="form-check-input" type="checkbox" id="dv-sim"><label class="form-check-label small" for="dv-sim">Test / simulator device (events labelled simulated)</label></div></div>
          <div class="col-12"><button class="btn btn-primary w-100" type="submit">Register &amp; generate key</button></div>
        </form>
        <div id="dv-key" class="mt-3" hidden></div>
        <details class="small mt-3"><summary>Device integration</summary>
          <p class="mt-2 mb-1">Devices send batches (live or buffered while offline) over HTTPS:</p>
          <pre class="bg-body-tertiary p-2 rounded small mb-1">POST /api/v1/iot/events
X-Device-Id: &lt;device id&gt;
X-Device-Key: &lt;api key&gt;
{"events":[{"event_id":"uuid","event_type":"RFID","timestamp":"2026-01-01T07:30:00+05:30","tag_id":"TAG-123"},
 {"event_id":"uuid","event_type":"IR","direction":"ENTRY","timestamp":"..."},
 {"event_id":"uuid","event_type":"GPS","latitude":12.97,"longitude":77.59,"speed_kmh":24,"ignition_on":true,"timestamp":"..."}]}</pre>
          <p class="mb-0">Event types: RFID, IR (ENTRY/EXIT), GPS, IGNITION, HEARTBEAT, SENSOR_ERROR. <code>event_id</code> makes resends safe.</p>
        </details></div></div></div></div>`;
    try {
      const [{ data }, { data: buses }] = await Promise.all([api.request('/iot/devices'), api.request('/buses')]);
      state.buses = buses.items;
      document.getElementById('dv-bus').insertAdjacentHTML('beforeend', buses.items.sort((a, b) => a.bus_code.localeCompare(b.bus_code)).map((b) => `<option value="${b.id}">${esc(b.bus_code)} · ${esc(b.registration_number)}</option>`).join(''));
      const healthBadge = { ONLINE: badge('Online', 'success'), OFFLINE: badge('Offline', 'danger'), NEVER_SEEN: badge('Never connected', 'secondary') };
      document.getElementById('dv-body').innerHTML = data.items.length ? data.items.map((d) => `<tr>
          <td><code>${esc(d.device_code)}</code>${d.is_simulator ? ' <span class="badge text-bg-warning">Simulator</span>' : ''}<div class="small text-muted">${esc(d.firmware_version || '')}</div></td>
          <td>${dash(d.bus_code)}</td><td>${healthBadge[d.health]}</td>
          <td class="small">${d.last_seen_at ? esc(fmtDateTime(d.last_seen_at)) : '—'}</td><td class="small">${d.last_gps_at ? esc(fmtDateTime(d.last_gps_at)) : '—'}</td>
          <td>${d.last_ignition_on === null ? '—' : d.last_ignition_on ? 'On' : 'Off'}</td><td class="small text-danger">${esc(d.last_error || '')}</td>
          <td class="text-end text-nowrap"><button class="btn btn-sm btn-outline-secondary" data-dv-rotate="${d.id}">New key</button> <button class="btn btn-sm btn-outline-danger" data-dv-off="${d.id}">Deactivate</button></td></tr>`).join('') : empty(8, 'No devices registered yet. Register one per bus, or use the Simulator tab for test mode.');
      document.getElementById('dv-missing').textContent = data.buses_without_device.length ? `Buses without a real device: ${data.buses_without_device.join(', ')}` : '';
    } catch (err) { document.getElementById('dv-body').innerHTML = empty(8, esc(errText(err))); }
    const showKey = (code, key) => {
      const box = document.getElementById('dv-key');
      box.hidden = false;
      box.innerHTML = `<div class="alert alert-success small mb-0"><strong>API key for ${esc(code)}</strong> — copy it now, it will not be shown again.
        <div class="input-group input-group-sm mt-2"><input class="form-control font-monospace" readonly value="${esc(key)}" id="dv-key-value"><button class="btn btn-outline-secondary" type="button" id="dv-copy"><i class="bi bi-clipboard"></i></button></div></div>`;
      document.getElementById('dv-copy').addEventListener('click', () => navigator.clipboard?.writeText(key));
    };
    document.getElementById('dv-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      if (!form.checkValidity()) { form.classList.add('was-validated'); return; }
      try {
        const { data } = await api.request('/iot/devices', { method: 'POST', body: { bus_id: document.getElementById('dv-bus').value, device_code: document.getElementById('dv-code').value.trim(), is_simulator: document.getElementById('dv-sim').checked } });
        await loadDevices();
        showKey(data.device_code, data.api_key);
      } catch (err) { alertBox('danger', esc(errText(err))); }
    });
    pane.querySelectorAll('[data-dv-rotate]').forEach((b) => b.addEventListener('click', async () => {
      if (!confirm('Issue a new key? The device must be updated with it; the old key stops working immediately.')) return;
      try { const { data } = await api.request(`/iot/devices/${b.dataset.dvRotate}/rotate-key`, { method: 'POST' }); showKey(data.device_code, data.api_key); } catch (err) { alertBox('danger', esc(errText(err))); }
    }));
    pane.querySelectorAll('[data-dv-off]').forEach((b) => b.addEventListener('click', async () => {
      if (!confirm('Deactivate this device? It will no longer be able to send events.')) return;
      try { await api.request(`/iot/devices/${b.dataset.dvOff}`, { method: 'DELETE' }); loadDevices(); } catch (err) { alertBox('danger', esc(errText(err))); }
    }));
  }

  // ------------------------------------------------------------------ rules
  const RULE_FIELDS = [
    ['correlation_window_seconds', 'RFID ↔ IR correlation window', 's', 'Max time between a tag read and a door crossing to pair them.'],
    ['duplicate_rfid_window_seconds', 'Duplicate RFID window', 's', 'Repeated reads of the same tag inside this window are ignored.'],
    ['departure_min_speed_kmh', 'Departure minimum speed', 'km/h', 'Bus is "moving" at or above this speed.'],
    ['departure_min_moving_seconds', 'Departure minimum moving time', 's', 'Movement must be sustained this long.'],
    ['departure_min_distance_m', 'Departure minimum distance', 'm', 'Bus must move this far from where the student entered.'],
    ['stationary_speed_kmh', 'Stationary below', 'km/h', 'Below this speed the bus is considered stopped.'],
    ['geofence_latitude', 'School / parking geofence latitude', '°', 'Movement inside the geofence never confirms boarding. Also the expected morning drop point.'],
    ['geofence_longitude', 'School / parking geofence longitude', '°', ''],
    ['geofence_radius_m', 'Geofence radius', 'm', ''],
    ['drop_location_radius_m', 'Expected drop radius', 'm', 'Exits farther than this from the expected drop point need review.'],
    ['device_offline_minutes', 'Device offline after', 'min', 'No heartbeat for this long during a trip raises an exception.'],
    ['max_future_skew_seconds', 'Max future clock skew', 's', 'Events timestamped further in the future are rejected.'],
    ['max_offline_sync_hours', 'Max offline sync age', 'h', 'Buffered events older than this are rejected.'],
  ];
  async function loadRules() {
    state.loaded.rules = true;
    const pane = document.getElementById('tab-rules');
    pane.innerHTML = `<div class="card metric-card"><div class="card-body">${loading(1).replace(/<\/?t[rd][^>]*>/g, '')}</div></div>`;
    try {
      const { data } = await api.request('/monitoring/rules');
      pane.innerHTML = `<div class="card metric-card"><div class="card-body"><h2 class="h6">Verification thresholds</h2>
        <form id="rl-form" class="row g-3" novalidate>${RULE_FIELDS.map(([key, text, unit, help]) => `
          <div class="col-md-4"><label class="form-label small" for="rl-${key}">${text}</label><div class="input-group input-group-sm"><input class="form-control" type="number" step="any" id="rl-${key}" value="${data.rules[key] ?? ''}" ${key.startsWith('geofence_l') ? '' : 'required'}><span class="input-group-text">${unit}</span></div>
          <div class="form-text">${help}${data.defaults[key] !== null && data.defaults[key] !== undefined ? ` Default ${data.defaults[key]}.` : ''}</div></div>`).join('')}
          <div class="col-12 d-flex gap-2"><button class="btn btn-primary" type="submit">Save rules</button><button class="btn btn-outline-secondary" type="button" id="rl-defaults">Reset to defaults</button><span class="small text-muted align-self-center">Changes are audit logged. School admins only.</span></div>
        </form></div></div>`;
      document.getElementById('rl-defaults').addEventListener('click', () => RULE_FIELDS.forEach(([k]) => { if (data.defaults[k] !== null) document.getElementById(`rl-${k}`).value = data.defaults[k]; }));
      document.getElementById('rl-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const body = {};
        RULE_FIELDS.forEach(([k]) => { const v = document.getElementById(`rl-${k}`).value; body[k] = v === '' ? null : Number(v); });
        try { await api.request('/monitoring/rules', { method: 'PUT', body }); alertBox('success', 'Verification rules saved.'); } catch (err) { alertBox('danger', esc(errText(err))); }
      });
    } catch (err) { pane.innerHTML = `<div class="alert alert-danger">${esc(errText(err))}</div>`; }
  }

  // ------------------------------------------------------------------ simulator
  async function loadSimulator() {
    state.loaded.simulator = true;
    const pane = document.getElementById('tab-simulator');
    pane.innerHTML = `<div class="card metric-card"><div class="card-body">${loading(1).replace(/<\/?t[rd][^>]*>/g, '')}</div></div>`;
    try {
      const [{ data }, { data: buses }] = await Promise.all([api.request('/monitoring/simulator'), api.request('/buses')]);
      if (!data.enabled) { pane.innerHTML = '<div class="alert alert-secondary">The simulator is disabled in production.</div>'; return; }
      pane.innerHTML = `
        <div class="alert alert-warning small"><i class="bi bi-cone-striped me-1"></i><strong>Test mode.</strong> Scenarios generate RFID, IR, GPS and ignition events from a <code>SIM-</code> device and run them through the real verification pipeline. Everything is labelled <em>Simulated</em>; nothing is sent to real hardware.</div>
        <div class="row g-2 align-items-end mb-3">
          <div class="col-md-3"><label class="form-label small" for="sm-bus">Bus (optional)</label><select class="form-select form-select-sm" id="sm-bus"><option value="">Student's assigned bus</option>${buses.items.sort((a, b) => a.bus_code.localeCompare(b.bus_code)).map((b) => `<option value="${b.id}">${esc(b.bus_code)}</option>`).join('')}</select></div>
          <div class="col-md-5 position-relative"><label class="form-label small" for="sm-student">Student (optional)</label><input class="form-control form-control-sm" id="sm-student" placeholder="Type a name or ID…" autocomplete="off"><input type="hidden" id="sm-student-id"><div class="dropdown-menu w-100" id="sm-student-list"></div></div>
        </div>
        <div class="row row-cols-1 row-cols-md-2 row-cols-xl-3 g-2 mb-3">${Object.entries(data.scenarios).map(([key, text]) => `
          <div class="col"><div class="border rounded p-2 h-100 d-flex flex-column bg-body"><div class="fw-semibold small">${esc(label(key))}</div><div class="small text-muted flex-grow-1">${esc(text)}</div>
          <button class="btn btn-sm btn-outline-primary mt-2 align-self-start" data-sim="${key}"><i class="bi bi-play-fill me-1"></i>Run</button></div></div>`).join('')}</div>
        <div id="sm-result"></div>`;
      const input = document.getElementById('sm-student');
      const list = document.getElementById('sm-student-list');
      let t;
      input.addEventListener('input', () => {
        document.getElementById('sm-student-id').value = '';
        clearTimeout(t);
        t = setTimeout(async () => {
          const q = input.value.trim();
          if (!q) { list.classList.remove('show'); return; }
          const { data: found } = await api.request(`/students/search?${qs({ q, size: 8 })}`);
          list.innerHTML = found.items.map((s) => `<button type="button" class="dropdown-item small" data-pick="${s.id}" data-name="${esc(s.name)}">${esc(s.name)} · ${esc(s.student_code)} · ${esc(s.bus_code || 'no bus')}</button>`).join('') || '<span class="dropdown-item-text small text-muted">No match</span>';
          list.classList.add('show');
        }, 250);
      });
      list.addEventListener('click', (e) => { const b = e.target.closest('[data-pick]'); if (!b) return; input.value = b.dataset.name; document.getElementById('sm-student-id').value = b.dataset.pick; list.classList.remove('show'); });
      pane.querySelectorAll('[data-sim]').forEach((button) => button.addEventListener('click', async () => {
        const result = document.getElementById('sm-result');
        result.innerHTML = '<div class="text-muted small"><span class="spinner-border spinner-border-sm me-2"></span>Simulating…</div>';
        pane.querySelectorAll('[data-sim]').forEach((b) => { b.disabled = true; });
        try {
          const body = {};
          if (document.getElementById('sm-bus').value) body.bus_id = document.getElementById('sm-bus').value;
          if (document.getElementById('sm-student-id').value) body.student_id = document.getElementById('sm-student-id').value;
          const { data: r } = await api.request(`/monitoring/simulator/${button.dataset.sim}`, { method: 'POST', body });
          result.innerHTML = `<div class="card border-0 shadow-sm"><div class="card-body small">
            <div class="fw-semibold mb-1">${esc(label(r.scenario))} on ${esc(r.bus_code)} <span class="badge text-bg-warning">Simulated</span></div>
            <div class="text-muted mb-2">${esc(r.description)} · ${r.events_sent} events from <code>${esc(r.device_code)}</code>${r.late_synced ? ` · ${r.late_synced} delivered late (offline sync)` : ''}</div>
            <div class="mb-2">${Object.entries(r.event_statuses).map(([k, n]) => statusBadge(k, `${label(k)}: ${n}`)).join(' ')}</div>
            <table class="table table-sm mb-0"><thead><tr><th>Student</th><th>Assigned bus</th><th>Actual bus</th><th>Result</th><th>Boarding</th></tr></thead><tbody>
            ${r.outcome.map((o) => `<tr><td>${o.student_id ? `<a href="students.html?student=${o.student_id}">${esc(o.student_name)}</a>` : esc(o.student_name)}</td><td>${dash(o.assigned_bus)}</td><td>${dash(o.actual_bus)}</td><td>${statusBadge(o.status, o.status_label)}${o.note ? `<div class="text-muted">${esc(o.note)}</div>` : ''}</td><td>${o.boarding_verification ? statusBadge(o.boarding_verification) : '—'}</td></tr>`).join('')}
            </tbody></table></div></div>`;
          Object.keys(state.loaded).forEach((k) => { if (k !== 'simulator') state.loaded[k] = false; });
          loadSummary();
        } catch (err) { result.innerHTML = `<div class="alert alert-danger small">${esc(errText(err))}</div>`; }
        pane.querySelectorAll('[data-sim]').forEach((b) => { b.disabled = false; });
      }));
    } catch (err) { pane.innerHTML = `<div class="alert alert-danger">${esc(errText(err))}</div>`; }
  }

  // ------------------------------------------------------------------ wiring
  function refreshAll() {
    loadSummary();
    Object.keys(state.loaded).forEach((k) => { state.loaded[k] = false; });
    if (!['rules', 'simulator', 'devices'].includes(state.tab)) loaders[state.tab]();
  }
  const dayInput = document.getElementById('mon-day');
  dayInput.value = state.day;
  dayInput.addEventListener('change', () => { state.day = dayInput.value; state.journeys.day = dayInput.value; Object.values(state).forEach((v) => { if (v && typeof v === 'object' && 'page' in v) v.page = 1; }); setUrl(); refreshAll(); });
  document.getElementById('mon-refresh').addEventListener('click', refreshAll);
  setInterval(() => {
    const isToday = !state.day || state.day === dayInput.max;
    if (document.hidden || !document.getElementById('mon-auto').checked || !isToday) return;
    loadSummary();
    if (['events', 'students', 'trips'].includes(state.tab)) loaders[state.tab]();
  }, 15000);

  buildCards();
  loadSummary().then(() => { dayInput.max = dayInput.value; });
  showTab(state.tab, true);
})();
