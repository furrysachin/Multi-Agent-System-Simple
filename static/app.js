const form = document.querySelector('#chatForm');
const input = document.querySelector('#messageInput');
const sendButton = document.querySelector('#sendButton');
const messageList = document.querySelector('#messageList');
const welcome = document.querySelector('#welcome');
const chatList = document.querySelector('#chatList');
const sidebar = document.querySelector('#sidebar');
const backdrop = document.querySelector('#mobileBackdrop');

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


function renderBudgetCard(container, budget) {
  if (!budget || !Number.isFinite(Number(budget.total_budget))) return;
  const section = document.createElement('section');
  section.className = 'budget-summary';
  const heading = document.createElement('h3');
  heading.textContent = 'Budget overview';
  section.append(heading);

  const grid = document.createElement('div');
  grid.className = 'budget-summary-grid';
  const amount = document.createElement('div');
  amount.className = 'budget-summary-item';
  const amountLabel = document.createElement('span');
  amountLabel.textContent = 'Your total budget';
  const amountValue = document.createElement('strong');
  const currencyLabel = String(budget.currency || 'INR');
  const currencyCode = currencyLabel === '₹' ? 'INR'
    : currencyLabel === String.fromCharCode(36) ? 'USD'
    : currencyLabel === '€' ? 'EUR'
    : currencyLabel === '¥' ? 'JPY'
    : currencyLabel.toUpperCase();
  amountValue.textContent = new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: currencyCode, maximumFractionDigits: 0
  }).format(Number(budget.total_budget));
  amount.append(amountLabel, amountValue);

  const travelers = document.createElement('div');
  travelers.className = 'budget-summary-item';
  const travelersLabel = document.createElement('span');
  travelersLabel.textContent = 'Travelers';
  const travelersValue = document.createElement('strong');
  travelersValue.textContent = String(budget.travelers || 1);
  travelers.append(travelersLabel, travelersValue);
  grid.append(amount, travelers);

  const money = (value) => new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: currencyCode, maximumFractionDigits: 0
  }).format(Number(value));
  if (budget.known_group_cost !== null && budget.known_group_cost !== undefined) {
    const known = document.createElement('div');
    known.className = 'budget-summary-item';
    const knownLabel = document.createElement('span');
    knownLabel.textContent = 'Known provider quotes · group';
    const knownValue = document.createElement('strong');
    knownValue.textContent = money(budget.known_group_cost);
    known.append(knownLabel, knownValue);
    grid.append(known);
  }
  if (budget.remaining !== null && budget.remaining !== undefined && budget.complete === true) {
    const remaining = document.createElement('div');
    remaining.className = 'budget-summary-item';
    const remainingLabel = document.createElement('span');
    remainingLabel.textContent = 'Remaining · verified categories';
    const remainingValue = document.createElement('strong');
    remainingValue.textContent = money(budget.remaining);
    remaining.append(remainingLabel, remainingValue);
    grid.append(remaining);
  }
  section.append(grid);

  const note = document.createElement('p');
  note.className = 'budget-summary-note';
  const missing = Array.isArray(budget.missing_categories) ? budget.missing_categories : [];
  note.textContent = (budget.note || 'This is your stated budget cap, not a confirmed trip quote.') +
    (missing.length ? ' Missing price categories: ' + missing.join(', ').replaceAll('_', ' ') + '.' : '');
  section.append(note);
  container.append(section);
}


