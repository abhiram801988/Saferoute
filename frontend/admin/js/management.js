(function () {
  const api = window.SafeRouteApi;
  const entity = document.body.dataset.entity || '';
  const alertBox = document.getElementById('management-alert');
  const tableBody = document.getElementById('entity-table-body');
  const form = document.getElementById('entity-form');
  const refreshButton = document.getElementById('refresh-button');
  const spinner = document.getElementById('refresh-spinner');
  const refreshIcon = document.getElementById('refresh-icon');
  const parentAssignmentForm = document.getElementById('student-parent-form');
  const assignmentStudentSelect = document.getElementById('assignment_student_id');
  const assignmentParentSelect = document.getElementById('assignment_parent_id');

  if (!api || !entity || !form || !tableBody) return;

  tableBody.closest('.table-responsive')?.classList.add('entity-table-scroll');
  tableBody.closest('[class*="col-lg-"]')?.classList.add('entity-list-column');
  form.closest('[class*="col-lg-"]')?.classList.add('entity-form-column');

  const ENDPOINTS = {
    students: '/students',
    parents: '/parents',
    buses: '/buses',
    drivers: '/drivers',
    studentParentMappings: '/student-parent-mappings',
  };

  const state = {
    students: [],
    parents: [],
    studentParentMappings: [],
    locations: {},
    editing: { entity: null, id: null },
  };

  const stateSelect = entity === 'parents' ? document.getElementById('state') : null;
  const citySelect = entity === 'parents' ? document.getElementById('city') : null;
  const MAP_TILE_URL = '/api/v1/parent/map-tile/{z}/{x}/{y}.png';
  const RELATIONSHIP_OPTIONS = [
    ['GUARDIAN', 'Guardian'], ['FATHER', 'Father'], ['MOTHER', 'Mother'], ['LEGAL_GUARDIAN', 'Legal guardian'],
  ];
  let detailMap = null;

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function formatError(err) {
    const details = Array.isArray(err.details)
      ? err.details.map((detail) => (detail.issue ? `${detail.field ? detail.field + ': ' : ''}${detail.issue}` : String(detail))).join('; ')
      : '';
    return details ? `${err.message}. ${details}` : err.message;
  }

  function fillStateSelect(select) {
    if (!select) return;
    select.innerHTML = '<option value="">Select state</option>'
      + Object.keys(state.locations).map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join('');
  }

  function fillCitySelect(select, stateName, selectedCity = '') {
    if (!select) return;
    const cities = Object.keys(state.locations[stateName] || {});
    if (!cities.length) {
      select.innerHTML = '<option value="">Select state first</option>';
      select.disabled = true;
      return;
    }
    select.innerHTML = '<option value="">Select city</option>'
      + cities.map((city) => `<option value="${escapeHtml(city)}">${escapeHtml(city)}</option>`).join('');
    select.disabled = false;
    select.value = cities.includes(selectedCity) ? selectedCity : '';
  }

  function populateCityOptions(stateName, selectedCity = '') {
    fillCitySelect(citySelect, stateName, selectedCity);
  }

  // Precise coordinates when stored; otherwise the approximate centre of the parent's city.
  function resolveParentLocation(parent) {
    if (typeof parent.latitude === 'number' && typeof parent.longitude === 'number') {
      return { lat: parent.latitude, lng: parent.longitude, precise: true };
    }
    const centre = state.locations[parent.state]?.[parent.city];
    if (centre) return { lat: centre[0], lng: centre[1], precise: false };
    return null;
  }

  async function loadLocations() {
    try {
      const { data } = await api.request('/reference/india-locations');
      state.locations = data || {};
      fillStateSelect(stateSelect);
    } catch (err) {
      showAlert('danger', `Could not load state/city list: ${err.message}`);
    }
  }

  if (stateSelect) {
    stateSelect.addEventListener('change', () => populateCityOptions(stateSelect.value));
  }

  function ensureDetailModal() {
    if (document.getElementById('entity-detail-modal')) return;

    const modalHtml = `
      <div class="modal fade" id="entity-detail-modal" tabindex="-1" aria-hidden="true">
        <div class="modal-dialog modal-lg modal-dialog-scrollable">
          <div class="modal-content">
            <div class="modal-header">
              <h5 class="modal-title" id="entity-detail-title">Record details</h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body" id="entity-detail-body"></div>
            <div class="modal-footer">
              <button type="button" class="btn btn-outline-secondary" data-bs-dismiss="modal">Close</button>
              <button type="button" class="btn btn-primary" id="entity-detail-edit-btn">Edit</button>
              <button type="button" class="btn btn-outline-danger" id="entity-detail-delete-btn">Delete</button>
            </div>
          </div>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML('beforeend', modalHtml);
    const modal = document.getElementById('entity-detail-modal');
    const instance = new bootstrap.Modal(modal);
    modal.__bsModal = instance;

    document.getElementById('entity-detail-edit-btn').addEventListener('click', async () => {
      const entityType = state.detail?.entity;
      const item = state.detail?.item;
      if (!entityType || !item) return;
      modal.__bsModal.hide();
      prepareEditForm(entityType, item);
    });

    document.getElementById('entity-detail-delete-btn').addEventListener('click', async () => {
      const entityType = state.detail?.entity;
      const item = state.detail?.item;
      if (!entityType || !item) return;
      const ok = window.confirm(`Delete this ${entityType === 'students' ? 'student' : 'parent'}?`);
      if (!ok) return;
      try {
        await api.request(`/${entityType === 'students' ? 'students' : 'parents'}/${item.id}`, { method: 'DELETE' });
        modal.__bsModal.hide();
        showAlert('success', `${entityType === 'students' ? 'Student' : 'Parent'} deleted successfully`);
        await loadItems();
      } catch (err) {
        showAlert('danger', err.message);
      }
    });
  }

  function prepareEditForm(entityType, item) {
    const isStudent = entityType === 'students';
    const targetForm = form;
    const target = isStudent ? item : item;

    targetForm.dataset.editingEntity = entityType;
    targetForm.dataset.editingId = item.id;

    Object.entries(target).forEach(([key, value]) => {
      const field = targetForm.elements.namedItem(key);
      if (!field) return;
      field.value = value ?? '';
    });
    if (entityType === 'parents') populateCityOptions(item.state || '', item.city || '');

    const title = isStudent ? `Edit student: ${target.first_name} ${target.last_name}` : `Edit parent: ${target.full_name}`;
    const submitButton = targetForm.querySelector('button[type="submit"]');
    if (submitButton) submitButton.textContent = 'Save changes';
    window.scrollTo({ top: 0, behavior: 'smooth' });
    showAlert('info', title);
  }

  function resetEditMode() {
    form.dataset.editingEntity = '';
    form.dataset.editingId = '';
    const submitButton = form.querySelector('button[type="submit"]');
    if (submitButton) submitButton.textContent = entity === 'students' ? 'Create student' : 'Create parent';
    form.reset();
  }

  function showAlert(kind, text) {
    alertBox.className = 'alert alert-' + kind;
    alertBox.textContent = text;
    alertBox.hidden = false;
  }

  function clearAlert() {
    alertBox.hidden = true;
    alertBox.textContent = '';
  }

  function serializeForm() {
    const payload = {};
    const elements = Array.from(form.elements).filter((el) => el.name && el.tagName !== 'BUTTON');
    for (const element of elements) {
      let value = element.value;
      if (element.type === 'number') value = value === '' ? null : Number(value);
      if (element.type === 'date') value = value === '' ? null : value;
      if (element.type === 'email' && value === '') value = null;
      if (element.tagName === 'SELECT' && value === '') value = null;
      if (value === null || value === undefined || value === '') {
        if (element.name === 'phone' || element.name === 'email' || element.name === 'student_code' || element.name === 'admission_number' || element.name === 'full_name' || element.name === 'bus_code' || element.name === 'registration_number' || element.name === 'employee_code' || element.name === 'licence_number') {
          payload[element.name] = value;
        }
      } else {
        payload[element.name] = value;
      }
    }
    return payload;
  }

  function isStudentLinked(studentId) {
    return state.studentParentMappings.some((mapping) => mapping.student_id === studentId);
  }

  function updateUnlinkedSummary() {
    if (entity !== 'students') return;
    const heading = tableBody.closest('.card-body')?.querySelector('h2');
    if (!heading) return;
    let badge = document.getElementById('unlinked-summary');
    if (!badge) {
      badge = document.createElement('span');
      badge.id = 'unlinked-summary';
      badge.className = 'badge text-bg-warning ms-2 align-middle';
      heading.appendChild(badge);
    }
    const count = state.students.filter((student) => !isStudentLinked(student.id)).length;
    badge.hidden = count === 0;
    badge.textContent = `${count} without parent`;
  }

  function relationshipOptionsHtml() {
    return RELATIONSHIP_OPTIONS.map(([value, label]) => `<option value="${value}">${label}</option>`).join('');
  }

  function ensureLinkParentModal() {
    if (document.getElementById('link-parent-modal')) return document.getElementById('link-parent-modal');
    document.body.insertAdjacentHTML('beforeend', `
      <div class="modal fade" id="link-parent-modal" tabindex="-1" aria-hidden="true" aria-labelledby="link-parent-title">
        <div class="modal-dialog modal-lg modal-dialog-scrollable">
          <div class="modal-content">
            <div class="modal-header">
              <h5 class="modal-title" id="link-parent-title">Link parent</h5>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body">
              <div id="link-parent-alert" class="alert alert-danger" role="alert" hidden></div>
              <ul class="nav nav-tabs mb-3" role="tablist">
                <li class="nav-item" role="presentation"><button class="nav-link active" id="link-existing-tab" data-bs-toggle="tab" data-bs-target="#link-existing-pane" type="button" role="tab">Link existing parent</button></li>
                <li class="nav-item" role="presentation"><button class="nav-link" id="link-new-tab" data-bs-toggle="tab" data-bs-target="#link-new-pane" type="button" role="tab">Create new parent</button></li>
              </ul>
              <div class="tab-content">
                <div class="tab-pane fade show active" id="link-existing-pane" role="tabpanel">
                  <form id="link-existing-form" novalidate>
                    <div class="mb-3">
                      <label class="form-label" for="link-existing-search">Search parent</label>
                      <input class="form-control mb-2" id="link-existing-search" placeholder="Type name, phone or email">
                      <select class="form-select" id="link-existing-parent" size="6" required></select>
                      <div class="invalid-feedback">Select a parent.</div>
                    </div>
                    <div class="row g-2 align-items-end">
                      <div class="col-md-6"><label class="form-label" for="link-existing-relation">Relation</label><select class="form-select" id="link-existing-relation">${relationshipOptionsHtml()}</select></div>
                      <div class="col-md-6"><div class="form-check mb-2"><input class="form-check-input" type="checkbox" id="link-existing-primary" checked><label class="form-check-label" for="link-existing-primary">Primary contact</label></div></div>
                    </div>
                    <button type="submit" class="btn btn-primary w-100 mt-3">Link selected parent</button>
                  </form>
                </div>
                <div class="tab-pane fade" id="link-new-pane" role="tabpanel">
                  <form id="link-new-form" novalidate>
                    <div class="row g-2">
                      <div class="col-md-6 mb-2"><label class="form-label" for="ln-full_name">Full name</label><input class="form-control" id="ln-full_name" name="full_name" minlength="2" maxlength="200" required><div class="invalid-feedback">Enter a full name (2+ characters).</div></div>
                      <div class="col-md-6 mb-2"><label class="form-label" for="ln-phone">Phone</label><input class="form-control" id="ln-phone" name="phone" type="tel" maxlength="16" pattern="(\\+91[\\-\\s]?)?[6-9][0-9]{4}[\\-\\s]?[0-9]{5}" placeholder="+91 9876543210" required><div class="invalid-feedback">Enter a 10-digit Indian mobile number starting with 6-9.</div></div>
                      <div class="col-md-6 mb-2"><label class="form-label" for="ln-email">Email</label><input class="form-control" id="ln-email" name="email" type="email" maxlength="254" pattern="[A-Za-z0-9._%+\\-]+@[A-Za-z0-9.\\-]+\\.[A-Za-z]{2,}" placeholder="parent@example.com"><div class="invalid-feedback">Enter a valid email address.</div></div>
                      <div class="col-md-6 mb-2"><label class="form-label" for="ln-password">Parent login password</label><input class="form-control" id="ln-password" name="password" type="password" minlength="12" maxlength="72" autocomplete="new-password" placeholder="Optional, 12+ characters"><div class="invalid-feedback">Password must contain 12 to 72 characters.</div></div>
                      <div class="col-12 mb-2"><label class="form-label" for="ln-address_line">Address line</label><input class="form-control" id="ln-address_line" name="address_line" minlength="5" maxlength="300" placeholder="House number, building, street" required><div class="invalid-feedback">Enter an address line (5+ characters).</div></div>
                      <div class="col-md-4 mb-2"><label class="form-label" for="ln-state">State</label><select class="form-select" id="ln-state" name="state" required></select><div class="invalid-feedback">Select a state.</div></div>
                      <div class="col-md-5 mb-2"><label class="form-label" for="ln-city">City</label><select class="form-select" id="ln-city" name="city" required disabled></select><div class="invalid-feedback">Select a city.</div></div>
                      <div class="col-md-3 mb-2"><label class="form-label" for="ln-pincode">Pincode</label><input class="form-control" id="ln-pincode" name="pincode" maxlength="6" inputmode="numeric" pattern="[1-9][0-9]{5}" placeholder="560001" required><div class="invalid-feedback">6-digit pincode.</div></div>
                      <div class="col-md-6 mb-2"><label class="form-label" for="ln-relation">Relation</label><select class="form-select" id="ln-relation">${relationshipOptionsHtml()}</select></div>
                      <div class="col-md-6 mb-2 d-flex align-items-end"><div class="form-check mb-2"><input class="form-check-input" type="checkbox" id="ln-primary" checked><label class="form-check-label" for="ln-primary">Primary contact</label></div></div>
                    </div>
                    <button type="submit" class="btn btn-primary w-100 mt-2">Create parent and link</button>
                  </form>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `);

    const modal = document.getElementById('link-parent-modal');
    modal.__bsModal = new bootstrap.Modal(modal);
    const search = document.getElementById('link-existing-search');
    const newState = document.getElementById('ln-state');
    const newCity = document.getElementById('ln-city');

    search.addEventListener('input', () => fillExistingParentOptions(search.value));
    newState.addEventListener('change', () => fillCitySelect(newCity, newState.value));

    document.getElementById('link-existing-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      if (!form.checkValidity()) {
        form.classList.add('was-validated');
        return;
      }
      await linkParentToStudent(document.getElementById('link-existing-parent').value,
        document.getElementById('link-existing-relation').value,
        document.getElementById('link-existing-primary').checked);
    });

    document.getElementById('link-new-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      if (!form.checkValidity()) {
        form.classList.add('was-validated');
        showLinkAlert('Please correct the highlighted fields.');
        return;
      }
      const payload = {};
      form.querySelectorAll('[name]').forEach((field) => {
        const value = field.value.trim();
        if (value) payload[field.name] = value;
      });
      try {
        const created = await api.request('/parents', { method: 'POST', body: payload });
        state.parents.push(created.data);
        await linkParentToStudent(created.data.id, document.getElementById('ln-relation').value,
          document.getElementById('ln-primary').checked, `Parent ${created.data.full_name} created and linked`);
      } catch (err) {
        showLinkAlert(formatError(err));
      }
    });

    return modal;
  }

  function showLinkAlert(text) {
    const box = document.getElementById('link-parent-alert');
    box.textContent = text;
    box.hidden = !text;
  }

  function fillExistingParentOptions(query = '') {
    const select = document.getElementById('link-existing-parent');
    const needle = query.trim().toLowerCase();
    const matches = state.parents.filter((parent) => !needle
      || [parent.full_name, parent.phone, parent.email].some((value) => (value || '').toLowerCase().includes(needle)));
    select.innerHTML = matches.length
      ? matches.map((parent) => `<option value="${parent.id}">${escapeHtml(parent.full_name)}${parent.phone ? ' · ' + escapeHtml(parent.phone) : ''}${parent.city ? ' · ' + escapeHtml(parent.city) : ''}</option>`).join('')
      : '<option value="" disabled>No matching parents</option>';
  }

  async function linkParentToStudent(parentId, relationshipType, isPrimary, successMessage = 'Parent linked to student successfully') {
    const student = state.linkTarget;
    if (!student || !parentId) return;
    try {
      await api.request('/student-parent-mappings', {
        method: 'POST',
        body: { student_id: student.id, parent_id: parentId, relationship_type: relationshipType, is_primary: isPrimary },
      });
      document.getElementById('link-parent-modal').__bsModal.hide();
      showAlert('success', `${successMessage}: ${student.first_name} ${student.last_name}`);
      await loadItems();
    } catch (err) {
      showLinkAlert(formatError(err));
    }
  }

  function openLinkParentModal(student) {
    const modal = ensureLinkParentModal();
    state.linkTarget = student;
    document.getElementById('link-parent-title').textContent = `Link parent to ${student.first_name} ${student.last_name}`;
    showLinkAlert('');
    ['link-existing-form', 'link-new-form'].forEach((id) => {
      const form = document.getElementById(id);
      form.reset();
      form.classList.remove('was-validated');
    });
    fillExistingParentOptions('');
    fillStateSelect(document.getElementById('ln-state'));
    fillCitySelect(document.getElementById('ln-city'), '');
    bootstrap.Tab.getOrCreateInstance(document.getElementById('link-existing-tab')).show();
    modal.__bsModal.show();
  }

  function getParentNamesForStudent(studentId) {
    const matches = state.studentParentMappings.filter((mapping) => mapping.student_id === studentId);
    if (!matches.length) return '—';
    return matches.map((mapping) => {
      const name = escapeHtml(mapping.parent_name || 'Unnamed parent');
      return `<a class="student-parent-link" href="parents.html?parent=${encodeURIComponent(mapping.parent_id)}">${name}</a>`;
    }).join(', ');
  }

  function populateAssignmentSelectors() {
    if (!assignmentStudentSelect || !assignmentParentSelect) return;

    const studentOptions = state.students.map((student) => `<option value="${student.id}">${student.first_name} ${student.last_name}</option>`).join('');
    const parentOptions = state.parents.map((parent) => `<option value="${parent.id}">${parent.full_name}</option>`).join('');

    const selectedStudent = assignmentStudentSelect.value || '';
    const selectedParent = assignmentParentSelect.value || '';

    assignmentStudentSelect.innerHTML = studentOptions || '<option value="">No students available</option>';
    assignmentParentSelect.innerHTML = parentOptions || '<option value="">No parents available</option>';

    if (selectedStudent && state.students.some((student) => student.id === selectedStudent)) {
      assignmentStudentSelect.value = selectedStudent;
    } else if (state.students.length) {
      assignmentStudentSelect.value = state.students[0].id;
    }

    if (selectedParent && state.parents.some((parent) => parent.id === selectedParent)) {
      assignmentParentSelect.value = selectedParent;
    } else if (state.parents.length) {
      assignmentParentSelect.value = state.parents[0].id;
    }

    if (!state.students.length || !state.parents.length) {
      assignmentStudentSelect.disabled = true;
      assignmentParentSelect.disabled = true;
    } else {
      assignmentStudentSelect.disabled = false;
      assignmentParentSelect.disabled = false;
    }
  }

  function renderStudents(items) {
    state.students = items;
    tableBody.innerHTML = '';
    updateUnlinkedSummary();
    if (!items.length) {
      tableBody.innerHTML = '<tr><td colspan="7" class="text-muted">No students yet.</td></tr>';
      populateAssignmentSelectors();
      return;
    }
    const sorted = [...items].sort((a, b) => Number(isStudentLinked(a.id)) - Number(isStudentLinked(b.id)));
    for (const item of sorted) {
      const linked = isStudentLinked(item.id);
      const row = document.createElement('tr');
      if (!linked) row.classList.add('table-warning', 'unlinked-student-row');
      const parentCell = linked
        ? getParentNamesForStudent(item.id)
        : `<button type="button" class="btn btn-sm btn-warning link-parent-btn" data-student-id="${item.id}" title="No parent linked - click to link or create one"><i class="bi bi-exclamation-triangle me-1"></i>No parent · Link</button>`;
      row.innerHTML = `
        <td><button type="button" class="btn btn-link p-0 text-start student-profile-link" data-student-id="${item.id}" title="Open full profile">${escapeHtml(item.first_name)} ${escapeHtml(item.last_name)}</button></td>
        <td>${escapeHtml(item.student_code)}</td>
        <td>${escapeHtml(item.admission_number)}</td>
        <td>${escapeHtml(item.class_name)}</td>
        <td>${escapeHtml(item.section)}</td>
        <td>${parentCell}</td>
        <td>
          <div class="btn-group btn-group-sm" role="group">
            <button type="button" class="btn btn-outline-primary student-detail-link" data-student-id="${item.id}">View</button>
            <button type="button" class="btn btn-outline-secondary student-edit-link" data-student-id="${item.id}">Edit</button>
            <button type="button" class="btn btn-outline-danger student-delete-link" data-student-id="${item.id}">Delete</button>
          </div>
        </td>
      `;
      tableBody.appendChild(row);
    }
    populateAssignmentSelectors();

    document.querySelectorAll('.link-parent-btn').forEach((button) => {
      button.addEventListener('click', () => {
        const student = state.students.find((entry) => entry.id === button.dataset.studentId);
        if (student) openLinkParentModal(student);
      });
    });

    document.querySelectorAll('.student-profile-link').forEach((link) => {
      link.addEventListener('click', () => {
        const student = state.students.find((entry) => entry.id === link.dataset.studentId);
        if (!student) return;
        if (window.SafeRouteStudentProfile) window.SafeRouteStudentProfile.open(student.id);
        else openEntityModal('students', student, false);
      });
    });

    document.querySelectorAll('.student-detail-link').forEach((link) => {
      link.addEventListener('click', async (event) => {
        event.preventDefault();
        const student = state.students.find((entry) => entry.id === link.dataset.studentId);
        if (!student) return;
        openEntityModal('students', student, false);
      });
    });

    document.querySelectorAll('.student-edit-link').forEach((link) => {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        const student = state.students.find((entry) => entry.id === link.dataset.studentId);
        if (!student) return;
        prepareEditForm('students', student);
      });
    });

    document.querySelectorAll('.student-delete-link').forEach((link) => {
      link.addEventListener('click', async (event) => {
        event.preventDefault();
        const student = state.students.find((entry) => entry.id === link.dataset.studentId);
        if (!student) return;
        const ok = window.confirm(`Delete student ${student.first_name} ${student.last_name}?`);
        if (!ok) return;
        try {
          await api.request(`/students/${student.id}`, { method: 'DELETE' });
          showAlert('success', 'Student deleted successfully');
          await loadItems();
        } catch (err) {
          showAlert('danger', err.message);
        }
      });
    });
  }

  function openEntityModal(entityType, item, focusRoute) {
    ensureDetailModal();
    const modal = document.getElementById('entity-detail-modal');
    state.detail = { entity: entityType, item };

    const isStudent = entityType === 'students';
    const studentFirstName = (item.first_name || '').trim();
    const studentLastName = (item.last_name || '').trim();
    const title = isStudent ? `${studentFirstName} ${studentLastName}`.trim() || 'Student' : item.full_name;
    const initialText = `${(studentFirstName || 'S').charAt(0)}${(studentLastName || 'T').charAt(0)}`.toUpperCase();
    const body = isStudent ? `
      <div class="mb-3">
        <div class="d-flex align-items-center gap-3">
          ${item.photo_url ? `<img src="${item.photo_url}" alt="${title}" class="rounded-circle border" style="width:56px;height:56px;object-fit:cover;">` : `<div class="rounded-circle bg-primary-subtle text-primary d-flex align-items-center justify-content-center" style="width:56px;height:56px;font-weight:700;">${initialText}</div>`}
          <div>
            <div class="fw-semibold fs-5">${title}</div>
            <div class="text-muted small">Student • ${item.student_code}</div>
          </div>
        </div>
      </div>
      <div class="row g-3">
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Admission number</div><div class="fw-semibold">${item.admission_number || '—'}</div></div></div>
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Class / Section</div><div class="fw-semibold">${item.class_name || '—'} / ${item.section || '—'}</div></div></div>
        <div class="col-md-12"><div class="border rounded p-3 ${isStudentLinked(item.id) ? '' : 'border-warning bg-warning-subtle'}"><div class="text-muted small">Parents</div><div class="fw-semibold">${isStudentLinked(item.id) ? getParentNamesForStudent(item.id) : '<span class="text-warning-emphasis me-2"><i class="bi bi-exclamation-triangle me-1"></i>No parent linked</span><button type="button" class="btn btn-sm btn-warning" id="detail-link-parent-btn">Link or create parent</button>'}</div></div></div>
      </div>
    ` : (() => {
      const location = resolveParentLocation(item);
      const coordinateText = location
        ? (location.precise
          ? `${location.lat.toFixed(5)}, ${location.lng.toFixed(5)}`
          : `Not provided — approx. ${escapeHtml(item.city)} centre (${location.lat.toFixed(4)}, ${location.lng.toFixed(4)})`)
        : 'Not provided';
      const mapNote = location
        ? (location.precise
          ? 'Pin shows the saved pickup coordinates.'
          : `Approximate area only: no precise coordinates saved, so the circle marks the centre of ${escapeHtml(item.city)}. Edit the parent and add latitude/longitude for an exact pin.`)
        : 'No coordinates or known city for this address yet. Edit the parent and select a state and city.';
      return `
      <div class="mb-3">
        <div class="fw-semibold fs-5">${escapeHtml(title)}</div>
        <div class="text-muted small">Parent</div>
      </div>
      <div class="row g-3">
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Phone</div><div class="fw-semibold">${escapeHtml(item.phone || '—')}</div></div></div>
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Email</div><div class="fw-semibold">${escapeHtml(item.email || '—')}</div></div></div>
        <div class="col-md-12"><button type="button" class="btn btn-link p-0 text-start" data-route-focus="true"><strong>Address:</strong> ${escapeHtml(item.address_line || item.address || '—')}</button></div>
        <div class="col-md-4"><div class="border rounded p-3"><div class="text-muted small">City</div><div class="fw-semibold">${escapeHtml(item.city || '—')}</div></div></div>
        <div class="col-md-4"><div class="border rounded p-3"><div class="text-muted small">State</div><div class="fw-semibold">${escapeHtml(item.state || '—')}</div></div></div>
        <div class="col-md-4"><div class="border rounded p-3"><div class="text-muted small">Pincode</div><div class="fw-semibold">${escapeHtml(item.pincode || '—')}</div></div></div>
        <div class="col-md-12"><div class="border rounded p-3"><div class="text-muted small">Coordinates</div><div class="fw-semibold">${coordinateText}</div></div></div>
        <div class="col-md-12"><div class="border rounded p-3"><div class="text-muted small">Linked students</div><div class="fw-semibold">${getStudentNamesForParent(item.id)}</div></div></div>
      </div>
      <div class="mt-4 border rounded p-3" id="detail-route-section">
        <div class="fw-semibold mb-2">Pickup location map</div>
        ${location ? '<div id="detail-map" class="detail-map"></div>' : ''}
        <div class="small ${location && location.precise ? 'text-muted' : 'text-warning-emphasis'} mt-2">${mapNote}</div>
      </div>
    `;
    })();

    document.getElementById('entity-detail-title').textContent = title;
    document.getElementById('entity-detail-body').innerHTML = body;
    document.getElementById('entity-detail-edit-btn').textContent = 'Edit';
    document.getElementById('entity-detail-delete-btn').style.display = 'inline-block';

    if (!isStudent) {
      modal.addEventListener('shown.bs.modal', () => renderDetailMap(item), { once: true });
    }

    const detailLinkButton = document.getElementById('detail-link-parent-btn');
    if (detailLinkButton) {
      detailLinkButton.addEventListener('click', () => {
        modal.addEventListener('hidden.bs.modal', () => openLinkParentModal(item), { once: true });
        modal.__bsModal.hide();
      });
    }

    if (focusRoute) {
      const routeSection = document.getElementById('detail-route-section');
      if (routeSection) {
        setTimeout(() => {
          routeSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 150);
      }
    }

    const routeButton = document.querySelector('[data-route-focus="true"]');
    if (routeButton) {
      routeButton.addEventListener('click', () => {
        const routeSection = document.getElementById('detail-route-section');
        if (routeSection) routeSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }

    modal.__bsModal.show();
  }

  function getStudentNamesForParent(parentId) {
    const mappings = (state.studentParentMappings || []).filter((mapping) => mapping.parent_id === parentId);
    if (!mappings.length) return '—';
    return mappings.map((mapping) => {
      const student = state.students.find((entry) => entry.id === mapping.student_id);
      return escapeHtml(student ? `${student.first_name} ${student.last_name}` : (mapping.student_name || 'Student'));
    }).join(', ');
  }

  function renderDetailMap(parent) {
    const element = document.getElementById('detail-map');
    const location = resolveParentLocation(parent);
    if (!element || !location || typeof L === 'undefined') return;
    if (detailMap) {
      detailMap.remove();
      detailMap = null;
    }
    detailMap = L.map(element, { scrollWheelZoom: false }).setView([location.lat, location.lng], location.precise ? 15 : 12);
    L.tileLayer(MAP_TILE_URL, {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(detailMap);

    const label = `<strong>${escapeHtml(parent.full_name)}</strong><br>${escapeHtml(parent.address || '')}`;
    if (location.precise) {
      L.marker([location.lat, location.lng]).addTo(detailMap).bindPopup(label).openPopup();
    } else {
      L.circle([location.lat, location.lng], { radius: 3000, color: '#d97706', fillColor: '#f59e0b', fillOpacity: 0.15 })
        .addTo(detailMap)
        .bindPopup(`${label}<br><em>Approximate area (city centre)</em>`)
        .openPopup();
    }
    setTimeout(() => detailMap && detailMap.invalidateSize(), 50);
  }

  function renderParents(items) {
    state.parents = items;
    tableBody.innerHTML = '';
    if (!items.length) {
      tableBody.innerHTML = '<tr><td colspan="6" class="text-muted">No parents yet.</td></tr>';
      populateAssignmentSelectors();
      return;
    }
    for (const item of items) {
      const row = document.createElement('tr');
      const address = item.address || '—';
      row.innerHTML = `
        <td><button type="button" class="btn btn-link p-0 text-start parent-detail-link" data-parent-id="${item.id}">${item.full_name}</button></td>
        <td>${item.phone || '—'}</td>
        <td>${item.email || '—'}</td>
        <td><button type="button" class="btn btn-link p-0 text-start parent-address-link" data-parent-id="${item.id}">${address}</button></td>
        <td>
          <div class="btn-group btn-group-sm" role="group">
            <button type="button" class="btn btn-outline-primary parent-detail-link" data-parent-id="${item.id}">View</button>
            <button type="button" class="btn btn-outline-secondary parent-edit-link" data-parent-id="${item.id}">Edit</button>
            <button type="button" class="btn btn-outline-danger parent-delete-link" data-parent-id="${item.id}">Delete</button>
          </div>
        </td>
      `;
      tableBody.appendChild(row);
    }
    populateAssignmentSelectors();

    document.querySelectorAll('.parent-detail-link').forEach((link) => {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        const parent = state.parents.find((item) => item.id === link.dataset.parentId);
        if (!parent) return;
        openEntityModal('parents', parent, false);
      });
    });

    document.querySelectorAll('.parent-address-link').forEach((link) => {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        const parent = state.parents.find((item) => item.id === link.dataset.parentId);
        if (!parent) return;
        openEntityModal('parents', parent, true);
      });
    });

    document.querySelectorAll('.parent-edit-link').forEach((link) => {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        const parent = state.parents.find((item) => item.id === link.dataset.parentId);
        if (!parent) return;
        prepareEditForm('parents', parent);
      });
    });

    document.querySelectorAll('.parent-delete-link').forEach((link) => {
      link.addEventListener('click', async (event) => {
        event.preventDefault();
        const parent = state.parents.find((item) => item.id === link.dataset.parentId);
        if (!parent) return;
        const ok = window.confirm(`Delete parent ${parent.full_name}?`);
        if (!ok) return;
        try {
          await api.request(`/parents/${parent.id}`, { method: 'DELETE' });
          showAlert('success', 'Parent deleted successfully');
          await loadItems();
        } catch (err) {
          showAlert('danger', err.message);
        }
      });
    });
  }

  function renderBuses(items) {
    tableBody.innerHTML = '';
    if (!items.length) {
      tableBody.innerHTML = '<tr><td colspan="4" class="text-muted">No buses yet.</td></tr>';
      return;
    }
    for (const item of items) {
      const row = document.createElement('tr');
      row.innerHTML = `
        <td>${item.bus_code}</td>
        <td>${item.registration_number}</td>
        <td>${item.seating_capacity}</td>
        <td>${item.status}</td>
      `;
      tableBody.appendChild(row);
    }
  }

  function renderDrivers(items) {
    tableBody.innerHTML = '';
    if (!items.length) {
      tableBody.innerHTML = '<tr><td colspan="5" class="text-muted">No drivers yet.</td></tr>';
      return;
    }
    for (const item of items) {
      const row = document.createElement('tr');
      row.innerHTML = `
        <td>${item.full_name}</td>
        <td>${item.employee_code}</td>
        <td>${item.licence_number}</td>
        <td>${item.licence_expiry_date || '—'}</td>
        <td>${item.availability_status}</td>
      `;
      tableBody.appendChild(row);
    }
  }

  function renderItems(items) {
    if (entity === 'students') renderStudents(items);
    if (entity === 'parents') renderParents(items);
    if (entity === 'buses') renderBuses(items);
    if (entity === 'drivers') renderDrivers(items);
  }

  async function loadItems() {
    clearAlert();
    refreshButton.disabled = true;
    spinner.hidden = false;
    refreshIcon.hidden = true;
    try {
      const endpoint = ENDPOINTS[entity];
      const { data } = await api.request(endpoint);

      if (entity === 'students') {
        const { data: parentsData } = await api.request('/parents');
        const { data: mappingsData } = await api.request(ENDPOINTS.studentParentMappings);
        state.parents = parentsData.items || [];
        state.studentParentMappings = mappingsData.items || [];
        renderStudents(data.items || []);
        populateAssignmentSelectors();
        return;
      }

      renderItems(data.items || []);

      if (entity === 'parents') {
        state.parents = data.items || [];
        populateAssignmentSelectors();
        const { data: studentsData } = await api.request('/students');
        const { data: mappingsData } = await api.request(ENDPOINTS.studentParentMappings);
        state.students = studentsData.items || [];
        state.studentParentMappings = mappingsData.items || [];

        const parentId = new URLSearchParams(window.location.search).get('parent');
        if (parentId) {
          const parent = state.parents.find((item) => item.id === parentId);
          if (parent) {
            openEntityModal('parents', parent, false);
          }
        }
      }
    } catch (err) {
      showAlert('danger', err.message);
    } finally {
      refreshButton.disabled = false;
      spinner.hidden = true;
      refreshIcon.hidden = false;
    }
  }

  if (parentAssignmentForm) {
    parentAssignmentForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!assignmentStudentSelect.value || !assignmentParentSelect.value) {
        showAlert('danger', 'Select both a student and a parent before assigning.');
        return;
      }

      try {
        const studentId = assignmentStudentSelect.value;
        const parentId = assignmentParentSelect.value;

        if (!studentId || !parentId) {
          showAlert('danger', 'Please choose both a student and a parent.');
          return;
        }

        const payload = {
          student_id: studentId,
          parent_id: parentId,
          relationship_type: document.getElementById('assignment_relationship_type').value,
          is_primary: document.getElementById('assignment_is_primary').checked,
        };

        await api.request('/student-parent-mappings', { method: 'POST', body: payload });
        showAlert('success', 'Parent assigned to student successfully');
        parentAssignmentForm.reset();
        await loadItems();
      } catch (err) {
        showAlert('danger', err.message);
      }
    });
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.checkValidity()) {
      form.classList.add('was-validated');
      const invalidFields = Array.from(form.elements).filter((element) => element.name && !element.checkValidity());
      const labels = invalidFields.map((element) => {
        const label = form.querySelector(`label[for="${element.id}"]`);
        return label ? label.textContent : element.name.replaceAll('_', ' ');
      });
      showAlert('danger', `Please correct: ${labels.join(', ')}`);
      return;
    }
    const requestBody = serializeForm();
    const editingId = form.dataset.editingId;
    const editingEntity = form.dataset.editingEntity;

    try {
      let payload;
      if (editingId && editingEntity) {
        payload = await api.request(`/${editingEntity}/${editingId}`, { method: 'PUT', body: requestBody });
        showAlert('success', payload.message || 'Record updated successfully');
      } else {
        const endpoint = ENDPOINTS[entity];
        payload = await api.request(endpoint, { method: 'POST', body: requestBody });
        showAlert('success', payload.message || 'Record created successfully');
      }
      form.reset();
      form.classList.remove('was-validated');
      resetEditMode();
      await loadItems();
    } catch (err) {
      const details = Array.isArray(err.details)
        ? err.details.map((detail) => detail.issue ? `${detail.field ? detail.field + ': ' : ''}${detail.issue}` : String(detail)).join('; ')
        : '';
      showAlert('danger', details ? `${err.message}. ${details}` : err.message);
    }
  });

  form.addEventListener('reset', () => {
    resetEditMode();
    setTimeout(() => populateCityOptions(''), 0);
  });

  refreshButton.addEventListener('click', loadItems);
  loadLocations().then(loadItems);
})();
