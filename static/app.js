const form = document.querySelector('#chatForm');
const input = document.querySelector('#messageInput');
const sendButton = document.querySelector('#sendButton');
const messageList = document.querySelector('#messageList');
const welcome = document.querySelector('#welcome');
const chatList = document.querySelector('#chatList');
const sidebar = document.querySelector('#sidebar');
const backdrop = document.querySelector('#mobileBackdrop');
const savedTripList = document.querySelector('#savedTripList');
const accountButton = document.querySelector('#accountButton');
const accountStatus = document.querySelector('#accountStatus');
const authModal = document.querySelector('#authModal');
const authForm = document.querySelector('#authForm');
const authEmail = document.querySelector('#authEmail');
const authPassword = document.querySelector('#authPassword');
const authMessage = document.querySelector('#authMessage');
const authSubmit = document.querySelector('#authSubmit');
const authModeToggle = document.querySelector('#authModeToggle');
let authToken = sessionStorage.getItem('travel_access_token');
let authMode = 'login';

let chats = [createChat()];
let activeChat = chats[0];

function createChat() {
  return { id: crypto.randomUUID(), title: 'New trip', messages: [] };
}

function iconMarkup() {
  return '<span class="assistant-avatar" aria-hidden="true"><span></span></span>';
}

function renderChatList() {
  chatList.replaceChildren();
  chats.forEach((chat) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `history-item${chat === activeChat ? ' active' : ''}`;
    button.textContent = chat.title;
    button.title = chat.title;
    button.addEventListener('click', () => selectChat(chat));
    chatList.append(button);
  });
}

function renderAssistantMarkdown(element, markdown) {
  if (window.marked && window.DOMPurify) {
    element.innerHTML = window.DOMPurify.sanitize(
      window.marked.parse(markdown, { breaks: true, gfm: true })
    );
  } else {
    element.textContent = markdown;
  }
}


function renderHotelCards(container, hotels) {
  const section = document.createElement('section');
  section.className = 'hotel-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Hotel options';
  section.append(heading);
  const grid = document.createElement('div');
  grid.className = 'hotel-card-grid';
  hotels.forEach((hotel) => {
    const card = document.createElement('article');
    card.className = 'hotel-card';
    if (hotel.image_url && /^https?:\/\//i.test(hotel.image_url)) {
      const image = document.createElement('img');
      image.className = 'hotel-card-image';
      image.src = hotel.image_url;
      image.alt = hotel.name ? `Photo of ${hotel.name}` : 'Hotel photo';
      image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      image.onerror = () => image.remove();
      card.append(image);
    } else {
      const placeholder = document.createElement('div');
      placeholder.className = 'hotel-card-no-image';
      placeholder.textContent = 'Photo not provided by source';
      card.append(placeholder);
    }
    const body = document.createElement('div');
    body.className = 'hotel-card-body';
    const name = document.createElement('h4');
    name.textContent = hotel.name || 'Hotel listing';
    body.append(name);
    if (hotel.booking_url && /^https?:\/\//i.test(hotel.booking_url)) {
      const link = document.createElement('a');
      link.className = 'hotel-booking-link';
      link.href = hotel.booking_url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'View hotel / booking site ↗';
      body.append(link);
    } else {
      const noLink = document.createElement('span');
      noLink.className = 'hotel-no-link';
      noLink.textContent = 'Booking link not provided';
      body.append(noLink);
    }
    const details = [hotel.area, hotel.price, hotel.rating].filter(Boolean);
    if (details.length) {
      const meta = document.createElement('p');
      meta.className = 'hotel-card-meta';
      meta.textContent = details.join(' · ');
      body.append(meta);
    }
    card.append(body);
    grid.append(card);
  });
  section.append(grid);
  container.append(section);
}


