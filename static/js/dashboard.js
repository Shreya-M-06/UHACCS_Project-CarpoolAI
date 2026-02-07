/**
 * DASHBOARD.JS - All dashboard interactivity
 * ============================================
 *
 * KEY TECHNOLOGIES:
 *
 * 1. PHOTON API (Address Autocomplete)
 *    - Free, open-source geocoder powered by OpenStreetMap
 *    - No API key needed, no usage limits for reasonable use
 *    - Endpoint: https://photon.komoot.io/api/
 *    - Returns lat/lng + formatted address, like Google Maps
 *
 * 2. LEAFLET.JS (Maps)
 *    - Free, open-source map library
 *    - Uses OpenStreetMap tiles (free)
 *    - Draws markers, routes, popups
 *
 * 3. OSRM (Route Display)
 *    - Routes come from the Python backend via OSRM
 *    - Frontend draws the GeoJSON polyline on the map
 */

// ═══════════════════════════════════════════════════════════════
//  TAB NAVIGATION
// ═══════════════════════════════════════════════════════════════

document.querySelectorAll('.tab').forEach(tab => {
    tab.addEventListener('click', () => {
        // Deactivate all
        document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));

        // Activate clicked
        tab.classList.add('active');
        const panelId = 'panel-' + tab.dataset.tab;
        document.getElementById(panelId).classList.add('active');

        // Load data for activated tab
        switch (tab.dataset.tab) {
            case 'my-trips': loadTrips(); break;
            case 'matches': loadMatches(); break;
            case 'friends': loadFriends(); break;
            case 'notifications': loadNotifications(); break;
        }
    });
});


// ═══════════════════════════════════════════════════════════════
//  ADDRESS AUTOCOMPLETE (Photon API - Free, no API key!)
// ═══════════════════════════════════════════════════════════════

/**
 * How Photon works:
 * - Send a GET request to https://photon.komoot.io/api/?q=<query>
 * - Returns GeoJSON features with coordinates and address parts
 * - We debounce the input to avoid spamming the API
 * - Each result shows name + city + country
 * - On selection, we store lat/lng in hidden fields
 */

let searchTimeout = null;

function setupAutocomplete(inputId, dropdownId, latId, lngId, addrId) {
    const input = document.getElementById(inputId);
    const dropdown = document.getElementById(dropdownId);

    input.addEventListener('input', () => {
        const query = input.value.trim();
        if (query.length < 3) {
            dropdown.classList.remove('active');
            return;
        }

        // Debounce: wait 300ms after user stops typing
        clearTimeout(searchTimeout);
        searchTimeout = setTimeout(() => searchAddress(query, dropdown, latId, lngId, addrId, input), 300);
    });

    // Close dropdown when clicking outside
    document.addEventListener('click', (e) => {
        if (!input.contains(e.target) && !dropdown.contains(e.target)) {
            dropdown.classList.remove('active');
        }
    });
}

async function searchAddress(query, dropdown, latId, lngId, addrId, input) {
    try {
        // Photon API - free geocoding powered by OpenStreetMap
        const url = `https://photon.komoot.io/api/?q=${encodeURIComponent(query)}&limit=6`;
        const res = await fetch(url);
        const data = await res.json();

        dropdown.innerHTML = '';

        if (data.features && data.features.length > 0) {
            data.features.forEach(feature => {
                const props = feature.properties;
                const coords = feature.geometry.coordinates; // [lng, lat]

                // Build display name
                const name = props.name || '';
                const city = props.city || props.county || '';
                const state = props.state || '';
                const country = props.country || '';
                const detail = [city, state, country].filter(Boolean).join(', ');

                const option = document.createElement('div');
                option.className = 'location-option';
                option.innerHTML = `
                    <span class="loc-icon">📍</span>
                    <span class="loc-text">
                        <span class="loc-name">${name || detail}</span>
                        ${name ? `<span class="loc-detail">${detail}</span>` : ''}
                    </span>
                `;

                option.addEventListener('click', () => {
                    const fullAddress = [name, detail].filter(Boolean).join(', ');
                    input.value = fullAddress;
                    document.getElementById(latId).value = coords[1]; // lat
                    document.getElementById(lngId).value = coords[0]; // lng
                    document.getElementById(addrId).value = fullAddress;
                    dropdown.classList.remove('active');
                    updateTripMap();
                });

                dropdown.appendChild(option);
            });
            dropdown.classList.add('active');
        } else {
            dropdown.classList.remove('active');
        }
    } catch (err) {
        console.error('Geocoding error:', err);
    }
}

