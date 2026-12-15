(function () {
  const api = window.SafeRouteApi;
  const alertBox = document.getElementById("routes-alert");
  const stopList = document.getElementById("routes-stop-list");
  const mapElement = document.getElementById("routes-map");
  const schoolCenter = [12.9716, 77.5946];
  let map = null;
  let stopMarkers = [];
  let schoolMarker = null;

  function showError(message) {
    alertBox.textContent = message;
    alertBox.hidden = false;
  }

  function syntheticParentLocation(parent, index) {
    if (parent.latitude != null && parent.longitude != null) {
      return [Number(parent.latitude), Number(parent.longitude)];
    }
    const angle = (index * 137.508) * Math.PI / 180;
    const distanceKm = 3 + ((index * 2.37) % 15);
    const latOffset = (distanceKm / 111) * Math.cos(angle);
    const lngOffset = (distanceKm / (111 * Math.cos(schoolCenter[0] * Math.PI / 180))) * Math.sin(angle);
    return [schoolCenter[0] + latOffset, schoolCenter[1] + lngOffset];
  }

  function highlightStop(index, location, name) {
    const marker = stopMarkers[index];
    if (!marker) return;
    document.querySelectorAll(".route-stop-button").forEach((button) => {
      button.classList.toggle("active", Number(button.dataset.stopIndex) === index);
    });
    map.flyTo(location, 16, { duration: 0.7 });
    marker.openPopup();
  }

  function renderMap(parents, students, mappings) {
    if (!window.L) {
      showError("Map library could not be loaded.");
      return;
    }

    if (map) {
      map.remove();
      map = null;
    }
    stopMarkers = [];

    map = L.map(mapElement, {
      zoomControl: true,
      preferCanvas: true,
    }).setView(schoolCenter, 12);

    L.tileLayer("/api/v1/parent/map-tile/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    const schoolIcon = L.divIcon({
      className: "",
      html: '<span style="width:26px;height:26px;border:4px solid #fff;border-radius:50%;background:#20a66a;box-shadow:0 3px 12px rgba(15,23,42,.28);display:block"></span>',
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    });
    schoolMarker = L.marker(schoolCenter, {
      icon: schoolIcon,
      title: "SafeRoute Demo School",
    }).addTo(map).bindPopup("<strong>SafeRoute Demo School</strong><br>Synthetic school location");

    const stopRows = [];
    const bounds = L.latLngBounds([schoolCenter]);
    const studentById = new Map(students.map((student) => [student.id, student]));
    const parentById = new Map(parents.map((parent) => [parent.id, parent]));

    mappings.forEach((mapping, index) => {
      const parent = parentById.get(mapping.parent_id);
      if (!parent) return;
      const student = studentById.get(mapping.student_id);
      const studentName = student
        ? `${student.first_name} ${student.last_name}`
        : (mapping.student_name || "Student");
      const location = syntheticParentLocation(parent, index);
      bounds.extend(location);

      const markerIcon = L.divIcon({
        className: "",
        html: '<span class="route-highlight-icon"></span>',
        iconSize: [22, 22],
        iconAnchor: [11, 11],
        popupAnchor: [0, -12],
      });
      const marker = L.marker(location, {
        icon: markerIcon,
        title: `${studentName} · ${parent.full_name}`,
      }).addTo(map).bindPopup(
        `<strong>${studentName}</strong><br>${parent.full_name}<br>${location[0].toFixed(5)}, ${location[1].toFixed(5)}`
      );
      stopMarkers.push(marker);

      stopRows.push(`
        <button type="button" class="route-stop-button" data-stop-index="${stopMarkers.length - 1}" data-stop-name="${studentName}">
          <strong>${studentName}</strong>
          <span>${parent.full_name} · ${location[0].toFixed(5)}, ${location[1].toFixed(5)}</span>
        </button>
      `);
    });

    stopList.innerHTML = stopRows.length
      ? stopRows.join("")
      : '<div class="text-muted">Assign students to parents to show pickup points.</div>';

    stopList.querySelectorAll(".route-stop-button").forEach((button) => {
      button.addEventListener("click", () => {
        const index = Number(button.dataset.stopIndex);
        const parent = mappings[index] ? parentById.get(mappings[index].parent_id) : null;
        const student = mappings[index] ? studentById.get(mappings[index].student_id) : null;
        const location = parent
          ? syntheticParentLocation(parent, index)
          : schoolCenter;
        highlightStop(index, location, student ? `${student.first_name} ${student.last_name}` : "Stop");
      });
    });

    stopMarkers.forEach((marker, index) => {
      marker.on("click", () => highlightStop(index, marker.getLatLng(), marker.options.title));
    });

    if (bounds.isValid() && mappings.length) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
    } else {
      map.setView(schoolCenter, 12);
    }
    setTimeout(() => map.invalidateSize(), 50);
  }

  async function loadRoutes() {
    alertBox.hidden = true;
    try {
      const [{ data: studentsData }, { data: parentsData }, { data: mappingsData }] = await Promise.all([
        api.request("/students"),
        api.request("/parents"),
        api.request("/student-parent-mappings"),
      ]);
      renderMap(
        parentsData.items || [],
        studentsData.items || [],
        mappingsData.items || [],
      );
    } catch (error) {
      showError(error.message || "Unable to load route information");
    }
  }

  document.getElementById("routes-refresh").addEventListener("click", loadRoutes);
  loadRoutes();
})();