function renderPlaceCards(container, places, route = null) {
  places = Array.isArray(places) ? places : [];
  const routeCoordinates = route && route.geometry && Array.isArray(route.geometry.coordinates) ? route.geometry.coordinates : [];
  if (!places.length && routeCoordinates.length < 2) return;
  const section = document.createElement('section');
  section.className = 'place-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Places to explore';
  section.append(heading);

  const mapped = places.filter((p) => Number.isFinite(Number(p.latitude)) && Number.isFinite(Number(p.longitude)));
  if ((mapped.length || routeCoordinates.length >= 2) && window.L) {
    const mapWrap = document.createElement('div');
    mapWrap.className = 'trip-map-wrap';
    const mapNode = document.createElement('div');
    mapNode.className = 'trip-map';
    mapNode.id = 'trip-map-' + crypto.randomUUID();
    mapNode.setAttribute('aria-label', 'Map of recommended places');
    mapWrap.append(mapNode);
    section.append(mapWrap);
    const map = window.L.map(mapNode, { scrollWheelZoom: false });
    window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a>',
      maxZoom: 19
    }).addTo(map);
    const bounds = [];
    if (routeCoordinates.length >= 2) {
      const latLngs = routeCoordinates.map((point) => [Number(point[1]), Number(point[0])]).filter((point) => Number.isFinite(point[0]) && Number.isFinite(point[1]));
      if (latLngs.length >= 2) {
        const line = window.L.polyline(latLngs, { color: '#326f9b', weight: 4, opacity: 0.78 }).addTo(map);
        line.bindPopup('OSRM driving route estimate — not public transport');
        bounds.push(...latLngs);
      }
    }
    mapped.forEach((place, index) => {
      const lat = Number(place.latitude);
      const lon = Number(place.longitude);
      const marker = window.L.circleMarker([lat, lon], {
        radius: 8, color: '#ffffff', weight: 2,
        fillColor: place.category === 'attraction' ? '#2d7657' : (place.category === 'cafe' ? '#bd8740' : '#547d9b'),
        fillOpacity: 0.95
      }).addTo(map);
      const popup = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = place.name || 'Place';
      const type = document.createElement('div');
      type.textContent = place.category || 'Place';
      popup.append(title, type);
      marker.bindPopup(popup);
      marker.bindTooltip(String(index + 1));
      bounds.push([lat, lon]);
    });
    if (bounds.length === 1) map.setView(bounds[0], 14);
    else if (bounds.length > 1) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 13 });
    else map.setView([20.5937, 78.9629], 5);
    requestAnimationFrame(() => map.invalidateSize());
  } else {
    const note = document.createElement('p');
    note.className = 'map-unavailable-note';
    note.textContent = 'Map pins are unavailable because the place provider did not return usable coordinates. Place links are still shown below.';
    section.append(note);
  }

  const grid = document.createElement('div');
  grid.className = 'place-card-grid';
  places.forEach((place) => {
    const card = document.createElement('article');
    card.className = 'place-card';
    if (place.image_url && /^https?:\/\//i.test(place.image_url)) {
      const image = document.createElement('img');
      image.className = 'place-card-image';
      image.src = place.image_url;
      image.alt = place.name ? 'Photo of ' + place.name : 'Place photo';
      image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      image.onerror = () => image.remove();
      card.append(image);
    } else {
      const placeholder = document.createElement('div');
      placeholder.className = 'place-card-no-image';
      placeholder.textContent = 'Photo not provided by source';
      card.append(placeholder);
    }
    const body = document.createElement('div');
    body.className = 'place-card-body';
    const name = document.createElement('h4');
    name.textContent = place.name || 'Place';
    body.append(name);
    const meta = [place.category, place.address];
    if (place.rating !== null && place.rating !== undefined) meta.push('Rating ' + place.rating);
    if (place.reviews !== null && place.reviews !== undefined) meta.push(String(place.reviews) + ' reviews');
    const details = document.createElement('p');
    details.className = 'place-card-meta';
    details.textContent = meta.filter(Boolean).join(' · ');
    body.append(details);
    const links = document.createElement('div');
    links.className = 'place-card-links';
    if (place.directions_url && /^https?:\/\//i.test(place.directions_url)) {
      const directions = document.createElement('a');
      directions.href = place.directions_url;
      directions.target = '_blank';
      directions.rel = 'noopener noreferrer';
      directions.textContent = 'Directions ↗';
      links.append(directions);
    }
    if (place.website && /^https?:\/\//i.test(place.website)) {
      const website = document.createElement('a');
      website.href = place.website;
      website.target = '_blank';
      website.rel = 'noopener noreferrer';
      website.textContent = 'Website ↗';
      links.append(website);
    }
    body.append(links);
    const source = document.createElement('small');
    source.className = 'place-card-source';
    source.textContent = 'Source: ' + (place.source || 'Provider listing') + (place.cached === true ? ' · cached listing' : '');
    body.append(source);
    card.append(body);
    grid.append(card);
  });
  section.append(grid);
  container.append(section);
}