// Initialize autocomplete for both location inputs
setupAutocomplete('startInput', 'startDropdown', 'startLat', 'startLng', 'startAddress');
setupAutocomplete('destInput', 'destDropdown', 'destLat', 'destLng', 'destAddress');


// ═══════════════════════════════════════════════════════════════
//  MAP (Leaflet.js + OpenStreetMap - 100% Free)
// ═══════════════════════════════════════════════════════════════

/**
 * Leaflet uses OpenStreetMap tiles which are free and open.
 * We create custom colored markers for start/destination/pickups.
 */

let tripMap = null;
let tripMarkers = [];

function initTripMap() {
    if (tripMap) return;

    tripMap = L.map('tripMap', {
        zoomControl: true,
        attributionControl: true
    }).setView([40.49, -74.45], 11); // Default: New Brunswick area

    // OpenStreetMap tile layer (FREE)
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/">CARTO</a>',
        maxZoom: 19
    }).addTo(tripMap);
}

function createMarker(lat, lng, type, label) {
    const colors = {
        start: '#3b82f6',
        dest: '#22c55e',
        pickup: '#14b8a6'
    };

    const icon = L.divIcon({
        className: 'custom-marker',
        html: `<div class="marker-pin marker-${type}">${label || ''}</div>`,
        iconSize: [28, 28],
        iconAnchor: [14, 14]
    });

    return L.marker([lat, lng], { icon });
}

function updateTripMap() {
    initTripMap();

    // Clear existing markers
    tripMarkers.forEach(m => tripMap.removeLayer(m));
    tripMarkers = [];

    const startLat = parseFloat(document.getElementById('startLat').value);
    const startLng = parseFloat(document.getElementById('startLng').value);
    const destLat = parseFloat(document.getElementById('destLat').value);
    const destLng = parseFloat(document.getElementById('destLng').value);

    const bounds = [];

    if (startLat && startLng) {
        const m = createMarker(startLat, startLng, 'start', 'A');
        m.addTo(tripMap).bindPopup('Start: ' + (document.getElementById('startAddress').value || 'Starting point'));
        tripMarkers.push(m);
        bounds.push([startLat, startLng]);
    }

    if (destLat && destLng) {
        const m = createMarker(destLat, destLng, 'dest', 'B');
        m.addTo(tripMap).bindPopup('Destination: ' + (document.getElementById('destAddress').value || 'Destination'));
        tripMarkers.push(m);
        bounds.push([destLat, destLng]);
    }

    if (bounds.length === 2) {
        tripMap.fitBounds(bounds, { padding: [50, 50] });
    } else if (bounds.length === 1) {
        tripMap.setView(bounds[0], 13);
    }
}

// Initialize map on page load
setTimeout(initTripMap, 100);


// ═══════════════════════════════════════════════════════════════
//  TRIP FORM SUBMISSION
// ═══════════════════════════════════════════════════════════════

function toggleSeats() {
    const hasCar = document.getElementById('hasCar').checked;
    document.getElementById('seatsGroup').style.display = hasCar ? 'block' : 'none';
}

document.getElementById('tripForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const startLat = document.getElementById('startLat').value;
    const startLng = document.getElementById('startLng').value;
    const destLat = document.getElementById('destLat').value;
    const destLng = document.getElementById('destLng').value;

    if (!startLat || !destLat) {
        alert('Please select addresses from the dropdown suggestions.');
        return;
    }

    const tripData = {
        trip_date: document.getElementById('tripDate').value,
        trip_time: document.getElementById('tripTime').value,
        flexibility_minutes: parseInt(document.getElementById('flexibility').value),
        start_address: document.getElementById('startAddress').value,
        start_lat: parseFloat(startLat),
        start_lng: parseFloat(startLng),
        dest_address: document.getElementById('destAddress').value,
        dest_lat: parseFloat(destLat),
        dest_lng: parseFloat(destLng),
        has_car: document.getElementById('hasCar').checked,
        available_seats: parseInt(document.getElementById('seats').value) || 0
    };

    const resultDiv = document.getElementById('matchResult');

    try {
        const data = await api('/api/trips', 'POST', tripData);
        resultDiv.style.display = 'block';

        if (data.matches_found > 0) {
            resultDiv.className = 'match-result success';
            resultDiv.innerHTML = `
                🎉 <strong>Trip created!</strong> Found <strong>${data.matches_found} carpool match${data.matches_found > 1 ? 'es' : ''}</strong>!
                Check the <strong>Matches</strong> tab to see your rides.
            `;
        } else {
            resultDiv.className = 'match-result info';
            resultDiv.innerHTML = `
                ✅ <strong>Trip created!</strong> No matches yet — we'll notify you when a friend's trip aligns with yours.
                Make sure you have friends added on the <strong>Friends</strong> tab!
            `;
        }

        // Reset form
        document.getElementById('tripForm').reset();
        document.getElementById('seatsGroup').style.display = 'none';
        ['startLat','startLng','startAddress','destLat','destLng','destAddress'].forEach(id => {
            document.getElementById(id).value = '';
        });

    } catch (err) {
        resultDiv.style.display = 'block';
        resultDiv.className = 'match-result info';
        resultDiv.textContent = 'Error: ' + err.message;
    }
});