function renderAgentStatusCard(container, statuses) {
  if (!statuses || typeof statuses !== 'object' || !Object.keys(statuses).length) return;
  const section = document.createElement('section');
  section.className = 'agent-status-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Agent execution';
  section.append(heading);

  const labels = {
    request_analyzer: 'Request analyzer',
    flight_agent: 'Flight status research',
    flight_fares_agent: 'Flight fares API',
    hotel_api_agent: 'Hotel API',
    accommodation_agent: 'Hotel research',
    train_api_agent: 'Indian train API',
    bus_api_agent: 'BusPlease API',
    transport_agent: 'Transport research',
    food_places_agent: 'Restaurants and cafes API',
    food_agent: 'Food research',
    sightseeing_places_agent: 'Sightseeing places API',
    sightseeing_agent: 'Sightseeing research',
    weather_agent: 'Weather API',
    route_api_agent: 'Maps and route API',
    budget_agent: 'Budget agent',
    final_agent: 'FreeModel itinerary writer',
    verification_agent: 'Price verification',
    free_provider_agent: 'Provider API coordinator'
  };
  const list = document.createElement('ul');
  list.className = 'agent-status-list';
  Object.entries(statuses).forEach(([name, detail]) => {
    const item = document.createElement('li');
    const label = document.createElement('span');
    label.textContent = labels[name] || name.replaceAll('_', ' ');
    const status = document.createElement('strong');
    const value = detail && typeof detail === 'object' ? (detail.status || 'unknown') : 'unknown';
    status.textContent = value;
    status.className = 'agent-status-value status-' + String(value).replace(/[^a-z-]/gi, '');
    item.append(label, status);
    list.append(item);
  });
  section.append(list);
  container.append(section);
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


function addMessage(role, text, loading = false, hotels = [], places = [], route = null, budget = null, agentStatuses = {}) {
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
  if (role === 'assistant' && Object.keys(agentStatuses || {}).length) renderAgentStatusCard(content, agentStatuses);
  if (role === 'assistant' && budget) renderBudgetCard(content, budget);
  if (role === 'assistant' && hotels.length) renderHotelCards(content, hotels);
  if (role === 'assistant' && (places.length || (route && route.geometry))) renderPlaceCards(content, places, route);
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [], places = [], route = null, budget = null, agentStatuses = {} }) => addMessage(role, text, false, hotels, places, route, budget, agentStatuses));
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
  assistant.row.classList.add('streaming');
  assistant.content.classList.add('stream-status');
  assistant.content.textContent = 'Connecting to travel research…';
  let answer = '';
  let hotelCards = [];
  let placeCards = [];
  let roadRoute = null;
  let budgetSnapshot = null;
  let agentStatuses = {};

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
        if (!answer) {
          assistant.content.textContent = event.content;
          assistant.content.classList.add('stream-status');
        }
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
        budgetSnapshot = event.budget_snapshot || null;
        agentStatuses = event.agent_statuses || {};
        if (Object.keys(agentStatuses).length) renderAgentStatusCard(assistant.content, agentStatuses);
        if (budgetSnapshot) renderBudgetCard(assistant.content, budgetSnapshot);
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
        if (placeCards.length || (roadRoute && roadRoute.geometry)) renderPlaceCards(assistant.content, placeCards, roadRoute);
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
    chat.messages.push({ role: 'assistant', text: answer, hotels: hotelCards, places: placeCards, route: roadRoute, budget: budgetSnapshot, agentStatuses });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, hotels: hotelCards, places: placeCards, route: roadRoute, budget: budgetSnapshot });
  } finally {
    assistant.row.classList.remove('streaming');
    sendButton.disabled = false;
    input.focus();
  }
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
: 'USD', USD: 'USD',
    '€': 'EUR', EUR: 'EUR', '¥': 'JPY', JPY: 'JPY'
  })[budget.currency] || 'INR';
  amountValue.textContent = new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: currencyCode, maximumFractionDigits: 0
  }).format(Number(budget.total_budget));
  amount.append(amountLabel, amountValue);

  const travelers = document.createElement('div');
  travelers.className = 'budget-summary-item';
  const travelersLabel = document.createElement('span');
  travelersLabel.textContent = 'Travelers';
  const travelersValue = document.createElement('strong');
  travelersValue.textContent = String(budget.travelers || 1);
  travelers.append(travelersLabel, travelersValue);
  grid.append(amount, travelers);
  section.append(grid);

  const note = document.createElement('p');
  note.className = 'budget-summary-note';
  note.textContent = budget.note || 'This is your stated budget cap, not a confirmed trip quote.';
  section.append(note);
  container.append(section);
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


function addMessage(role, text, loading = false, hotels = [], places = [], route = null, budget = null) {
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
  if (role === 'assistant' && budget) renderBudgetCard(content, budget);
  if (role === 'assistant' && hotels.length) renderHotelCards(content, hotels);
  if (role === 'assistant' && (places.length || (route && route.geometry))) renderPlaceCards(content, places, route);
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [], places = [], route = null, budget = null }) => addMessage(role, text, false, hotels, places, route, budget));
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
  assistant.row.classList.add('streaming');
  assistant.content.classList.add('stream-status');
  assistant.content.textContent = 'Connecting to travel research…';
  let answer = '';
  let hotelCards = [];
  let placeCards = [];
  let roadRoute = null;
  let budgetSnapshot = null;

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
        if (!answer) {
          assistant.content.textContent = event.content;
          assistant.content.classList.add('stream-status');
        }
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
        budgetSnapshot = event.budget_snapshot || null;
        if (budgetSnapshot) renderBudgetCard(assistant.content, budgetSnapshot);
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
        if (placeCards.length || (roadRoute && roadRoute.geometry)) renderPlaceCards(assistant.content, placeCards, roadRoute);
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
    chat.messages.push({ role: 'assistant', text: answer, hotels: hotelCards, places: placeCards, route: roadRoute, budget: budgetSnapshot });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, hotels: hotelCards, places: placeCards, route: roadRoute, budget: budgetSnapshot });
  } finally {
    assistant.row.classList.remove('streaming');
    sendButton.disabled = false;
    input.focus();
  }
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