function renderTripDashboard(container, dashboard) {
  if (!dashboard || typeof dashboard !== 'object') return;
  const budget = dashboard.budget || {};
  const section = document.createElement('section');
  section.className = 'trip-dashboard';
  section.setAttribute('aria-label', 'Trip planning dashboard');

  const heading = document.createElement('div');
  heading.className = 'dashboard-heading';
  const title = document.createElement('h3');
  title.textContent = 'Trip dashboard';
  const status = document.createElement('span');
  status.className = 'dashboard-status';
  status.textContent = budget.complete ? 'Budget coverage complete' : 'Cost coverage incomplete';
  heading.append(title, status);
  section.append(heading);

  const metrics = document.createElement('div');
  metrics.className = 'dashboard-metrics';
  const metricItems = [
    ['Known group subtotal', budget.group_total == null ? 'Not available' : new Intl.NumberFormat(undefined, { style: 'currency', currency: budget.currency || 'INR', maximumFractionDigits: 0 }).format(budget.group_total)],
    ['Per person', budget.per_person == null ? 'Not available' : new Intl.NumberFormat(undefined, { style: 'currency', currency: budget.currency || 'INR', maximumFractionDigits: 0 }).format(budget.per_person)],
    ['Remaining budget', budget.remaining == null ? 'Not calculable' : new Intl.NumberFormat(undefined, { style: 'currency', currency: budget.currency || 'INR', maximumFractionDigits: 0 }).format(budget.remaining)]
  ];
  metricItems.forEach(([label, value]) => {
    const card = document.createElement('article');
    card.className = 'dashboard-metric';
    const caption = document.createElement('span');
    caption.textContent = label;
    const strong = document.createElement('strong');
    strong.textContent = value;
    card.append(caption, strong);
    metrics.append(card);
  });
  section.append(metrics);

  const budgetBlock = document.createElement('div');
  budgetBlock.className = 'dashboard-block';
  const budgetTitle = document.createElement('h4');
  budgetTitle.textContent = 'Evidence-backed budget';
  budgetBlock.append(budgetTitle);
  const lines = Array.isArray(budget.items) ? budget.items : [];
  if (lines.length) {
    const list = document.createElement('ul');
    list.className = 'dashboard-cost-list';
    lines.forEach((line) => {
      const item = document.createElement('li');
      const copy = document.createElement('span');
      copy.textContent = `${line.category || 'Cost'} · ${line.description || 'Provider quote'}`;
      const amount = document.createElement('strong');
      amount.textContent = `${line.currency || budget.currency || ''} ${line.amount ?? '—'} · ${line.scope || 'scope unknown'}`;
      item.append(copy, amount);
      if (line.source_url && (line.source_url.startsWith('https://') || line.source_url.startsWith('http://'))) {
        const link = document.createElement('a');
        link.href = line.source_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = 'Source';
        item.append(link);
      }
      list.append(item);
    });
    budgetBlock.append(list);
  } else {
    const empty = document.createElement('p');
    empty.textContent = 'No comparable numeric provider quotes were returned. Costs are not guessed.';
    budgetBlock.append(empty);
  }
  if (Array.isArray(budget.missing_categories) && budget.missing_categories.length) {
    const missing = document.createElement('p');
    missing.className = 'dashboard-warning';
    missing.textContent = 'Missing cost categories: ' + budget.missing_categories.join(', ') + '. A remaining balance is therefore not shown.';
    budgetBlock.append(missing);
  }
  section.append(budgetBlock);

  const agents = dashboard.agents && typeof dashboard.agents === 'object' ? dashboard.agents : {};
  const agentBlock = document.createElement('div');
  agentBlock.className = 'dashboard-block';
  const agentTitle = document.createElement('h4');
  agentTitle.textContent = 'Research and verification';
  agentBlock.append(agentTitle);
  const agentList = document.createElement('div');
  agentList.className = 'dashboard-agent-list';
  Object.entries(agents).forEach(([name, detail]) => {
    const row = document.createElement('div');
    row.className = 'dashboard-agent';
    const label = document.createElement('span');
    label.textContent = name.replaceAll('_', ' ');
    const state = document.createElement('span');
    state.textContent = (detail && detail.status) || 'unknown';
    row.append(label, state);
    agentList.append(row);
  });
  if (!agentList.children.length) {
    const note = document.createElement('p');
    note.textContent = 'Agent status details were not returned.';
    agentBlock.append(note);
  } else {
    agentBlock.append(agentList);
  }
  section.append(agentBlock);

  const note = document.createElement('p');
  note.className = 'dashboard-disclaimer';
  note.textContent = 'Research results and displayed offers can change. No transport, hotel, restaurant or activity has been booked.';
  section.append(note);

  const saveButton = document.createElement('button');
  saveButton.type = 'button';
  saveButton.className = 'save-trip-button';
  saveButton.textContent = authToken ? 'Save this trip' : 'Sign in to save this trip';
  saveButton.addEventListener('click', async () => {
    if (!authToken) { showAuthModal(); return; }
    if (!dashboard.request_text || !dashboard.answer) return;
    saveButton.disabled = true;
    saveButton.textContent = 'Saving trip…';
    try {
      const response = await fetch('/api/trips', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + authToken },
        body: JSON.stringify({
          request_text: dashboard.request_text, answer: dashboard.answer,
          title: dashboard.request_text.trim().split(' ').slice(0, 7).join(' '),
          dashboard: { budget, agents, metrics: dashboard.metrics || {}, hotels: dashboard.hotels || [], places: dashboard.places || [], route: dashboard.route || null }
        })
      });
      if (response.status === 401) { signOut(); showAuthModal(); throw new Error('Your session expired. Please sign in again.'); }
      if (!response.ok) { const data = await response.json().catch(() => ({})); throw new Error(data.detail || 'Could not save this trip.'); }
      saveButton.textContent = 'Trip saved';
      await loadSavedTrips();
    } catch (error) {
      saveButton.disabled = false;
      saveButton.textContent = error.message || 'Save trip';
    }
  });
  section.append(saveButton);
  container.append(section);
}