// ═══════════════════════════════════════════════════════════════
//  MY TRIPS TAB
// ═══════════════════════════════════════════════════════════════

async function loadTrips() {
    const container = document.getElementById('tripsList');
    try {
        const trips = await api('/api/trips');

        if (trips.length === 0) {
            container.innerHTML = `
                <div class="empty-state">
                    <div class="empty-icon">📋</div>
                    <p>No trip requests yet. Create one from the New Trip tab!</p>
                </div>
            `;
            return;
        }

        container.innerHTML = trips.map(t => `
            <div class="card">
                <div class="card-head">
                    <h3>${formatDate(t.trip_date)}</h3>
                    <span class="card-status status-${t.status}">${t.status}</span>
                </div>
                <div class="card-detail">
                    <span class="icon">🕐</span>
                    <span class="value">${formatTime(t.trip_time)} (±${t.flexibility_minutes} min)</span>
                </div>
                <div class="card-detail">
                    <span class="icon">📍</span>
                    <span class="label">From:</span>
                    <span class="value">${t.start_address}</span>
                </div>
                <div class="card-detail">
                    <span class="icon">🎯</span>
                    <span class="label">To:</span>
                    <span class="value">${t.dest_address}</span>
                </div>
                <div class="card-detail">
                    <span class="icon">${t.has_car ? '🚗' : '🙋'}</span>
                    <span class="value">${t.has_car ? `Driving (${t.available_seats} seats)` : 'Need a ride'}</span>
                </div>
                ${t.status === 'open' ? `
                    <div class="card-actions">
                        <button class="btn btn-outline btn-sm" onclick="cancelTrip(${t.id})">Cancel Trip</button>
                    </div>
                ` : ''}
            </div>
        `).join('');
    } catch (err) {
        container.innerHTML = `<p class="loading">Error loading trips</p>`;
    }
}

