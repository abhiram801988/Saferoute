(function () {
  const apiBase = `${window.location.origin}/api/v1`;
  const loginScreen = document.getElementById('login-screen');
  const appShell = document.getElementById('app-shell');
  const loginForm = document.getElementById('login-form');
  const loginAlert = document.getElementById('login-alert');
  const childSelect = document.getElementById('child-select');
  let accessToken = sessionStorage.getItem('sr_parent_access');
  let dashboardData = null;
  let activeChildId = null;
  let liveMap = null;
  let busMarker = null;
  let homeMarker = null;
  let routeLine = null;
  let navigationRoute = null;
  let travelledRoute = null;
  let stopMarkers = [];
  let destinationMarker = null;
  let previousBusPosition = null;
  let pollTimer = null;
  let routeChildId = null;
  let routeRequestPosition = null;
  let routeRequestChildId = null;

  async function request(path, options = {}) {
    const headers = { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) };
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    const response = await fetch(apiBase + path, { ...options, headers });
    let payload = null;
    try { payload = await response.json(); } catch { payload = null; }
    if (!response.ok || !payload || payload.success !== true) {
      throw new Error((payload && payload.error && payload.error.message) || `Request failed (${response.status})`);
    }
    return payload.data;
  }

  function showLogin() {
    clearInterval(pollTimer);
    accessToken = null;
    sessionStorage.removeItem('sr_parent_access');
    sessionStorage.removeItem('sr_parent_refresh');
    sessionStorage.removeItem('sr_parent_user');
    appShell.classList.add('hidden');
    loginScreen.classList.remove('hidden');
  }

  function showApp() {
    loginScreen.classList.add('hidden');
    appShell.classList.remove('hidden');
  }

  function showAlert(message) {
    loginAlert.textContent = message;
    loginAlert.classList.remove('hidden');
  }

  if (loginForm) loginForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    loginAlert.classList.add('hidden');
    const button = document.getElementById('login-button');
    button.disabled = true;
    try {
      const data = await request('/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          email: document.getElementById('email').value.trim(),
          password: document.getElementById('password').value,
        }),
      });
      if (!data.user.roles.includes('PARENT')) {
        throw new Error('This account is not linked to a parent profile.');
      }
      accessToken = data.access_token;
      sessionStorage.setItem('sr_parent_access', accessToken);
      sessionStorage.setItem('sr_parent_refresh', data.refresh_token);
      sessionStorage.setItem('sr_parent_user', JSON.stringify(data.user));
      await loadParentDashboard();
    } catch (error) {
      showAlert(error.message);
    } finally {
      button.disabled = false;
    }
  });

  const logoutButton = document.getElementById('logout-button');
  if (logoutButton) logoutButton.addEventListener('click', () => {
    sessionStorage.removeItem('sr_parent_access');
    sessionStorage.removeItem('sr_parent_refresh');
    sessionStorage.removeItem('sr_parent_user');
    accessToken = null;
    showLogin();
  });

  const refreshButton = document.getElementById('refresh-button');
  if (refreshButton) refreshButton.addEventListener('click', async () => {
    refreshButton.disabled = true;
    refreshButton.textContent = 'Refreshing...';
    try {
      await loadParentDashboard();
    } finally {
      refreshButton.disabled = false;
      refreshButton.textContent = 'Refresh live status';
    }
  });
  if (childSelect) childSelect.addEventListener('change', () => {
    resetMapForChild();
    activeChildId = childSelect.value;
    renderActiveChild();
  });

  async function loadParentDashboard() {
    try {
      const data = await request('/parent/dashboard');
      dashboardData = data;
      showApp();
      const user = JSON.parse(sessionStorage.getItem('sr_parent_user') || '{}');
      document.getElementById('welcome-name').textContent =
        `Hello, ${user.full_name ? user.full_name.split(' ')[0] : data.parent.full_name}`;

      childSelect.innerHTML = data.children.length
        ? data.children.map((child) =>
          `<option value="${child.id}">${child.name} · ${child.class_name} ${child.section}</option>`
        ).join('')
        : '<option value="">No linked students</option>';

      if (!data.children.length) {
        activeChildId = null;
        renderNoChildren();
        return;
      }
      if (!data.children.some((child) => child.id === activeChildId)) {
        activeChildId = data.children[0].id;
      }
      childSelect.value = activeChildId;
      renderActiveChild();
      clearInterval(pollTimer);
      pollTimer = setInterval(loadParentDashboard, 10000);
    } catch (error) {
      showLogin();
    }
  }

  function renderNoChildren() {
    document.getElementById('student-name').textContent = 'No linked students';
    document.getElementById('student-code').textContent = '-';
    document.getElementById('student-class').textContent = '-';
    document.getElementById('bus-code').textContent = 'Not assigned';
    document.getElementById('journey-status').textContent = 'No active link';
    document.getElementById('journey-subtitle').textContent =
      'Ask the school administrator to link a student';
    document.getElementById('gps-time').textContent = 'No live location';
  }

  function renderActiveChild() {
    if (!dashboardData) return;
    const child = dashboardData.children.find((item) => item.id === activeChildId);
    if (!child) return;

    document.getElementById('student-name').textContent = child.name;
    document.getElementById('student-code').textContent = child.student_code;
    document.getElementById('student-class').textContent = `${child.class_name} · ${child.section}`;
    document.getElementById('bus-code').textContent =
      child.bus ? `Bus ${child.bus.bus_code}` : 'Not assigned';

    const status = child.journey
      ? child.journey.status.replaceAll('_', ' ')
      : 'WAITING FOR PICKUP';
    document.getElementById('journey-status').textContent = status;
    document.getElementById('journey-subtitle').textContent = child.location
      ? `${child.location.speed_kmh ? `${child.location.speed_kmh} km/h · ` : ''}Live GPS position`
      : 'Waiting for the next GPS update';
    document.getElementById('gps-time').textContent = child.location
      ? new Date(child.location.gps_timestamp).toLocaleString()
      : 'No live location';

    if (child.location) {
      updateLiveMap(child.location, dashboardData.parent, child);
      loadDestinationRoute(child);
    } else {
      initLiveMap(dashboardData.parent);
    }
  }

  function busIcon(child) {
    return L.divIcon({
      className: 'live-bus-marker',
      html: `<span class="live-bus-icon" title="${child.name}">BUS</span>`,
      iconSize: [54, 54],
      iconAnchor: [27, 27],
    });
  }

  function initLiveMap(parent, position = null) {
    if (!window.L) return;
    const center = position
      ? [position.latitude, position.longitude]
      : parent.latitude !== null && parent.longitude !== null
        ? [parent.latitude, parent.longitude]
        : [20.5937, 78.9629];
    if (!liveMap) {
      liveMap = L.map('live-map', {
        zoomControl: true,
        attributionControl: false,
      }).setView(center, position ? 15 : 12);
      L.tileLayer('/api/v1/parent/map-tile/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors',
      }).addTo(liveMap);
      L.control.attribution({ prefix: 'GPS simulation' }).addAttribution('Leaflet').addTo(liveMap);
    }
  }

  function isTerminalJourney(journey) {
    if (!journey) return false;
    return ['ARRIVED', 'EXITED', 'COMPLETED', 'DROPPED_OFF', 'JOURNEY_COMPLETED']
      .includes(String(journey.status).toUpperCase());
  }

  function updateLiveMap(location, parent, child) {
    if (!window.L) return;
    initLiveMap(parent, location);
    const nextPosition = [location.latitude, location.longitude];
    const childChanged = routeChildId !== child.id;
    const tripCompleted = isTerminalJourney(child.journey);

    if (childChanged) {
      resetMapForChild();
      routeChildId = child.id;
    }

    if (!busMarker) {
      busMarker = L.marker(nextPosition, {
        icon: busIcon(child),
        title: `${child.name} · ${child.bus ? `Bus ${child.bus.bus_code}` : 'Bus'}`,
      }).addTo(liveMap).bindPopup(`<strong>${child.name}</strong><br>${child.bus ? `Bus ${child.bus.bus_code}` : 'Bus live position'}`);
      previousBusPosition = nextPosition;
      if (!tripCompleted) {
        routeLine = L.polyline([nextPosition], {
          color: '#2f62df',
          weight: 5,
          opacity: 0.8,
        }).addTo(liveMap);
      }
      liveMap.setView(nextPosition, 15);
    } else {
      const isDifferentChild = busMarker.options.title !== `${child.name} · ${child.bus ? `Bus ${child.bus.bus_code}` : 'Bus'}`;
      if (isDifferentChild) {
        busMarker.setIcon(busIcon(child));
        if (routeLine) routeLine.setLatLngs([nextPosition]);
        previousBusPosition = nextPosition;
      } else if (tripCompleted) {
        if (routeLine) {
          liveMap.removeLayer(routeLine);
          routeLine = null;
        }
        if (navigationRoute) {
          liveMap.removeLayer(navigationRoute);
          navigationRoute = null;
        }
        if (travelledRoute) {
          liveMap.removeLayer(travelledRoute);
          travelledRoute = null;
        }
        if (destinationMarker) {
          liveMap.removeLayer(destinationMarker);
          destinationMarker = null;
        }
        document.getElementById('route-instructions').classList.add('hidden');
        busMarker.setLatLng(nextPosition);
        previousBusPosition = nextPosition;
      } else {
        animateBusMarker(previousBusPosition, nextPosition, 850);
        if (!routeLine) {
          routeLine = L.polyline([previousBusPosition, nextPosition], {
            color: '#2f62df',
            weight: 5,
            opacity: 0.8,
          }).addTo(liveMap);
        } else {
          routeLine.addLatLng(nextPosition);
        }
        previousBusPosition = nextPosition;
      }
      busMarker.setPopupContent(`<strong>${child.name}</strong><br>${child.bus ? `Bus ${child.bus.bus_code}` : 'Bus live position'}`);
      busMarker.options.title = `${child.name} · ${child.bus ? `Bus ${child.bus.bus_code}` : 'Bus'}`;
    }

    if (parent.latitude !== null && parent.longitude !== null && !homeMarker) {
      homeMarker = L.marker([parent.latitude, parent.longitude], {
        title: `${parent.full_name} · Pickup location`,
      }).addTo(liveMap).bindPopup(`<strong>${parent.full_name}</strong><br>${parent.address || 'Pickup location'}`);
    }
  }

  function animateBusMarker(from, to, duration) {
    if (!busMarker) return;
    const startedAt = performance.now();
    function move(now) {
      const progress = Math.min((now - startedAt) / duration, 1);
      const eased = progress < 0.5
        ? 2 * progress * progress
        : 1 - Math.pow(-2 * progress + 2, 2) / 2;
      const position = [
        from[0] + (to[0] - from[0]) * eased,
        from[1] + (to[1] - from[1]) * eased,
      ];
      busMarker.setLatLng(position);
      if (progress < 1) requestAnimationFrame(move);
    }
    requestAnimationFrame(move);
  }

  function haversineDistanceMetres(a, b) {
    const radius = 6371000;
    const lat1 = a[0] * Math.PI / 180;
    const lat2 = b[0] * Math.PI / 180;
    const deltaLat = (b[0] - a[0]) * Math.PI / 180;
    const deltaLng = (b[1] - a[1]) * Math.PI / 180;
    const value = Math.sin(deltaLat / 2) ** 2
      + Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLng / 2) ** 2;
    return 2 * radius * Math.atan2(Math.sqrt(value), Math.sqrt(1 - value));
  }

  function updateCoveredRoute(coordinates, location) {
    if (!coordinates.length) return 0;
    const busPosition = [location.latitude, location.longitude];
    let nearestIndex = 0;
    let nearestDistance = Number.POSITIVE_INFINITY;
    coordinates.forEach((coordinate, index) => {
      const distance = haversineDistanceMetres(busPosition, coordinate);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearestIndex = index;
      }
    });

    const coveredCoordinates = coordinates.slice(0, nearestIndex + 1);
    if (coveredCoordinates.length > 1) {
      if (travelledRoute) liveMap.removeLayer(travelledRoute);
      travelledRoute = L.polyline(coveredCoordinates, {
        color: '#20a66a',
        weight: 7,
        opacity: 0.9,
      }).addTo(liveMap);
    }
    let coveredMetres = 0;
    for (let index = 1; index < coveredCoordinates.length; index += 1) {
      coveredMetres += haversineDistanceMetres(
        coveredCoordinates[index - 1],
        coveredCoordinates[index],
      );
    }
    return Math.round(coveredMetres);
  }

  async function loadDestinationRoute(child) {
    if (!window.L || isTerminalJourney(child.journey)) {
      document.getElementById('route-instructions').classList.add('hidden');
      return;
    }
    const position = child.location;
    const positionKey = `${position.latitude.toFixed(4)},${position.longitude.toFixed(4)}`;
    if (routeRequestChildId === child.id && routeRequestPosition === positionKey) return;
    routeRequestChildId = child.id;
    routeRequestPosition = positionKey;

    try {
      const route = await request(`/parent/route/${child.id}`);
      if (!dashboardData || activeChildId !== child.id) return;
      if (!route.coordinates.length) return;

      if (navigationRoute) liveMap.removeLayer(navigationRoute);
      if (travelledRoute) liveMap.removeLayer(travelledRoute);
      navigationRoute = L.polyline(route.coordinates, {
        color: '#e24a4a',
        weight: 5,
        opacity: 0.95,
        dashArray: null,
      }).addTo(liveMap);

      stopMarkers.forEach((marker) => liveMap.removeLayer(marker));
      stopMarkers = [];
      route.stops.forEach((stop, index) => {
        const marker = L.circleMarker([stop.latitude, stop.longitude], {
          radius: 6,
          color: '#ffffff',
          weight: 2,
          fillColor: '#2f62df',
          fillOpacity: 1,
        }).addTo(liveMap).bindTooltip(`Stop ${index + 1}: ${stop.name}`, {
          direction: 'top',
        });
        stopMarkers.push(marker);
      });

      const panel = document.getElementById('route-instructions');
      const nextTurn = document.getElementById('next-turn');
      const summary = document.getElementById('route-summary');
      const coveredMetres = updateCoveredRoute(route.coordinates, child.location);
      const remainingMetres = Math.max(0, route.distance_m - coveredMetres);
      summary.textContent =
        `${(coveredMetres / 1000).toFixed(1)} km covered · `
        + `${(remainingMetres / 1000).toFixed(1)} km remaining`;

      if (destinationMarker) liveMap.removeLayer(destinationMarker);
      destinationMarker = L.circleMarker(
        [route.destination.latitude, route.destination.longitude],
        {
          radius: 9,
          color: '#ffffff',
          weight: 3,
          fillColor: '#20a66a',
          fillOpacity: 1,
        }
      ).addTo(liveMap).bindTooltip(route.destination.name || 'School', {
        permanent: true,
        direction: 'top',
      });

      panel.classList.remove('hidden');
      const firstStep = route.steps && route.steps[0];
      nextTurn.textContent = firstStep
        ? `${firstStep.modifier ? firstStep.modifier + ' ' : ''}${firstStep.instruction}`
        : `Continue toward ${route.destination.name || 'school'}`;
      const distanceKm = route.distance_m ? `${(route.distance_m / 1000).toFixed(1)} km` : '';
      const durationMin = route.duration_s ? `${Math.max(1, Math.round(route.duration_s / 60))} min` : '';
      summary.textContent = [distanceKm, durationMin].filter(Boolean).join(' · ') || 'Live road route';
    } catch {
      const panel = document.getElementById('route-instructions');
      panel.classList.remove('hidden');
      document.getElementById('next-turn').textContent = 'Continue toward the school';
      document.getElementById('route-summary').textContent = 'Road route unavailable';
    }
  }

  function resetMapForChild() {
    routeChildId = null;
    if (busMarker && liveMap) liveMap.removeLayer(busMarker);
    if (routeLine && liveMap) liveMap.removeLayer(routeLine);
    if (navigationRoute && liveMap) liveMap.removeLayer(navigationRoute);
    if (travelledRoute && liveMap) liveMap.removeLayer(travelledRoute);
    if (destinationMarker && liveMap) liveMap.removeLayer(destinationMarker);
    stopMarkers.forEach((marker) => liveMap.removeLayer(marker));
    stopMarkers = [];
    busMarker = null;
    routeLine = null;
    navigationRoute = null;
    travelledRoute = null;
    destinationMarker = null;
    previousBusPosition = null;
    routeRequestPosition = null;
    routeRequestChildId = null;
  }

  async function start() {
    if (accessToken) {
      await loadParentDashboard();
    } else {
      showLogin();
    }
  }

  start();
})();
