// Student Search & complete student profile (Students page → "Search & profiles" tab).
// All data comes from /students/search, /students/{id}/profile and /students/{id}/trips; nothing is hardcoded.
(function () {
  const api = window.SafeRouteApi;
  const pane = document.getElementById('search-pane');
  if (!api || !pane) return;

  const MAP_TILE_URL = '/api/v1/parent/map-tile/{z}/{x}/{y}.png';
  const TILE_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
  const ATTENDANCE = {
    PRESENT: ['Present', 'success'], LATE: ['Late', 'warning'], ABSENT: ['Absent', 'danger'],
    ON_LEAVE: ['On leave', 'info'], NOT_MARKED: ['Not yet marked', 'secondary'],
  };
  const TRANSPORT = {
    NOT_ASSIGNED: 'warning', NOT_TRAVELLING: 'light', NOT_YET_BOARDED: 'secondary', MISSED_PICKUP: 'danger',
    BOARDED_BUS: 'primary', DROPPED_AT_SCHOOL: 'info', REACHED_SCHOOL: 'success', BOARDED_RETURN: 'primary',
    DROPPED_AT_HOME: 'success',
  };
  const JOURNEY_STEPS = [
    ['NOT_YET_BOARDED', 'Not yet boarded'], ['BOARDED_BUS', 'Boarded the bus'], ['DROPPED_AT_SCHOOL', 'Dropped at school'],
    ['REACHED_SCHOOL', 'Reached school'], ['BOARDED_RETURN', 'Boarded for return'], ['DROPPED_AT_HOME', 'Dropped at home'],
  ];
  const TRIP_STATUS = { SCHEDULED: ['Scheduled', 'secondary'], BOARDED: ['Boarded', 'primary'], COMPLETED: ['Completed', 'success'], MISSED: ['Missed', 'danger'] };

  // ---------- helpers ----------
  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }
  const dash = (value) => (value === null || value === undefined || value === '' ? '<span class="text-muted">—</span>' : esc(value));
  function badge(text, tone) {
    return `<span class="badge text-bg-${tone}">${esc(text)}</span>`;
  }
  const attendanceBadge = (status) => badge(...(ATTENDANCE[status] || [status, 'secondary']));
  const transportBadge = (status, label) => badge(label || status, TRANSPORT[status] || 'secondary');
  const tripBadge = (status) => badge(...(TRIP_STATUS[status] || [status, 'secondary']));
  function initials(name) {
    return (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase();
  }
  function avatar(photoUrl, name, size) {
    if (photoUrl) return `<img src="${esc(photoUrl)}" alt="" class="rounded-circle border sp-avatar" style="width:${size}px;height:${size}px">`;
    return `<span class="rounded-circle bg-primary-subtle text-primary d-inline-flex align-items-center justify-content-center fw-bold sp-avatar" style="width:${size}px;height:${size}px;font-size:${Math.round(size / 2.6)}px" aria-hidden="true">${esc(initials(name))}</span>`;
  }
  let timezone = 'Asia/Kolkata';
  function fmtTime(iso) {
    if (!iso) return null;
    return new Intl.DateTimeFormat('en-IN', { timeZone: timezone, hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(iso));
  }
  function fmtDateTime(iso) {
    if (!iso) return null;
    return new Intl.DateTimeFormat('en-IN', { timeZone: timezone, day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(iso));
  }
  function fmtDate(isoDate) {
    if (!isoDate) return null;
    const [y, m, d] = isoDate.split('-').map(Number);
    return new Date(y, m - 1, d).toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });
  }
  function shiftDate(isoDate, days) {
    const [y, m, d] = isoDate.split('-').map(Number);
    const value = new Date(Date.UTC(y, m - 1, d + days));
    return value.toISOString().slice(0, 10);
  }
  function errorText(err) {
    const details = Array.isArray(err.details) ? err.details.map((d) => d.issue).filter(Boolean).join('; ') : '';
    return details ? `${err.message}. ${details}` : err.message;
  }
  function dl(rows) {
    return `<dl class="row mb-0 sp-dl">${rows.map(([label, value]) => `<dt class="col-sm-5 text-muted fw-normal">${esc(label)}</dt><dd class="col-sm-7">${value}</dd>`).join('')}</dl>`;
  }
  function loadingBlock(text = 'Loading…') {
    return `<div class="text-center text-muted py-4"><span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>${esc(text)}</div>`;
  }
  function emptyBlock(icon, text) {
    return `<div class="text-center text-muted py-4"><i class="bi ${icon} fs-3 d-block mb-2"></i>${text}</div>`;
  }
  function newMap(element, center, zoom) {
    const map = L.map(element, { scrollWheelZoom: false }).setView(center, zoom);
    L.tileLayer(MAP_TILE_URL, { maxZoom: 19, attribution: TILE_ATTRIBUTION }).addTo(map);
    setTimeout(() => map.invalidateSize(), 60);
    return map;
  }
  const busIcon = () => L.divIcon({ className: 'sp-bus-icon', html: '<i class="bi bi-bus-front-fill"></i>', iconSize: [30, 30], iconAnchor: [15, 15] });
  const homeIcon = () => L.divIcon({ className: 'sp-home-icon', html: '<i class="bi bi-house-door-fill"></i>', iconSize: [26, 26], iconAnchor: [13, 13] });

  // ---------- search ----------
  const els = {
    form: document.getElementById('student-search-form'),
    q: document.getElementById('ss-q'),
    cls: document.getElementById('ss-class'),
    section: document.getElementById('ss-section'),
    bus: document.getElementById('ss-bus'),
    route: document.getElementById('ss-route'),
    filter: document.getElementById('ss-filter'),
    results: document.getElementById('ss-results'),
    summary: document.getElementById('ss-summary'),
    error: document.getElementById('ss-error'),
    pageInfo: document.getElementById('ss-page-info'),
    size: document.getElementById('ss-size'),
    prev: document.getElementById('ss-prev'),
    next: document.getElementById('ss-next'),
    reset: document.getElementById('ss-reset'),
  };
  const search = { q: '', class_name: '', section: '', bus_code: '', route_code: '', filter: '', sort: 'name', order: 'asc', page: 1, size: 25 };
  let facetsLoaded = false;
  let searchSeq = 0;
  let debounceTimer = null;

  function fillSelect(select, values, allLabel) {
    const current = select.value;
    select.innerHTML = `<option value="">${allLabel}</option>` + values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
    if (values.includes(current)) select.value = current;
  }

  function syncUrl() {
    const params = new URLSearchParams(window.location.search);
    params.set('view', 'search');
    ['q', 'filter', 'class_name', 'section', 'bus_code', 'route_code'].forEach((key) => {
      if (search[key]) params.set(key, search[key]); else params.delete(key);
    });
    history.replaceState(null, '', `${window.location.pathname}?${params.toString()}`);
  }

  function updateSortIndicators() {
    pane.querySelectorAll('.ss-sort').forEach((button) => {
      const active = button.dataset.sort === search.sort;
      button.classList.toggle('fw-bold', active);
      button.querySelector('i')?.remove();
      if (active) button.insertAdjacentHTML('beforeend', ` <i class="bi bi-caret-${search.order === 'asc' ? 'up' : 'down'}-fill small"></i>`);
      button.closest('th').setAttribute('aria-sort', active ? (search.order === 'asc' ? 'ascending' : 'descending') : 'none');
    });
  }

  async function runSearch() {
    const seq = ++searchSeq;
    els.error.hidden = true;
    els.results.innerHTML = `<tr><td colspan="9">${loadingBlock('Searching students…')}</td></tr>`;
    const params = new URLSearchParams();
    Object.entries(search).forEach(([key, value]) => { if (value !== '' && value !== null) params.set(key, value); });
    try {
      const { data } = await api.request(`/students/search?${params.toString()}`);
      if (seq !== searchSeq) return;
      if (!facetsLoaded) {
        fillSelect(els.cls, data.facets.classes, 'All');
        fillSelect(els.section, data.facets.sections, 'All');
        fillSelect(els.bus, data.facets.buses, 'All buses');
        fillSelect(els.route, data.facets.routes, 'All routes');
        els.cls.value = search.class_name; els.section.value = search.section;
        els.bus.value = search.bus_code; els.route.value = search.route_code;
        facetsLoaded = true;
      }
      renderResults(data);
    } catch (err) {
      if (seq !== searchSeq) return;
      els.results.innerHTML = '';
      els.error.textContent = `Search failed: ${errorText(err)}`;
      els.error.hidden = false;
    }
  }

  function renderResults(data) {
    const start = data.total ? (data.page - 1) * data.size + 1 : 0;
    const end = Math.min(data.page * data.size, data.total);
    els.summary.textContent = `· ${data.total} student${data.total === 1 ? '' : 's'} · ${fmtDate(data.today)}`;
    els.pageInfo.textContent = data.total ? `Showing ${start}–${end} of ${data.total}` : '';
    els.prev.disabled = data.page <= 1;
    els.next.disabled = !data.has_next;
    if (!data.items.length) {
      els.results.innerHTML = `<tr><td colspan="9">${emptyBlock('bi-person-x', 'No students match your search. Try a different name, ID, parent mobile or bus number.')}</td></tr>`;
      return;
    }
    els.results.innerHTML = data.items.map((row) => `
      <tr class="ss-row" tabindex="0" role="button" data-student-id="${row.id}" aria-label="Open profile of ${esc(row.name)}">
        <td>${avatar(row.photo_url, row.name, 36)}</td>
        <td><span class="fw-semibold text-primary">${esc(row.name)}</span><div class="small text-muted">Adm. ${esc(row.admission_number)}</div></td>
        <td>${esc(row.student_code)}</td>
        <td>${esc(row.class_name)} – ${esc(row.section)}</td>
        <td>${row.parent_name ? esc(row.parent_name) : '<span class="badge text-bg-warning">No parent linked</span>'}</td>
        <td>${dash(row.parent_phone)}</td>
        <td>${row.bus_code ? `${esc(row.bus_code)}<div class="small text-muted">${esc(row.route_code || '')}</div>` : '<span class="text-muted">Not assigned</span>'}</td>
        <td>${attendanceBadge(row.attendance_status)}</td>
        <td>${transportBadge(row.transport_status, row.transport_status_label)}</td>
      </tr>`).join('');
  }

  function scheduleSearch(resetPage = true) {
    if (resetPage) search.page = 1;
    syncUrl();
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(runSearch, 250);
  }

  els.form.addEventListener('submit', (event) => { event.preventDefault(); scheduleSearch(); });
  els.q.addEventListener('input', () => { search.q = els.q.value.trim(); scheduleSearch(); });
  [[els.cls, 'class_name'], [els.section, 'section'], [els.bus, 'bus_code'], [els.route, 'route_code'], [els.filter, 'filter']]
    .forEach(([select, key]) => select.addEventListener('change', () => { search[key] = select.value; scheduleSearch(); }));
  els.size.addEventListener('change', () => { search.size = Number(els.size.value); scheduleSearch(); });
  els.prev.addEventListener('click', () => { search.page = Math.max(1, search.page - 1); scheduleSearch(false); });
  els.next.addEventListener('click', () => { search.page += 1; scheduleSearch(false); });
  els.reset.addEventListener('click', () => {
    Object.assign(search, { q: '', class_name: '', section: '', bus_code: '', route_code: '', filter: '', page: 1 });
    els.q.value = ''; [els.cls, els.section, els.bus, els.route, els.filter].forEach((select) => { select.value = ''; });
    scheduleSearch();
  });
  pane.querySelectorAll('.ss-sort').forEach((button) => button.addEventListener('click', () => {
    search.order = search.sort === button.dataset.sort && search.order === 'asc' ? 'desc' : 'asc';
    search.sort = button.dataset.sort;
    updateSortIndicators();
    scheduleSearch(false);
  }));
  els.results.addEventListener('click', (event) => {
    const row = event.target.closest('.ss-row');
    if (row) openProfile(row.dataset.studentId);
  });
  els.results.addEventListener('keydown', (event) => {
    const row = event.target.closest('.ss-row');
    if (row && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); openProfile(row.dataset.studentId); }
  });

  let searchStarted = false;
  document.getElementById('search-tab')?.addEventListener('shown.bs.tab', () => {
    syncUrl();
    if (!searchStarted) { searchStarted = true; updateSortIndicators(); runSearch(); }
    els.q.focus();
  });
  document.getElementById('manage-tab')?.addEventListener('shown.bs.tab', () => {
    const params = new URLSearchParams(window.location.search);
    params.delete('view');
    history.replaceState(null, '', `${window.location.pathname}${params.toString() ? '?' + params : ''}`);
  });

  // ---------- profile ----------
  let modalEl = null;
  let modal = null;
  const profile = { id: null, data: null, activeTab: 'overview', maps: {} };
  const history_ = { date_from: '', date_to: '', bus_code: '', direction: '', exception: '', range: 'all', page: 1, size: 20 };
  let routesCache = null;

  function ensureModal() {
    if (modalEl) return;
    document.body.insertAdjacentHTML('beforeend', `
      <div class="modal fade" id="student-profile-modal" tabindex="-1" aria-labelledby="sp-title" aria-hidden="true">
        <div class="modal-dialog modal-xl modal-fullscreen-lg-down modal-dialog-scrollable">
          <div class="modal-content">
            <div class="modal-header align-items-start">
              <div id="sp-header" class="d-flex align-items-center gap-3 flex-grow-1"></div>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body bg-body-tertiary" id="sp-body"></div>
          </div>
        </div>
      </div>`);
    modalEl = document.getElementById('student-profile-modal');
    modal = new bootstrap.Modal(modalEl);
    modalEl.addEventListener('hidden.bs.modal', () => {
      destroyMaps();
      const params = new URLSearchParams(window.location.search);
      params.delete('student');
      history.replaceState(null, '', `${window.location.pathname}${params.toString() ? '?' + params : ''}`);
      if (searchStarted) runSearch();
    });
  }

  function destroyMaps() {
    Object.values(profile.maps).forEach((map) => map && map.remove());
    profile.maps = {};
  }

  async function openProfile(studentId, tab = 'overview') {
    ensureModal();
    profile.id = studentId;
    profile.activeTab = tab;
    Object.assign(history_, { date_from: '', date_to: '', bus_code: '', direction: '', exception: '', range: 'all', page: 1 });
    document.getElementById('sp-header').innerHTML = '<h5 class="modal-title" id="sp-title">Student profile</h5>';
    document.getElementById('sp-body').innerHTML = loadingBlock('Loading student profile…');
    const params = new URLSearchParams(window.location.search);
    params.set('student', studentId);
    history.replaceState(null, '', `${window.location.pathname}?${params.toString()}`);
    modal.show();
    await loadProfile();
  }

  async function loadProfile() {
    try {
      const { data } = await api.request(`/students/${profile.id}/profile`);
      profile.data = data;
      timezone = data.timezone || timezone;
      renderProfile();
    } catch (err) {
      document.getElementById('sp-body').innerHTML = `<div class="alert alert-danger">Could not load this student's profile: ${esc(errorText(err))}</div>`;
    }
  }

  function renderProfile() {
    destroyMaps();
    const p = profile.data;
    const person = p.personal;
    const a = p.transport.assignment;
    const morning = p.trips_today.morning;
    document.getElementById('sp-header').innerHTML = `
      ${avatar(person.photo_url, person.name, 64)}
      <div class="min-w-0">
        <h5 class="modal-title mb-1" id="sp-title">${esc(person.name)}</h5>
        <div class="small text-muted mb-1">ID ${esc(person.student_code)} · Adm. ${esc(person.admission_number)} · Class ${esc(person.class_name)} – ${esc(person.section)}${person.roll_number ? ` · Roll ${esc(person.roll_number)}` : ''}</div>
        <div class="d-flex flex-wrap gap-2 align-items-center small">
          <span>Attendance: ${attendanceBadge(p.attendance_today.status)}</span>
          <span>Transport: ${transportBadge(p.transport_status, p.transport_status_label)}</span>
        </div>
      </div>`;

    const boarding = morning && morning.boarded_at ? ['Boarded', `at ${fmtTime(morning.boarded_at)}`, 'success']
      : morning && morning.status === 'MISSED' ? ['Missed', 'Morning pickup missed', 'danger']
        : ['Not yet boarded', fmtDate(p.today), 'secondary'];
    const cards = [
      ['bi-clipboard-check', "Today's attendance", ATTENDANCE[p.attendance_today.status]?.[0] || p.attendance_today.status, p.attendance_today.marked_at ? `Marked ${fmtTime(p.attendance_today.marked_at)}` : fmtDate(p.today)],
      ['bi-person-walking', 'Bus boarding', boarding[0], boarding[1]],
      ['bi-bus-front', 'Assigned bus', p.transport.bus ? p.transport.bus.bus_code : 'Not assigned', p.transport.route ? `Route ${p.transport.route.route_code}` : 'No route'],
      ['bi-geo-alt', 'Pickup location', a?.stop_name || a?.pickup_location || 'Not set', a?.pickup_time ? `Scheduled ${a.pickup_time}` : ''],
      ['bi-house-door', 'Drop location', a?.drop_location || 'Not set', a?.drop_time ? `Scheduled ${a.drop_time}` : ''],
      ['bi-calendar-event', 'Last travel date', p.last_travel_date ? fmtDate(p.last_travel_date) : 'No travel yet', ''],
    ];
    const tabs = [
      ['overview', 'Overview', 'bi-grid'], ['personal', 'Personal details', 'bi-person-vcard'], ['parents', 'Parent details', 'bi-people'],
      ['bus', 'Bus & route', 'bi-signpost-split'], ['live', 'Live bus tracking', 'bi-broadcast'], ['attendance', "Today's attendance", 'bi-clipboard-check'],
      ['pickup', 'Pickup & drop', 'bi-arrow-left-right'], ['sensor', 'Transportation activity', 'bi-broadcast-pin'],
      ['history', 'Travel history', 'bi-clock-history'],
    ];
    document.getElementById('sp-body').innerHTML = `
      <div class="row row-cols-2 row-cols-md-3 row-cols-xl-6 g-2 mb-3">
        ${cards.map(([icon, label, value, note]) => `
          <div class="col"><div class="card h-100 border-0 shadow-sm"><div class="card-body p-2">
            <div class="small text-muted"><i class="bi ${icon} me-1"></i>${esc(label)}</div>
            <div class="fw-semibold text-truncate" title="${esc(value)}">${esc(value)}</div>
            <div class="small text-muted text-truncate">${esc(note || '')}</div>
          </div></div></div>`).join('')}
      </div>
      <ul class="nav nav-pills flex-nowrap overflow-auto mb-3 sp-tabs" role="tablist">
        ${tabs.map(([key, label, icon]) => `<li class="nav-item" role="presentation"><button class="nav-link text-nowrap${key === profile.activeTab ? ' active' : ''}" data-bs-toggle="pill" data-bs-target="#sp-tab-${key}" data-sp-tab="${key}" type="button" role="tab"><i class="bi ${icon} me-1"></i>${label}</button></li>`).join('')}
      </ul>
      <div class="tab-content">
        ${tabs.map(([key]) => `<div class="tab-pane fade${key === profile.activeTab ? ' show active' : ''}" id="sp-tab-${key}" role="tabpanel"></div>`).join('')}
      </div>`;

    renderOverview(); renderPersonal(); renderParents(); renderBus(); renderLive(); renderAttendance(); renderPickup(); renderSensor();
    document.getElementById('sp-tab-history').innerHTML = historyShell();
    wireHistory();

    document.querySelectorAll('[data-sp-tab]').forEach((button) => button.addEventListener('shown.bs.tab', () => {
      profile.activeTab = button.dataset.spTab;
      activateTab(profile.activeTab);
    }));
    activateTab(profile.activeTab);
  }

  function activateTab(key) {
    if (key === 'bus') drawRouteMap();
    if (key === 'live') drawLiveMap();
    if (key === 'history' && !history_.loaded) loadHistory();
    Object.values(profile.maps).forEach((map) => map && setTimeout(() => map.invalidateSize(), 50));
  }

  function card(title, body, extraClass = '') {
    return `<div class="card border-0 shadow-sm h-100 ${extraClass}"><div class="card-body"><h3 class="h6 mb-3">${title}</h3>${body}</div></div>`;
  }

  function independentStatuses() {
    const p = profile.data;
    const morning = p.trips_today.morning;
    const att = p.attendance_today.status;
    const boarding = morning?.boarded_at ? badge('Completed', 'success') : morning?.status === 'MISSED' ? badge('Missed', 'danger') : badge('Not yet boarded', 'secondary');
    const atSchool = morning?.dropped_at ? `${badge('Dropped at school', 'info')} <span class="small text-muted">${fmtTime(morning.dropped_at)}</span>` : badge('Not arrived by bus', 'secondary');
    const confirmed = (att === 'PRESENT' || att === 'LATE') ? badge('Confirmed by attendance', 'success') : att === 'NOT_MARKED' ? badge('Awaiting attendance', 'secondary') : badge('Not at school', 'danger');
    return dl([
      ['Student attendance', attendanceBadge(att)],
      ['Bus boarding', boarding],
      ['Bus drop at school', atSchool],
      ['School arrival', confirmed],
    ]) + '<div class="small text-muted mt-2"><i class="bi bi-info-circle me-1"></i>School attendance and bus boarding are tracked separately. Boarding the bus does not mark a student present.</div>';
  }

  function renderOverview() {
    const p = profile.data;
    const ps = p.parent_summary;
    const t = p.transport;
    document.getElementById('sp-tab-overview').innerHTML = `
      <div class="row g-3">
        <div class="col-lg-4">${card('Today at a glance', independentStatuses())}</div>
        <div class="col-lg-4">${card('Parent / guardian', dl([
          ['Primary contact', dash(ps.emergency_contact_name)], ['Mobile', dash(ps.emergency_contact_phone)],
          ['Email', dash(ps.parent_email)], ['Address', dash(ps.residential_address)],
        ]))}</div>
        <div class="col-lg-4">${card('Transport', dl([
          ['Bus', t.bus ? `${esc(t.bus.bus_code)} <span class="small text-muted">${esc(t.bus.registration_number)}</span>` : dash(null)],
          ['Route', t.route ? `${esc(t.route.route_code)} · ${esc(t.route.name)}` : dash(null)],
          ['Driver', t.driver ? `${esc(t.driver.full_name)}<div class="small">${dash(t.driver.phone)}</div>` : dash(null)],
          ['Live GPS', p.live.available ? `${badge(p.live.is_stale ? 'Stale' : 'Available', p.live.is_stale ? 'warning' : 'success')} ${p.live.is_simulated ? badge('Simulated', 'warning') : ''}` : badge('Unavailable', 'secondary')],
        ]))}</div>
        <div class="col-12">${card("Today's journey", journeyStepper())}</div>
      </div>`;
  }

  function journeyStepper() {
    const status = profile.data.transport_status;
    if (status === 'NOT_ASSIGNED') return emptyBlock('bi-signpost', 'No bus is assigned. Assign a route in the <strong>Bus &amp; route</strong> tab.');
    if (status === 'NOT_TRAVELLING') return emptyBlock('bi-house', 'The student is marked absent or on leave today, so no bus journey is expected.');
    if (status === 'MISSED_PICKUP') return `<div class="alert alert-danger mb-0"><i class="bi bi-exclamation-octagon me-1"></i>The morning pickup was missed today.</div>`;
    const reached = JOURNEY_STEPS.findIndex(([key]) => key === status);
    return `<ol class="sp-stepper list-unstyled d-flex flex-wrap gap-2 mb-0">${JOURNEY_STEPS.map(([key, label], index) => {
      const state = index < reached ? 'done' : index === reached ? 'current' : 'todo';
      return `<li class="sp-step sp-step-${state}"><span class="sp-step-dot">${state === 'done' ? '<i class="bi bi-check"></i>' : index + 1}</span>${label}</li>`;
    }).join('')}</ol>`;
  }

  function renderPersonal() {
    const s = profile.data.personal;
    const gender = { MALE: 'Male', FEMALE: 'Female', OTHER: 'Other' }[s.gender] || null;
    document.getElementById('sp-tab-personal').innerHTML = card('Personal information', `
      <div class="d-flex gap-3 align-items-start flex-wrap">
        ${avatar(s.photo_url, s.name, 96)}
        <div class="flex-grow-1">${dl([
          ['Student name', esc(s.name)], ['Student ID', esc(s.student_code)], ['Admission number', esc(s.admission_number)],
          ['Date of birth', s.date_of_birth ? esc(fmtDate(s.date_of_birth)) : dash(null)], ['Gender', dash(gender)],
          ['Class', esc(s.class_name)], ['Section', esc(s.section)], ['Roll number', dash(s.roll_number)],
          ['School', dash(s.school_name)], ['Student status', badge(s.status === 'ACTIVE' ? 'Active' : 'Inactive', s.status === 'ACTIVE' ? 'success' : 'secondary')],
        ])}</div>
      </div>`);
  }

  function renderParents() {
    const p = profile.data;
    const ps = p.parent_summary;
    const relation = { FATHER: 'Father', MOTHER: 'Mother', GUARDIAN: 'Guardian', LEGAL_GUARDIAN: 'Legal guardian' };
    const list = p.parents.length ? p.parents.map((parent) => `
      <div class="col-md-6"><div class="border rounded p-3 h-100 bg-body">
        <div class="d-flex justify-content-between align-items-start mb-2">
          <div><div class="fw-semibold">${esc(parent.full_name)}</div><div class="small text-muted">${esc(relation[parent.relationship_type] || parent.relationship_type)}${parent.is_primary ? ' · Primary contact' : ''}</div></div>
          <a class="btn btn-sm btn-outline-primary" href="parents.html?parent=${encodeURIComponent(parent.id)}">Open parent</a>
        </div>
        ${dl([['Mobile', parent.phone ? `<a href="tel:${esc(parent.phone)}">${esc(parent.phone)}</a>` : dash(null)], ['Email', dash(parent.email)], ['Address', dash(parent.address)]])}
      </div></div>`).join('') : `<div class="col-12">${emptyBlock('bi-people', 'No parent or guardian is linked to this student yet. Use <strong>Manage students → No parent · Link</strong> to link one.')}</div>`;
    document.getElementById('sp-tab-parents').innerHTML = `
      <div class="row g-3">
        <div class="col-lg-5">${card('Parent & guardian details', dl([
          ["Father's name", dash(ps.father_name)], ["Mother's name", dash(ps.mother_name)], ['Guardian name', dash(ps.guardian_name)],
          ['Father contact', dash(ps.father_phone)], ['Mother contact', dash(ps.mother_phone)],
          ['Emergency contact', ps.emergency_contact_phone ? `${esc(ps.emergency_contact_phone)} <span class="small text-muted">(${esc(ps.emergency_contact_name)})</span>` : dash(null)],
          ['Parent email', dash(ps.parent_email)], ['Residential address', dash(ps.residential_address)],
        ]) + '<div class="small text-muted mt-2">Emergency contact is the primary linked parent\'s mobile.</div>')}</div>
        <div class="col-lg-7"><div class="row g-3">${list}</div></div>
      </div>`;
  }

  function renderBus() {
    const t = profile.data.transport;
    const a = t.assignment;
    const details = a ? dl([
      ['Assigned bus number', t.bus ? esc(t.bus.bus_code) : dash(null)], ['Bus registration', t.bus ? esc(t.bus.registration_number) : dash(null)],
      ['Route number', t.route ? `${esc(t.route.route_code)} · ${esc(t.route.name)}` : dash(null)],
      ['Driver name', t.driver ? esc(t.driver.full_name) : dash(null)], ['Driver contact', t.driver ? dash(t.driver.phone) : dash(null)],
      ['Attendant', t.route ? `${dash(t.route.attendant_name)}${t.route.attendant_phone ? `<div class="small">${esc(t.route.attendant_phone)}</div>` : ''}` : dash(null)],
      ['Assigned bus stop', dash(a.stop_name)], ['Morning pickup location', dash(a.pickup_location)], ['Scheduled pickup time', dash(a.pickup_time)],
      ['Evening drop location', dash(a.drop_location)], ['Scheduled drop time', dash(a.drop_time)],
      ['Route timings', t.route ? `Start ${dash(t.route.morning_start_time)} · School ${dash(t.route.school_arrival_time)} · Return ${dash(t.route.evening_departure_time)}` : dash(null)],
    ]) : emptyBlock('bi-signpost', 'This student is not assigned to any bus route yet.');
    document.getElementById('sp-tab-bus').innerHTML = `
      <div class="row g-3">
        <div class="col-lg-5">${card('Bus & route details', details)}
          <div class="mt-3">${card(a ? 'Change route assignment' : 'Assign a route', assignmentForm(a))}</div>
        </div>
        <div class="col-lg-7">${card(`Route stops${t.route_stops.length ? ` <span class="badge text-bg-light">${t.route_stops.length}</span>` : ''}`,
          t.route_stops.length ? '<div id="sp-route-map" class="sp-map"></div><div class="small text-muted mt-2"><i class="bi bi-house-door-fill text-success"></i> this student\'s stop · numbered circles are other stops in pickup order.</div>'
            : emptyBlock('bi-map', 'No stop coordinates on this route yet.'))}</div>
      </div>`;
    wireAssignmentForm();
  }

  function assignmentForm(a) {
    return `
      <form id="sp-assign-form" class="row g-2" novalidate>
        <div class="col-12"><label class="form-label small" for="sp-route">Route</label><select class="form-select" id="sp-route" required><option value="">Loading routes…</option></select><div class="invalid-feedback">Select a route.</div></div>
        <div class="col-12"><label class="form-label small" for="sp-stop">Stop name</label><input class="form-control" id="sp-stop" maxlength="200" value="${esc(a?.stop_name || '')}" placeholder="e.g. HSR Layout 7th Cross"></div>
        <div class="col-6"><label class="form-label small" for="sp-pickup-time">Pickup time</label><input class="form-control" id="sp-pickup-time" type="time" value="${esc(a?.pickup_time || '')}"></div>
        <div class="col-6"><label class="form-label small" for="sp-drop-time">Drop time</label><input class="form-control" id="sp-drop-time" type="time" value="${esc(a?.drop_time || '')}"></div>
        <div class="col-12 small text-muted">Pickup and drop locations default to the primary parent's address and coordinates.</div>
        <div class="col-12 d-flex gap-2"><button class="btn btn-primary flex-grow-1" type="submit">Save assignment</button>${a ? '<button class="btn btn-outline-danger" type="button" id="sp-unassign">Remove</button>' : ''}</div>
        <div class="col-12"><div class="alert py-2 mb-0" id="sp-assign-msg" hidden></div></div>
      </form>`;
  }

  async function wireAssignmentForm() {
    const form = document.getElementById('sp-assign-form');
    const select = document.getElementById('sp-route');
    const message = document.getElementById('sp-assign-msg');
    const show = (kind, text) => { message.className = `alert alert-${kind} py-2 mb-0`; message.textContent = text; message.hidden = false; };
    try {
      if (!routesCache) routesCache = (await api.request('/transport-routes')).data.items;
      select.innerHTML = '<option value="">Select route</option>' + routesCache.map((route) =>
        `<option value="${route.id}">${esc(route.route_code)} · ${esc(route.name)}${route.bus_code ? ` · Bus ${esc(route.bus_code)}` : ''} (${route.student_count} students)</option>`).join('');
      select.value = profile.data.transport.assignment?.route_id || '';
      if (!routesCache.length) show('warning', 'No transport routes exist yet.');
    } catch (err) {
      select.innerHTML = '<option value="">Routes unavailable</option>';
      show('danger', errorText(err));
    }
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!form.checkValidity()) { form.classList.add('was-validated'); return; }
      const body = { route_id: select.value };
      const stop = document.getElementById('sp-stop').value.trim();
      const pickup = document.getElementById('sp-pickup-time').value;
      const drop = document.getElementById('sp-drop-time').value;
      if (stop) body.stop_name = stop;
      if (pickup) body.pickup_time = pickup;
      if (drop) body.drop_time = drop;
      try {
        await api.request(`/students/${profile.id}/transport-assignment`, { method: 'PUT', body });
        routesCache = null;
        profile.activeTab = 'bus';
        await loadProfile();
      } catch (err) { show('danger', errorText(err)); }
    });
    document.getElementById('sp-unassign')?.addEventListener('click', async () => {
      if (!window.confirm('Remove this student from their bus route?')) return;
      try {
        await api.request(`/students/${profile.id}/transport-assignment`, { method: 'DELETE' });
        routesCache = null;
        profile.activeTab = 'bus';
        await loadProfile();
      } catch (err) { show('danger', errorText(err)); }
    });
  }

  function drawRouteMap() {
    const element = document.getElementById('sp-route-map');
    if (!element || profile.maps.route || typeof L === 'undefined') return;
    const stops = profile.data.transport.route_stops;
    const map = newMap(element, [stops[0].latitude, stops[0].longitude], 12);
    const points = stops.map((stop) => [stop.latitude, stop.longitude]);
    L.polyline(points, { color: '#2563eb', weight: 3, opacity: 0.6, dashArray: '6 6' }).addTo(map);
    stops.forEach((stop, index) => {
      const label = `<strong>${esc(stop.stop_name)}</strong>${stop.pickup_time ? `<br>Pickup ${esc(stop.pickup_time)}` : ''}`;
      if (stop.is_this_student) L.marker([stop.latitude, stop.longitude], { icon: homeIcon(), zIndexOffset: 1000 }).addTo(map).bindPopup(label + '<br><em>This student</em>');
      else L.marker([stop.latitude, stop.longitude], { icon: L.divIcon({ className: 'sp-stop-icon', html: String(index + 1), iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(map).bindPopup(label);
    });
    map.fitBounds(L.latLngBounds(points).pad(0.15));
    profile.maps.route = map;
  }

  function renderLive() {
    const live = profile.data.live;
    const morning = profile.data.trips_today.morning;
    const evening = profile.data.trips_today.evening;
    const boardedText = live.student_boarded
      ? `${badge('On board', 'primary')}${live.boarded_assigned_bus === false ? ` ${badge(`Boarded a different bus (${live.boarded_bus_code})`, 'danger')}` : ''}`
      : (evening?.dropped_at || morning?.dropped_at) ? badge('Off the bus', 'success') : badge('Not on board', 'secondary');
    const info = dl([
      ['Current bus', live.bus_code ? `${esc(live.bus_code)} <span class="small text-muted">${esc(live.bus_registration || '')}</span>` : dash(null)],
      ['Driver', profile.data.transport.driver ? `${esc(profile.data.transport.driver.full_name)} · ${dash(profile.data.transport.driver.phone)}` : dash(null)],
      ['Route', profile.data.transport.route ? esc(profile.data.transport.route.route_code) : dash(null)],
      ['Student boarding status', boardedText],
      ['Current location', live.location ? `${live.location.latitude.toFixed(5)}, ${live.location.longitude.toFixed(5)}` : dash(null)],
      ['Speed', live.speed_kmh !== null && live.speed_kmh !== undefined ? `${Math.round(live.speed_kmh)} km/h` : dash(null)],
      ['Last GPS update', live.gps_timestamp ? `${esc(fmtDateTime(live.gps_timestamp))}${live.is_stale ? ` ${badge('Stale', 'warning')}` : ''}` : dash(null)],
      ['Next stop', live.next_stop ? esc(live.next_stop.name) : dash(null)],
      ['Estimated arrival', live.eta_minutes ? `~${live.eta_minutes} min <span class="small text-muted">(${live.distance_km} km)</span>` : '<span class="text-muted">Unavailable</span>'],
    ]);
    const banner = !live.available
      ? `<div class="alert alert-secondary"><i class="bi bi-broadcast-pin me-1"></i><strong>GPS data unavailable.</strong> ${esc(live.reason || '')}</div>`
      : live.is_simulated ? `<div class="alert alert-warning py-2"><i class="bi bi-exclamation-triangle me-1"></i>This location comes from the <strong>${esc(live.source)}</strong> source, not a real GPS device.</div>` : '';
    document.getElementById('sp-tab-live').innerHTML = `
      ${banner}
      <div class="row g-3">
        <div class="col-lg-5">${card('Current bus information', info + (live.eta_basis ? `<div class="small text-muted mt-2">ETA: ${esc(live.eta_basis)}.</div>` : ''))}</div>
        <div class="col-lg-7">${card('Live map <button type="button" class="btn btn-sm btn-outline-primary float-end" id="sp-live-refresh"><i class="bi bi-arrow-clockwise me-1"></i>Refresh</button>',
          live.available ? '<div id="sp-live-map" class="sp-map"></div>' : emptyBlock('bi-geo', 'No live location to show. The map appears as soon as this bus sends GPS data.'))}</div>
      </div>`;
    document.getElementById('sp-live-refresh').addEventListener('click', async () => { profile.activeTab = 'live'; await loadProfile(); });
  }

  function drawLiveMap() {
    const element = document.getElementById('sp-live-map');
    const live = profile.data.live;
    if (!element || profile.maps.live || !live.available || typeof L === 'undefined') return;
    const bus = [live.location.latitude, live.location.longitude];
    const map = newMap(element, bus, 14);
    L.marker(bus, { icon: busIcon(), zIndexOffset: 1000 }).addTo(map).bindPopup(`<strong>Bus ${esc(live.bus_code)}</strong><br>${esc(fmtDateTime(live.gps_timestamp))}`).openPopup();
    const points = [bus];
    const stops = profile.data.transport.route_stops;
    if (stops.length) L.polyline(stops.map((s) => [s.latitude, s.longitude]), { color: '#2563eb', weight: 3, opacity: 0.4, dashArray: '6 6' }).addTo(map);
    if (live.next_stop && live.next_stop.latitude !== null) {
      const stop = [live.next_stop.latitude, live.next_stop.longitude];
      L.marker(stop, { icon: homeIcon() }).addTo(map).bindPopup(esc(live.next_stop.name));
      points.push(stop);
    }
    if (points.length > 1) map.fitBounds(L.latLngBounds(points).pad(0.3));
    profile.maps.live = map;
  }

  function renderAttendance() {
    const p = profile.data;
    const att = p.attendance_today;
    const today = p.today;
    const sourceLabel = { MANUAL: 'Marked manually by admin', SEED: 'Synthetic demo record', RFID: 'RFID gate' }[att.source] || att.source;
    document.getElementById('sp-tab-attendance').innerHTML = `
      <div class="row g-3">
        <div class="col-lg-6">${card("Today's attendance", dl([
          ['Date', esc(fmtDate(att.date))], ['Attendance status', attendanceBadge(att.status)],
          ['Marked at', att.marked_at ? esc(fmtTime(att.marked_at)) : dash(null)],
          ['School arrival time', att.arrival_time ? esc(fmtTime(att.arrival_time)) : dash(null)],
          ['Attendance source', dash(sourceLabel)], ['Remarks', dash(att.remarks)],
        ]))}</div>
        <div class="col-lg-6">${card('Transport status (tracked separately)', independentStatuses())}</div>
        <div class="col-12">${card(att.status === 'NOT_MARKED' ? 'Mark attendance' : 'Correct attendance', `
          <form id="sp-att-form" class="row g-2 align-items-end" novalidate>
            <div class="col-md-3"><label class="form-label small" for="sp-att-status">Status</label>
              <select class="form-select" id="sp-att-status" required>
                <option value="">Select</option><option value="PRESENT">Present</option><option value="LATE">Late</option><option value="ABSENT">Absent</option><option value="ON_LEAVE">On leave</option>
              </select><div class="invalid-feedback">Select a status.</div></div>
            <div class="col-md-2"><label class="form-label small" for="sp-att-date">Date</label><input class="form-control" type="date" id="sp-att-date" max="${today}" value="${today}" required></div>
            <div class="col-md-2"><label class="form-label small" for="sp-att-arrival">Arrival time</label><input class="form-control" type="time" id="sp-att-arrival"></div>
            <div class="col-md-3"><label class="form-label small" for="sp-att-remarks">Remarks</label><input class="form-control" id="sp-att-remarks" maxlength="300" placeholder="Optional"></div>
            <div class="col-md-2"><button class="btn btn-primary w-100" type="submit">Save</button></div>
            <div class="col-12"><div class="alert py-2 mb-0" id="sp-att-msg" hidden></div></div>
          </form>`)}</div>
      </div>`;
    const form = document.getElementById('sp-att-form');
    const statusSelect = document.getElementById('sp-att-status');
    const arrival = document.getElementById('sp-att-arrival');
    statusSelect.value = att.status !== 'NOT_MARKED' ? att.status : '';
    const syncArrival = () => { arrival.disabled = !['PRESENT', 'LATE'].includes(statusSelect.value); if (arrival.disabled) arrival.value = ''; };
    statusSelect.addEventListener('change', syncArrival);
    syncArrival();
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!form.checkValidity()) { form.classList.add('was-validated'); return; }
      const body = { status: statusSelect.value, attendance_date: document.getElementById('sp-att-date').value };
      if (arrival.value) body.arrival_time = arrival.value;
      const remarks = document.getElementById('sp-att-remarks').value.trim();
      if (remarks) body.remarks = remarks;
      const message = document.getElementById('sp-att-msg');
      try {
        await api.request(`/students/${profile.id}/attendance`, { method: 'PUT', body });
        profile.activeTab = 'attendance';
        history_.loaded = false;
        await loadProfile();
      } catch (err) {
        message.className = 'alert alert-danger py-2 mb-0';
        message.textContent = errorText(err);
        message.hidden = false;
      }
    });
  }

  const SENSOR_STATUS = {
    NOT_YET_BOARDED: 'secondary', ENTRY_DETECTED: 'info', BOARDING_PENDING_VERIFICATION: 'warning', BOARDED: 'primary',
    TRAVELLING: 'primary', UNEXPECTED_BUS: 'danger', EXIT_DETECTED: 'info', DROP_CONFIRMED: 'success',
    BOARDING_CANCELLED: 'secondary', AWAITING_DROP_VERIFICATION: 'warning', SENSOR_VERIFICATION_REQUIRED: 'danger',
  };
  const VERIFY = { CONFIRMED: 'success', MANUAL: 'success', PENDING: 'warning', NEEDS_REVIEW: 'danger', CANCELLED: 'secondary', NOT_VERIFIED: 'light', MANUAL_CANCELLED: 'secondary' };
  const label = (code) => String(code || '').toLowerCase().replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
  const verifyBadge = (value) => (value ? badge(label(value), VERIFY[value] || 'secondary') : '<span class="text-muted">—</span>');

  function renderSensor() {
    const p = profile.data;
    const s = p.sensor_activity;
    const t = p.transport;
    const ps = p.parent_summary;
    const check = (value, good) => badge(label(value), value === good || value === 'CONFIRMED' || value === 'PRESENT' ? 'success' : value === 'PENDING' || value === 'NOT_MARKED' ? 'warning' : value === 'LATE' ? 'warning' : 'secondary');
    const leg = (title, icon, view) => card(`<i class="bi ${icon} me-1"></i>${title}${view.is_simulated ? ' <span class="badge text-bg-warning">Simulated</span>' : ''}`, dl([
      ['Assigned bus', dash(view.assigned_bus || t.bus?.bus_code)],
      ['Actual boarding bus', view.actual_bus ? `${esc(view.actual_bus)}${view.is_unexpected_bus ? ` ${badge('Unexpected bus', 'danger')}` : ''}` : dash(null)],
      ['Actual boarding location', view.boarding_location ? point(view.boarding_location) : dash(null)],
      ['Actual boarding time', view.boarding_time ? esc(fmtDateTime(view.boarding_time)) : dash(null)],
      ['Boarding verification', verifyBadge(view.boarding_verification)],
      ['Journey status', badge(label(view.status), SENSOR_STATUS[view.status] || 'secondary')],
      ['Actual drop location', view.drop_location ? point(view.drop_location) : dash(null)],
      ['Actual drop time', view.drop_time ? esc(fmtDateTime(view.drop_time)) : dash(null)],
      ['Drop verification', verifyBadge(view.drop_verification)],
      ['Door crossings', `${view.entry_count} entr${view.entry_count === 1 ? 'y' : 'ies'}${view.cancelled_count ? ` · ${view.cancelled_count} cancelled parked-bus entr${view.cancelled_count === 1 ? 'y' : 'ies'}` : ''}`],
    ]) + (view.note ? `<div class="small text-muted mt-2"><i class="bi bi-info-circle me-1"></i>${esc(view.note)}</div>` : ''));
    const events = s.events.length ? `<div class="table-responsive sp-hist-scroll"><table class="table table-sm align-middle mb-0">
      <thead><tr><th>Time</th><th>Event</th><th>Bus</th><th>Status</th><th>Source</th></tr></thead>
      <tbody>${s.events.map((e) => `<tr><td class="text-nowrap">${esc(fmtTime(e.time))}</td><td>${esc(label(e.event_type))}</td><td>${dash(e.bus_code)}</td>
        <td class="small">${esc(label(e.status))}</td><td class="small">${esc(label(e.source))}${e.is_simulated ? ' <span class="badge text-bg-warning">Sim</span>' : ''}${e.is_late_sync ? ' <span class="badge text-bg-light border">Synced late</span>' : ''}</td></tr>`).join('')}</tbody>
      </table></div>` : emptyBlock('bi-broadcast', 'No RFID / IR activity for this student today.');
    document.getElementById('sp-tab-sensor').innerHTML = `
      <div class="alert alert-light border small py-2"><i class="bi bi-shield-check me-1"></i>Boarding is confirmed only after the bus departure is verified (ignition, sustained movement, distance and parking geofence). Entering and leaving a parked bus is recorded as a cancelled entry, not a journey.</div>
      <div class="row g-3">
        <div class="col-lg-4">${card('Student & assigned transport', dl([
          ['Student', `${esc(p.personal.name)} <span class="small text-muted">${esc(p.personal.student_code)}</span>`],
          ['Class / section', `${esc(p.personal.class_name)} – ${esc(p.personal.section)}`],
          ['Parent', ps.emergency_contact_name ? `${esc(ps.emergency_contact_name)} · ${dash(ps.emergency_contact_phone)}` : dash(null)],
          ['Assigned bus', dash(t.bus?.bus_code)], ['Assigned route', t.route ? esc(t.route.route_code) : dash(null)],
          ['Assigned driver', dash(t.driver?.full_name)], ['Scheduled pickup point', dash(t.assignment?.stop_name || t.assignment?.pickup_location)],
          ['Scheduled drop point', dash(t.assignment?.drop_location)],
          ['Current sensor status', badge(s.current_status_label, SENSOR_STATUS[s.current_status] || 'secondary')],
        ]))}</div>
        <div class="col-lg-4">${leg('Morning trip (actual)', 'bi-sunrise', s.morning)}</div>
        <div class="col-lg-4">${leg('Evening trip (actual)', 'bi-sunset', s.evening)}</div>
        <div class="col-lg-4">${card("Today's attendance (separate records)", dl([
          ['School attendance', check(s.checks.school_attendance, 'PRESENT')], ['Bus boarding', check(s.checks.bus_boarding, 'CONFIRMED')],
          ['School arrival', check(s.checks.school_arrival, 'CONFIRMED')], ['Home drop', check(s.checks.home_drop, 'CONFIRMED')],
        ]) + '<div class="small text-muted mt-2">Boarding a bus never marks a student present at school.</div>')}</div>
        <div class="col-lg-8">${card(`Sensor timeline today <a class="btn btn-sm btn-outline-primary float-end" href="monitoring.html?tab=events&student=${encodeURIComponent(p.personal.id)}">Open in Transport Monitoring</a>`, events)}</div>
      </div>`;
  }

  function point(pt) {
    return pt ? `<a href="https://www.openstreetmap.org/?mlat=${pt.latitude}&mlon=${pt.longitude}#map=17/${pt.latitude}/${pt.longitude}" target="_blank" rel="noopener">${pt.latitude.toFixed(5)}, ${pt.longitude.toFixed(5)}</a>` : '';
  }

  function renderPickup() {
    const p = profile.data;
    const a = p.transport.assignment;
    const m = p.trips_today.morning;
    const e = p.trips_today.evening;
    const att = p.attendance_today;
    const busFor = (trip) => trip?.bus_code || p.transport.bus?.bus_code || null;
    const at = (iso) => (iso ? esc(fmtDateTime(iso)) : '<span class="text-muted">Not recorded</span>');
    const morningStatus = m?.boarded_at ? badge('Boarded', 'success') : m?.status === 'MISSED' ? badge('Missed', 'danger') : badge('Not yet boarded', 'secondary');
    const dropStatus = e?.dropped_at ? badge('Dropped at home', 'success') : e?.boarded_at ? badge('On return journey', 'primary') : e?.status === 'MISSED' ? badge('Not travelled by bus', 'warning') : badge('Pending', 'secondary');
    const handover = e?.dropped_at
      ? (e.handover_confirmed ? `${badge('Confirmed', 'success')} <span class="small">${esc(e.handover_to || '')} · ${esc(fmtTime(e.handover_at))}</span>`
        : `${badge('Not confirmed', 'danger')} <button type="button" class="btn btn-sm btn-outline-success ms-1" id="sp-handover-btn">Confirm handover</button>`)
      : '<span class="text-muted">After drop</span>';
    document.getElementById('sp-tab-pickup').innerHTML = `
      <div class="mb-3">${card("Today's journey", journeyStepper())}</div>
      <div class="row g-3">
        <div class="col-lg-4">${card('<i class="bi bi-sunrise me-1"></i>Morning pickup', dl([
          ['Assigned pickup point', dash(a?.stop_name || a?.pickup_location)], ['Scheduled pickup time', dash(a?.pickup_time)],
          ['Actual boarding location', m?.boarding_location ? point(m.boarding_location) : '<span class="text-muted">Not recorded</span>'],
          ['Actual boarding date & time', at(m?.boarded_at)], ['Bus number', dash(busFor(m))], ['Boarding status', morningStatus],
        ]))}</div>
        <div class="col-lg-4">${card('<i class="bi bi-building me-1"></i>School arrival', dl([
          ['Dropped at school by bus', at(m?.dropped_at)],
          ['School arrival status', att.status === 'PRESENT' || att.status === 'LATE' ? badge(att.status === 'LATE' ? 'Arrived late' : 'Arrived', att.status === 'LATE' ? 'warning' : 'success') : att.status === 'NOT_MARKED' ? badge('Not confirmed yet', 'secondary') : badge('Not at school', 'danger')],
          ['Actual school arrival time', att.arrival_time ? esc(fmtTime(att.arrival_time)) : '<span class="text-muted">Not recorded</span>'],
          ['Attendance confirmation', attendanceBadge(att.status)],
        ]))}</div>
        <div class="col-lg-4">${card('<i class="bi bi-sunset me-1"></i>Evening drop', dl([
          ['Assigned drop location', dash(a?.drop_location)], ['Scheduled drop time', dash(a?.drop_time)],
          ['Actual drop location', e?.drop_point ? point(e.drop_point) : '<span class="text-muted">Not recorded</span>'],
          ['Actual drop date & time', at(e?.dropped_at)], ['Parent/guardian handover', handover], ['Drop status', dropStatus],
        ]))}</div>
      </div>
      <div class="alert py-2 mt-3" id="sp-handover-msg" hidden></div>`;
    document.getElementById('sp-handover-btn')?.addEventListener('click', () => confirmHandover(e.id, 'pickup'));
  }

  async function confirmHandover(tripId, returnTab) {
    const name = window.prompt('Handed over to (parent/guardian name):', profile.data.parent_summary.emergency_contact_name || '');
    if (!name || name.trim().length < 2) return;
    try {
      await api.request(`/students/${profile.id}/trips/${tripId}/handover`, { method: 'POST', body: { handover_to: name.trim() } });
      profile.activeTab = returnTab;
      history_.loaded = false;
      await loadProfile();
    } catch (err) {
      const box = document.getElementById('sp-handover-msg') || document.getElementById('sp-hist-error');
      if (box) { box.className = 'alert alert-danger py-2 mt-3'; box.textContent = errorText(err); box.hidden = false; }
    }
  }

  // ---------- travel history ----------
  function historyShell() {
    return `
      <div class="card border-0 shadow-sm"><div class="card-body">
        <form id="sp-hist-form" class="row g-2 align-items-end mb-3">
          <div class="col-md-3"><label class="form-label small" for="sp-hist-range">Period</label>
            <select class="form-select" id="sp-hist-range">
              <option value="all">All history</option><option value="today">Today</option><option value="yesterday">Yesterday</option>
              <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="custom">Custom range…</option>
            </select></div>
          <div class="col-6 col-md-2"><label class="form-label small" for="sp-hist-from">From</label><input type="date" class="form-control" id="sp-hist-from"></div>
          <div class="col-6 col-md-2"><label class="form-label small" for="sp-hist-to">To</label><input type="date" class="form-control" id="sp-hist-to"></div>
          <div class="col-4 col-md-1"><label class="form-label small" for="sp-hist-bus">Bus</label><select class="form-select" id="sp-hist-bus"><option value="">All</option></select></div>
          <div class="col-4 col-md-2"><label class="form-label small" for="sp-hist-dir">Trip</label><select class="form-select" id="sp-hist-dir"><option value="">Morning &amp; evening</option><option value="MORNING">Morning only</option><option value="EVENING">Evening only</option></select></div>
          <div class="col-4 col-md-2"><label class="form-label small" for="sp-hist-exc">Exceptions</label><select class="form-select" id="sp-hist-exc"><option value="">All trips</option><option value="missed_boarding">Missed boarding</option><option value="missing_drop_confirmation">Missing drop confirmation</option></select></div>
        </form>
        <div class="d-flex flex-wrap gap-2 small mb-2" id="sp-hist-summary"></div>
        <div id="sp-hist-error" class="alert alert-danger py-2" hidden></div>
        <div class="table-responsive sp-hist-scroll">
          <table class="table table-sm table-hover align-middle mb-0">
            <thead><tr><th>Date</th><th>Trip</th><th>Bus number</th><th>Pickup location</th><th>Boarding time</th><th>Drop location</th><th>Drop time</th><th>Trip status</th></tr></thead>
            <tbody id="sp-hist-body"></tbody>
          </table>
        </div>
        <nav class="d-flex align-items-center gap-2 mt-2" aria-label="Travel history pages">
          <span class="small text-muted me-auto" id="sp-hist-page"></span>
          <div class="btn-group btn-group-sm"><button type="button" class="btn btn-outline-primary" id="sp-hist-prev">Prev</button><button type="button" class="btn btn-outline-primary" id="sp-hist-next">Next</button></div>
        </nav>
      </div></div>`;
  }

  function wireHistory() {
    const today = profile.data.today;
    const range = document.getElementById('sp-hist-range');
    const from = document.getElementById('sp-hist-from');
    const to = document.getElementById('sp-hist-to');
    from.max = today; to.max = today;
    range.value = history_.range;
    from.value = history_.date_from; to.value = history_.date_to;
    document.getElementById('sp-hist-dir').value = history_.direction;
    document.getElementById('sp-hist-exc').value = history_.exception;
    const applyRange = () => {
      history_.range = range.value;
      const presets = { today: [today, today], yesterday: [shiftDate(today, -1), shiftDate(today, -1)], 7: [shiftDate(today, -6), today], 30: [shiftDate(today, -29), today], all: ['', ''] };
      if (presets[range.value]) [from.value, to.value] = presets[range.value];
      history_.date_from = from.value; history_.date_to = to.value;
      history_.page = 1;
      loadHistory();
    };
    range.addEventListener('change', applyRange);
    [from, to].forEach((input) => input.addEventListener('change', () => {
      range.value = 'custom'; history_.range = 'custom';
      history_.date_from = from.value; history_.date_to = to.value; history_.page = 1; loadHistory();
    }));
    [['sp-hist-bus', 'bus_code'], ['sp-hist-dir', 'direction'], ['sp-hist-exc', 'exception']].forEach(([id, key]) =>
      document.getElementById(id).addEventListener('change', (event) => { history_[key] = event.target.value; history_.page = 1; loadHistory(); }));
    document.getElementById('sp-hist-prev').addEventListener('click', () => { history_.page = Math.max(1, history_.page - 1); loadHistory(); });
    document.getElementById('sp-hist-next').addEventListener('click', () => { history_.page += 1; loadHistory(); });
    document.getElementById('sp-hist-body').addEventListener('click', (event) => {
      const button = event.target.closest('[data-handover]');
      if (button) { event.stopPropagation(); confirmHandover(button.dataset.handover, 'history'); return; }
      const row = event.target.closest('.sp-trip-row');
      if (!row) return;
      const detail = row.nextElementSibling;
      detail.hidden = !detail.hidden;
      row.setAttribute('aria-expanded', String(!detail.hidden));
    });
    history_.loaded = false;
  }

  async function loadHistory() {
    history_.loaded = true;
    const body = document.getElementById('sp-hist-body');
    const error = document.getElementById('sp-hist-error');
    if (!body) return;
    error.hidden = true;
    body.innerHTML = `<tr><td colspan="8">${loadingBlock('Loading travel history…')}</td></tr>`;
    const params = new URLSearchParams({ page: history_.page, size: history_.size });
    ['date_from', 'date_to', 'bus_code', 'direction', 'exception'].forEach((key) => { if (history_[key]) params.set(key, history_[key]); });
    try {
      const { data } = await api.request(`/students/${profile.id}/trips?${params.toString()}`);
      const busSelect = document.getElementById('sp-hist-bus');
      if (busSelect.options.length === 1) {
        busSelect.insertAdjacentHTML('beforeend', data.bus_codes.map((code) => `<option value="${esc(code)}">${esc(code)}</option>`).join(''));
        busSelect.value = history_.bus_code;
      }
      renderHistory(data);
    } catch (err) {
      body.innerHTML = '';
      error.textContent = `Could not load travel history: ${errorText(err)}`;
      error.hidden = false;
    }
  }

  function renderHistory(data) {
    const body = document.getElementById('sp-hist-body');
    const start = data.total ? (data.page - 1) * data.size + 1 : 0;
    document.getElementById('sp-hist-page').textContent = data.total ? `Showing ${start}–${Math.min(data.page * data.size, data.total)} of ${data.total} trips` : '';
    document.getElementById('sp-hist-prev').disabled = data.page <= 1;
    document.getElementById('sp-hist-next').disabled = !data.has_next;
    document.getElementById('sp-hist-summary').innerHTML = `
      <span class="badge text-bg-light border">${data.total} trip${data.total === 1 ? '' : 's'}</span>
      <span class="badge text-bg-danger">${data.exceptions.missed_boarding} missed boarding</span>
      <span class="badge text-bg-warning">${data.exceptions.missing_drop_confirmation} missing drop confirmation</span>
      ${data.items.some((item) => item.source === 'SEED') ? '<span class="badge text-bg-secondary">Includes synthetic demo records</span>' : ''}`;
    if (!data.items.length) {
      body.innerHTML = `<tr><td colspan="8">${emptyBlock('bi-calendar-x', 'No travel records for the selected filters.')}</td></tr>`;
      return;
    }
    const relative = (isoDate) => (isoDate === data.today ? ' <span class="badge text-bg-primary">Today</span>' : isoDate === shiftDate(data.today, -1) ? ' <span class="badge text-bg-light border">Yesterday</span>' : '');
    body.innerHTML = data.items.map((trip) => {
      const flags = `${trip.missed_boarding ? ' <span class="badge text-bg-danger">Missed boarding</span>' : ''}${trip.missing_drop_confirmation ? ' <span class="badge text-bg-warning">Drop not confirmed</span>' : ''}`;
      return `
      <tr class="sp-trip-row${trip.missed_boarding || trip.missing_drop_confirmation ? ' table-warning' : ''}" role="button" tabindex="0" aria-expanded="false">
        <td class="text-nowrap">${esc(fmtDate(trip.trip_date))}${relative(trip.trip_date)}</td>
        <td>${trip.direction === 'MORNING' ? '<i class="bi bi-sunrise text-warning"></i> Morning' : '<i class="bi bi-sunset text-primary"></i> Evening'}</td>
        <td>${dash(trip.bus_code)}</td>
        <td class="sp-ellipsis" title="${esc(trip.pickup_location || '')}">${dash(trip.pickup_location)}</td>
        <td class="text-nowrap">${trip.boarded_at ? esc(fmtTime(trip.boarded_at)) : '<span class="text-muted">—</span>'}</td>
        <td class="sp-ellipsis" title="${esc(trip.drop_location || '')}">${dash(trip.drop_location)}</td>
        <td class="text-nowrap">${trip.dropped_at ? esc(fmtTime(trip.dropped_at)) : '<span class="text-muted">—</span>'}</td>
        <td>${tripBadge(trip.status)}${flags}</td>
      </tr>
      <tr class="sp-trip-detail" hidden><td colspan="8" class="bg-body-tertiary">
        <div class="row g-3 small p-2">
          <div class="col-md-4">${dl([['Date', esc(fmtDate(trip.trip_date))], ['Direction', esc(trip.direction)], ['Route', dash(trip.route_code)], ['Bus', `${dash(trip.bus_code)} <span class="text-muted">${esc(trip.bus_registration || '')}</span>`], ['Scheduled time', dash(trip.scheduled_time)]])}</div>
          <div class="col-md-4">${dl([['Pickup location', dash(trip.pickup_location)], ['Boarded at', trip.boarded_at ? esc(fmtDateTime(trip.boarded_at)) : dash(null)], ['Boarding GPS', trip.boarding_location ? point(trip.boarding_location) : dash(null)]])}</div>
          <div class="col-md-4">${dl([['Drop location', dash(trip.drop_location)], ['Dropped at', trip.dropped_at ? esc(fmtDateTime(trip.dropped_at)) : dash(null)], ['Drop GPS', trip.drop_point ? point(trip.drop_point) : dash(null)],
            ['Handover', trip.direction === 'EVENING' ? (trip.handover_confirmed ? `${badge('Confirmed', 'success')} ${esc(trip.handover_to || '')} · ${esc(fmtTime(trip.handover_at))}` : trip.dropped_at ? `${badge('Not confirmed', 'danger')} <button type="button" class="btn btn-sm btn-outline-success ms-1" data-handover="${trip.id}">Confirm</button>` : dash(null)) : '<span class="text-muted">n/a (school drop)</span>'],
            ['Record source', esc({ RFID: 'RFID scan', SEED: 'Synthetic demo record', MANUAL: 'Manual' }[trip.source] || trip.source)]])}</div>
        </div>
      </td></tr>`;
    }).join('');
  }

  // ---------- entry points ----------
  window.SafeRouteStudentProfile = { open: openProfile };

  const initial = new URLSearchParams(window.location.search);
  if (initial.get('view') === 'search') {
    search.q = initial.get('q') || '';
    search.filter = initial.get('filter') || '';
    search.class_name = initial.get('class_name') || '';
    search.section = initial.get('section') || '';
    search.bus_code = initial.get('bus_code') || '';
    search.route_code = initial.get('route_code') || '';
    els.q.value = search.q;
    els.filter.value = search.filter;
    bootstrap.Tab.getOrCreateInstance(document.getElementById('search-tab')).show();
  }
  if (initial.get('student')) openProfile(initial.get('student'));
})();