async function cancelTrip(id) {
    if (!confirm('Cancel this trip request?')) return;
    try {
        await api(`/api/trips/${id}`, 'DELETE');
        loadTrips();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}


// ═══════════════════════════════════════════════════════════════
//  MATCHES TAB
// ═══════════════════════════════════════════════════════════════

let matchMap = null;

async function loadMatches() {
    const container = document.getElementById('matchesList');
    try {
        const matches = await api('/api/matches');

        if (matches.length === 0) {
            container.innerHTML = `
                <div class="empty-state">
                    <div class="empty-icon">🚗</div>
                    <p>No matches yet. Create a trip and make sure you have friends on the app!</p>
                </div>
            `;
            document.getElementById('matchMap').style.display = 'none';
            return;
        }

        container.innerHTML = matches.map(m => `
            <div class="card" onclick="showMatchRoute(${JSON.stringify(m).replace(/"/g, '&quot;')})">
                <div class="card-head">
                    <h3>${m.is_driver ? '🚗 You\'re driving' : '🙋 ' + m.driver + ' is driving'}</h3>
                    <span class="match-score">${m.match_score.toFixed(0)}%</span>
                </div>
                <div class="card-detail">
                    <span class="icon">📅</span>
                    <span class="value">${formatDate(m.trip_date)} at ${formatTime(m.trip_time)}</span>
                </div>
                <div class="card-detail">
                    <span class="icon">🎯</span>
                    <span class="value">${m.destination}</span>
                </div>
                <span class="card-status status-${m.status}">${m.status}</span>

                <div class="match-members">
                    <div class="member-row">
                        <div class="member-avatar">${m.driver[0]}</div>
                        <span><strong>${m.driver}</strong> (driver) — ${m.driver_start}</span>
                    </div>
                    ${m.members.map(mem => `
                        <div class="member-row">
                            <div class="member-avatar">${mem.username[0]}</div>
                            <span><strong>${mem.username}</strong> (pickup #${mem.pickup_order}) — ${mem.start_address}</span>
                        </div>
                    `).join('')}
                </div>

                ${m.route_data ? `
                    <div class="card-detail" style="margin-top:8px;">
                        <span class="icon">🗺️</span>
                        <span class="value">Route: ${m.route_data.distance_km.toFixed(1)} km, ~${m.route_data.duration_minutes.toFixed(0)} min</span>
                    </div>
                ` : ''}

                <div class="card-actions">
                    ${m.status === 'proposed' ? `
                        <button class="btn btn-primary btn-sm" onclick="event.stopPropagation(); respondMatch(${m.id}, 'accept')">Accept</button>
                        <button class="btn btn-outline btn-sm" onclick="event.stopPropagation(); respondMatch(${m.id}, 'decline')">Decline</button>
                    ` : ''}
                </div>
            </div>
        `).join('');

    } catch (err) {
        container.innerHTML = `<p class="loading">Error loading matches</p>`;
    }
}

function showMatchRoute(match) {
    const mapDiv = document.getElementById('matchMap');
    mapDiv.style.display = 'block';

    if (!matchMap) {
        matchMap = L.map('matchMap').setView([40.5, -74.2], 10);
        L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
            attribution: '&copy; OSM &copy; CARTO',
            maxZoom: 19
        }).addTo(matchMap);
    }

    // Clear previous
    matchMap.eachLayer(l => {
        if (l instanceof L.Marker || l instanceof L.GeoJSON) matchMap.removeLayer(l);
    });

    const bounds = [];

    // Driver start
    const dStart = createMarker(match.driver_start_lat, match.driver_start_lng, 'start', 'D');
    dStart.addTo(matchMap).bindPopup(`Driver: ${match.driver}`);
    bounds.push([match.driver_start_lat, match.driver_start_lng]);

    // Pickup points
    match.members.forEach((mem, i) => {
        const m = createMarker(mem.start_lat, mem.start_lng, 'pickup', `${i+1}`);
        m.addTo(matchMap).bindPopup(`Pickup: ${mem.username}`);
        bounds.push([mem.start_lat, mem.start_lng]);
    });

    // Destination
    const dest = createMarker(match.dest_lat, match.dest_lng, 'dest', '★');
    dest.addTo(matchMap).bindPopup(`Destination: ${match.destination}`);
    bounds.push([match.dest_lat, match.dest_lng]);

    // Draw route if available
    if (match.route_data && match.route_data.geometry) {
        L.geoJSON(match.route_data.geometry, {
            style: {
                color: '#3b82f6',
                weight: 4,
                opacity: 0.8
            }
        }).addTo(matchMap);
    }

    matchMap.fitBounds(bounds, { padding: [40, 40] });
    matchMap.invalidateSize();

    // Scroll to map
    mapDiv.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

async function respondMatch(matchId, action) {
    try {
        await api(`/api/matches/${matchId}/respond`, 'POST', { action });
        loadMatches();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}

async function runMatching() {
    try {
        const data = await api('/api/match/run', 'POST');
        alert(`AI Matching complete! ${data.matches_created} new match(es) found.`);
        loadMatches();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}


// ═══════════════════════════════════════════════════════════════
//  FRIENDS TAB
// ═══════════════════════════════════════════════════════════════

let friendSearchTimeout = null;

document.getElementById('friendSearch').addEventListener('input', (e) => {
    clearTimeout(friendSearchTimeout);
    const q = e.target.value.trim();
    if (q.length < 2) {
        document.getElementById('userSearchResults').innerHTML = '';
        return;
    }
    friendSearchTimeout = setTimeout(() => searchUsers(q), 300);
});

async function searchUsers(query) {
    const container = document.getElementById('userSearchResults');
    try {
        const users = await api(`/api/users/search?q=${encodeURIComponent(query)}`);
        container.innerHTML = users.map(u => `
            <div class="search-result-item">
                <span>${u.username}</span>
                ${u.status === 'none' ? `
                    <button class="btn btn-primary btn-sm" onclick="addFriend('${u.username}')">Add</button>
                ` : `<span class="card-status status-${u.status === 'accepted' ? 'matched' : 'open'}">${u.status}</span>`}
            </div>
        `).join('');
    } catch (err) {
        container.innerHTML = '';
    }
}

async function sendFriendRequest() {
    const input = document.getElementById('friendSearch');
    const username = input.value.trim();
    if (!username) return;

    try {
        const data = await api('/api/friends/request', 'POST', { username });
        alert(data.message);
        input.value = '';
        document.getElementById('userSearchResults').innerHTML = '';
        loadFriends();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}

async function addFriend(username) {
    try {
        const data = await api('/api/friends/request', 'POST', { username });
        alert(data.message);
        loadFriends();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}

async function loadFriends() {
    // Load accepted friends
    const friendsContainer = document.getElementById('friendsList');
    try {
        const friends = await api('/api/friends');

        if (friends.length === 0) {
            friendsContainer.innerHTML = `
                <div class="empty-state">
                    <div class="empty-icon">👥</div>
                    <p>No friends yet. Add friends by username above!</p>
                </div>
            `;
        } else {
            friendsContainer.innerHTML = `
                <h3>Your Friends (${friends.length})</h3>
                ${friends.map(f => `
                    <div class="friend-card">
                        <div class="friend-info">
                            <div class="friend-avatar">${f.username[0].toUpperCase()}</div>
                            <div>
                                <strong>${f.username}</strong>
                                <br><span style="color:var(--text-muted);font-size:0.82rem">${f.email}</span>
                            </div>
                        </div>
                    </div>
                `).join('')}
            `;
        }
    } catch (err) {
        friendsContainer.innerHTML = '<p class="loading">Error loading friends</p>';
    }

    // Load pending requests
    const pendingContainer = document.getElementById('pendingRequests');
    try {
        const pending = await api('/api/friends/pending');
        if (pending.length > 0) {
            pendingContainer.innerHTML = `
                <h3>Pending Friend Requests (${pending.length})</h3>
                ${pending.map(p => `
                    <div class="friend-card">
                        <div class="friend-info">
                            <div class="friend-avatar">${p.username[0].toUpperCase()}</div>
                            <strong>${p.username}</strong>
                        </div>
                        <div>
                            <button class="btn btn-primary btn-sm" onclick="respondFriend(${p.user_id}, 'accept')">Accept</button>
                            <button class="btn btn-outline btn-sm" onclick="respondFriend(${p.user_id}, 'reject')">Decline</button>
                        </div>
                    </div>
                `).join('')}
            `;

            // Update badge
            const badge = document.getElementById('friendBadge');
            badge.textContent = pending.length;
            badge.style.display = 'inline';
        } else {
            pendingContainer.innerHTML = '';
            document.getElementById('friendBadge').style.display = 'none';
        }
    } catch (err) {
        pendingContainer.innerHTML = '';
    }
}

async function respondFriend(userId, action) {
    try {
        await api('/api/friends/respond', 'POST', { user_id: userId, action });
        loadFriends();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}


// ═══════════════════════════════════════════════════════════════
//  NOTIFICATIONS TAB
// ═══════════════════════════════════════════════════════════════

async function loadNotifications() {
    const container = document.getElementById('notifList');
    try {
        const notifs = await api('/api/notifications');

        if (notifs.length === 0) {
            container.innerHTML = `
                <div class="empty-state">
                    <div class="empty-icon">🔔</div>
                    <p>No notifications yet.</p>
                </div>
            `;
            return;
        }

        container.innerHTML = notifs.map(n => `
            <div class="notif-item ${n.is_read ? '' : 'unread'}">
                <div class="notif-msg">${n.message}</div>
                <div class="notif-time">${timeAgo(n.created_at)}</div>
            </div>
        `).join('');

        // Update badge
        const unread = notifs.filter(n => !n.is_read).length;
        const badge = document.getElementById('notifBadge');
        badge.textContent = unread;
        badge.style.display = unread > 0 ? 'inline' : 'none';
    } catch (err) {
        container.innerHTML = '<p class="loading">Error loading notifications</p>';
    }
}

async function markAllRead() {
    try {
        await api('/api/notifications/read', 'POST');
        loadNotifications();
    } catch (err) {
        alert('Error: ' + err.message);
    }
}


// ═══════════════════════════════════════════════════════════════
//  INIT - Set default date to tomorrow
// ═══════════════════════════════════════════════════════════════
const tomorrow = new Date();
tomorrow.setDate(tomorrow.getDate() + 1);
const dateInput = document.getElementById('tripDate');
if (dateInput) {
    dateInput.value = tomorrow.toISOString().split('T')[0];
    dateInput.min = new Date().toISOString().split('T')[0];
}
