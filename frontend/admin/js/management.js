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
    editing: { entity: null, id: null },
  };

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

  function getParentNamesForStudent(studentId) {
    const matches = state.studentParentMappings.filter((mapping) => mapping.student_id === studentId);
    if (!matches.length) return '—';
    return matches.map((mapping) => mapping.parent_name || 'Unnamed parent').join(', ');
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
    if (!items.length) {
      tableBody.innerHTML = '<tr><td colspan="7" class="text-muted">No students yet.</td></tr>';
      populateAssignmentSelectors();
      return;
    }
    for (const item of items) {
      const row = document.createElement('tr');
      row.innerHTML = `
        <td><button type="button" class="btn btn-link p-0 text-start student-detail-link" data-student-id="${item.id}">${item.first_name} ${item.last_name}</button></td>
        <td>${item.student_code}</td>
        <td>${item.admission_number}</td>
        <td>${item.class_name}</td>
        <td>${item.section}</td>
        <td>${getParentNamesForStudent(item.id)}</td>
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
        <div class="col-md-12"><div class="border rounded p-3"><div class="text-muted small">Parents</div><div class="fw-semibold">${getParentNamesForStudent(item.id)}</div></div></div>
      </div>
    ` : `
      <div class="mb-3">
        <div class="fw-semibold fs-5">${title}</div>
        <div class="text-muted small">Parent</div>
      </div>
      <div class="row g-3">
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Phone</div><div class="fw-semibold">${item.phone || '—'}</div></div></div>
        <div class="col-md-6"><div class="border rounded p-3"><div class="text-muted small">Email</div><div class="fw-semibold">${item.email || '—'}</div></div></div>
        <div class="col-md-12"><button type="button" class="btn btn-link p-0 text-start" data-route-focus="true"><strong>Address:</strong> ${item.address || '—'}</button></div>
        <div class="col-md-12"><div class="border rounded p-3"><div class="text-muted small">Coordinates</div><div class="fw-semibold">${item.latitude !== null && item.longitude !== null ? `${item.latitude}, ${item.longitude}` : 'Not provided'}</div></div></div>
      </div>
      <div class="mt-4 border rounded p-3" id="detail-route-section">
        <div class="fw-semibold mb-2">Route / pickup map</div>
        ${item.latitude !== null && item.longitude !== null ? `<div style="height:240px; background:linear-gradient(135deg,#dfeafc,#f4f8ff); border-radius:8px; position:relative; overflow:hidden;">
          <div style="position:absolute; inset:0; background-image: linear-gradient(#d0d8e7 1px, transparent 1px), linear-gradient(90deg, #d0d8e7 1px, transparent 1px); background-size: 26px 26px; opacity:0.5;"></div>
          <div style="position:absolute; left:24px; top:16px; background:white; border-radius:6px; padding:6px 8px; font-size:12px; box-shadow:0 2px 8px rgba(0,0,0,0.08);">📍 ${item.full_name}</div>
          <div style="position:absolute; left:${Math.min(85, Math.max(15, ((item.longitude + 180) / 360) * 100))}%; top:${Math.min(80, Math.max(18, ((90 - item.latitude) / 180) * 100))}%; transform:translate(-50%,-50%); width:18px;height:18px;border-radius:50%; background:#0d6efd; border:3px solid white; box-shadow:0 0 0 2px rgba(13,110,253,0.2);"></div>
          ${renderStudentMarkersForParent(item.id)}
        </div>` : '<div class="text-muted">No coordinates for this address yet.</div>'}
      </div>
    `;

    document.getElementById('entity-detail-title').textContent = title;
    document.getElementById('entity-detail-body').innerHTML = body;
    document.getElementById('entity-detail-edit-btn').textContent = 'Edit';
    document.getElementById('entity-detail-delete-btn').style.display = 'inline-block';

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

  function renderStudentMarkersForParent(parentId) {
    const mappings = (state.studentParentMappings || []).filter((mapping) => mapping.parent_id === parentId);
    if (!mappings.length) return '';

    return mappings.map((mapping, index) => {
      const student = state.students.find((entry) => entry.id === mapping.student_id);
      const studentName = student ? `${student.first_name} ${student.last_name}` : (mapping.student_name || 'Student');
      const photo = student?.photo_url || '';
      const left = 18 + ((index + 1) * 17) % 62;
      const top = 18 + ((index + 1) * 19) % 54;
      const avatar = photo
        ? `<img src="${photo}" alt="${studentName}" style="width:30px;height:30px;border-radius:50%;object-fit:cover;border:2px solid white;">`
        : `<div style="width:30px;height:30px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#198754;color:white;font-size:11px;font-weight:700;border:2px solid white;">${studentName.split(' ').map((part) => part[0]).slice(0,2).join('').toUpperCase()}</div>`;
      return `<div style="position:absolute; left:${left}%; top:${top}%; transform:translate(-50%,-50%);">${avatar}</div>`;
    }).join('');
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
      showAlert('danger', err.message);
    }
  });

  form.addEventListener('reset', () => {
    resetEditMode();
  });

  refreshButton.addEventListener('click', loadItems);
  loadItems();
})();