function addMessage(role, text, loading = false, hotels = [], places = [], route = null, dashboard = null) {
  const row = document.createElement('div');
  row.className = `message ${role}${loading ? ' loading' : ''}`;
  if (role === 'assistant') row.innerHTML = iconMarkup();
  const content = document.createElement('div');
  content.className = 'message-content';
  if (loading) {
    content.setAttribute('aria-label', 'Assistant is thinking');
    content.innerHTML = '<span class="loading-dot"></span><span class="loading-dot"></span><span class="loading-dot"></span>';
  } else if (role === 'assistant') {
    renderAssistantMarkdown(content, text);
  } else {
    content.textContent = text;
  }
  row.append(content);
  if (role === 'assistant' && hotels.length) renderHotelCards(content, hotels);
  if (role === 'assistant' && (places.length || (route && route.geometry))) renderPlaceCards(content, places, route);
  if (role === 'assistant' && dashboard) renderTripDashboard(content, dashboard);
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [], places = [], route = null, dashboard = null }) => addMessage(role, text, false, hotels, places, route, dashboard));
  renderChatList();
}

function selectChat(chat) {
  activeChat = chat;
  renderMessages();
  closeSidebar();
  input.focus();
}

function startNewChat() {
  const chat = createChat();
  chats.unshift(chat);
  selectChat(chat);
}

function closeSidebar() {
  sidebar.classList.remove('open');
  backdrop.classList.remove('visible');
}

async function sendMessage(message) {
  const text = message.trim();
  if (!text || sendButton.disabled) return;

  const chat = activeChat;
  welcome.hidden = true;
  chat.messages.push({ role: 'user', text });
  if (chat.messages.length === 1) chat.title = text.split(/\s+/).slice(0, 5).join(' ');
  addMessage('user', text);
  renderChatList();
  input.value = '';
  input.style.height = 'auto';
  sendButton.disabled = true;

  const assistant = addMessage('assistant', '', false);
  const agentProgress = document.createElement('div');
  agentProgress.className = 'agent-progress';
  agentProgress.setAttribute('aria-live', 'polite');
  const answerContent = document.createElement('div');
  answerContent.className = 'message-answer';
  assistant.content.replaceChildren(agentProgress, answerContent);
  assistant.content = answerContent;
  const agentProgressRows = new Map();
  assistant.row.classList.add('streaming');
  assistant.content.classList.add('stream-status');
  assistant.content.textContent = 'Connecting to travel research…';
  let answer = '';
  let hotelCards = [];
  let placeCards = [];
  let roadRoute = null;
  let dashboard = null;

  try {
    const response = await fetch('/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Accept': 'text/event-stream' },
      body: JSON.stringify({ message: text, thread_id: chat.id }),
    });
    if (!response.ok) {
      let detail = 'Something went wrong. Please try again.';
      try {
        const errorData = await response.json();
        detail = errorData.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    if (!response.body) throw new Error('Streaming is not supported by this browser.');

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let completed = false;

    const handleEvent = (eventText) => {
      const line = eventText.split(/\r?\n/).find((item) => item.startsWith('data: '));
      if (!line) return;
      const event = JSON.parse(line.slice(6));
      if (event.type === 'status') {
        if (event.agent) {
          let progressRow = agentProgressRows.get(event.agent);
          if (!progressRow) {
            progressRow = document.createElement('div');
            progressRow.className = 'agent-progress-row';
            agentProgressRows.set(event.agent, progressRow);
            agentProgress.append(progressRow);
          }
          progressRow.textContent = event.content || (event.agent + ': ' + (event.status || 'running'));
          progressRow.dataset.status = event.status || 'running';
        }
        if (!answer) {
          assistant.content.textContent = event.content;
          assistant.content.classList.add('stream-status');
        }
      } else if (event.type === 'agent_result') {
        let progressRow = agentProgressRows.get(event.agent);
        if (!progressRow) {
          progressRow = document.createElement('div');
          progressRow.className = 'agent-progress-row';
          agentProgressRows.set(event.agent, progressRow);
          agentProgress.append(progressRow);
        }
        progressRow.textContent = event.agent.replaceAll('_', ' ') + ' · ' + (event.status || 'completed') + ' · ' + (event.content || 'result received');
        progressRow.dataset.status = event.status || 'completed';
      } else if (event.type === 'token') {
        answer += event.content;
        assistant.content.classList.remove('stream-status');
        renderAssistantMarkdown(assistant.content, answer);
        if (activeChat === chat) messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'auto' });
      } else if (event.type === 'error') {
        throw new Error(event.content);
      } else if (event.type === 'done') {
        hotelCards = Array.isArray(event.hotel_cards) ? event.hotel_cards : [];
        placeCards = Array.isArray(event.place_cards) ? event.place_cards : [];
        roadRoute = event.road_route || null;
        dashboard = { budget: event.budget_summary || {}, agents: event.agent_statuses || {}, metrics: event.metrics || {}, request_text: text, answer, hotels: hotelCards, places: placeCards, route: roadRoute };
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
        if (placeCards.length || (roadRoute && roadRoute.geometry)) renderPlaceCards(assistant.content, placeCards, roadRoute);
        renderTripDashboard(assistant.content, dashboard);
        completed = true;
      }
    };

    while (!completed) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split(/\r?\n\r?\n/);
      buffer = events.pop() || '';
      for (const eventText of events) handleEvent(eventText);
    }
    buffer += decoder.decode();
    if (buffer.trim()) handleEvent(buffer);

    if (!answer) throw new Error('The assistant returned an empty response. Check server logs.');
    chat.messages.push({ role: 'assistant', text: answer, hotels: hotelCards, places: placeCards, route: roadRoute, dashboard });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, hotels: hotelCards, places: placeCards, route: roadRoute });
  } finally {
    assistant.row.classList.remove('streaming');
    sendButton.disabled = false;
    input.focus();
  }
}


function showAuthModal() {
  authMessage.textContent = '';
  authModal.hidden = false;
  authEmail.focus();
}

function closeAuthModal() { authModal.hidden = true; }

function setSignedIn(user) {
  accountStatus.textContent = user.email;
  accountButton.textContent = 'Sign out';
  document.querySelectorAll('.save-trip-button').forEach((button) => { if (!button.disabled) button.textContent = 'Save this trip'; });
  loadSavedTrips();
}

function signOut() {
  sessionStorage.removeItem('travel_access_token');
  authToken = null;
  accountStatus.textContent = 'Guest workspace';
  accountButton.textContent = 'Sign in';
  document.querySelectorAll('.save-trip-button').forEach((button) => { if (!button.disabled) button.textContent = 'Sign in to save this trip'; });
  savedTripList.replaceChildren();
}

function setAuthMode(mode) {
  authMode = mode;
  const registering = mode === 'register';
  document.querySelector('#authTitle').textContent = registering ? 'Create your travel account' : 'Sign in to save trips';
  authSubmit.textContent = registering ? 'Create account' : 'Sign in';
  authModeToggle.textContent = registering ? 'I already have an account' : 'Create a new account';
  authPassword.autocomplete = registering ? 'new-password' : 'current-password';
  authMessage.textContent = registering ? 'Use at least 12 characters for your password.' : '';
}

async function loadSavedTrips() {
  if (!authToken) return;
  try {
    const response = await fetch('/api/trips', { headers: { 'Authorization': 'Bearer ' + authToken } });
    if (response.status === 401) { signOut(); return; }
    if (!response.ok) throw new Error('Saved trips unavailable');
    const data = await response.json();
    savedTripList.replaceChildren();
    (data.trips || []).forEach((trip) => {
      const row = document.createElement('div');
      row.className = 'saved-trip-entry';
      const open = document.createElement('button');
      open.type = 'button'; open.className = 'history-item'; open.textContent = trip.title || 'Saved trip';
      open.addEventListener('click', () => openSavedTrip(trip.id));
      const remove = document.createElement('button');
      remove.type = 'button'; remove.className = 'saved-trip-delete'; remove.textContent = '×';
      remove.setAttribute('aria-label', 'Delete ' + (trip.title || 'saved trip'));
      remove.addEventListener('click', () => deleteSavedTrip(trip.id));
      row.append(open, remove); savedTripList.append(row);
    });
  } catch (error) {
    savedTripList.textContent = 'Could not load saved trips.';
  }
}

async function openSavedTrip(tripId) {
  const response = await fetch('/api/trips/' + encodeURIComponent(tripId), { headers: { 'Authorization': 'Bearer ' + authToken } });
  if (!response.ok) return;
  const trip = await response.json();
  const dashboard = { ...(trip.dashboard || {}), request_text: trip.request_text, answer: trip.answer };
  const chat = { id: trip.id, title: trip.title || 'Saved trip', messages: [
    { role: 'user', text: trip.request_text },
    { role: 'assistant', text: trip.answer, dashboard, hotels: dashboard.hotels || [], places: dashboard.places || [], route: dashboard.route || null }
  ] };
  chats.unshift(chat);
  selectChat(chat);
}

async function deleteSavedTrip(tripId) {
  const response = await fetch('/api/trips/' + encodeURIComponent(tripId), {
    method: 'DELETE', headers: { 'Authorization': 'Bearer ' + authToken }
  });
  if (response.ok) loadSavedTrips();
}

authForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  authMessage.textContent = ''; authSubmit.disabled = true;
  try {
    const response = await fetch('/api/auth/' + authMode, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: authEmail.value.trim(), password: authPassword.value })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'Account request failed.');
    authToken = data.access_token;
    sessionStorage.setItem('travel_access_token', authToken);
    setSignedIn(data.user); closeAuthModal(); authPassword.value = '';
  } catch (error) { authMessage.textContent = error.message || 'Could not sign in.'; }
  finally { authSubmit.disabled = false; }
});

authModeToggle.addEventListener('click', () => setAuthMode(authMode === 'login' ? 'register' : 'login'));
document.querySelector('#closeAuth').addEventListener('click', closeAuthModal);
authModal.addEventListener('click', (event) => { if (event.target === authModal) closeAuthModal(); });
accountButton.addEventListener('click', () => { if (authToken) signOut(); else showAuthModal(); });
if (authToken) {
  fetch('/api/auth/me', { headers: { 'Authorization': 'Bearer ' + authToken } })
    .then((response) => response.ok ? response.json() : Promise.reject(new Error('Session expired')))
    .then((data) => setSignedIn(data.user))
    .catch(() => signOut());
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  sendMessage(input.value);
});

input.addEventListener('input', () => {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
});

input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.querySelector('#newChat').addEventListener('click', startNewChat);
document.querySelector('#openSidebar').addEventListener('click', () => {
  sidebar.classList.add('open');
  backdrop.classList.add('visible');
});
document.querySelector('#closeSidebar').addEventListener('click', closeSidebar);
backdrop.addEventListener('click', closeSidebar);
document.querySelectorAll('.suggestion').forEach((button) => {
  button.addEventListener('click', () => sendMessage(button.dataset.prompt));
});

document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    startNewChat();
  }
  if (event.key === 'Escape') closeSidebar();
});

renderChatList();
