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

function decorateReportSections(element) {
  const transportHeadings = Array.from(element.querySelectorAll('h3')).filter((heading) =>
    /^(flight|train|bus|car|road)(\b|\s)/i.test(heading.textContent.trim())
  );
  transportHeadings.forEach((heading) => {
    if (heading.parentElement.classList.contains('transport-option-card')) return;
    const card = document.createElement('article');
    card.className = 'transport-option-card';
    let node = heading;
    while (node) {
      if (node !== heading && node.nodeType === 1 && /^H[23]$/.test(node.tagName)) break;
      const next = node.nextSibling;
      card.append(node);
      node = next;
    }
    heading.before(card);
  });

  const weatherHeading = Array.from(element.querySelectorAll('h2')).find((heading) =>
    /^weather\b/i.test(heading.textContent.trim())
  );
  if (weatherHeading) {
    let node = weatherHeading.nextElementSibling;
    let table = null;
    while (node && !/^H2$/.test(node.tagName)) {
      if (node.tagName === 'TABLE') { table = node; break; }
      node = node.nextElementSibling;
    }
    if (table && !table.dataset.weatherCardsRendered) {
      const rows = Array.from(table.querySelectorAll('tr'));
      const headers = rows.length ? Array.from(rows[0].querySelectorAll('th,td')).map((cell) => cell.textContent.trim()) : [];
      const cards = document.createElement('div');
      cards.className = 'weather-card-grid';
      rows.slice(1).forEach((row) => {
        const values = Array.from(row.querySelectorAll('td,th')).map((cell) => cell.textContent.trim());
        if (!values.length) return;
        const card = document.createElement('article');
        card.className = 'weather-card';
        values.forEach((value, index) => {
          const line = document.createElement('p');
          const label = document.createElement('span');
          label.textContent = headers[index] ? headers[index] + ': ' : '';
          const content = document.createElement('strong');
          content.textContent = value;
          line.append(label, content);
          card.append(line);
        });
        cards.append(card);
      });
      if (cards.childElementCount) {
        table.before(cards);
        table.hidden = true;
        table.dataset.weatherCardsRendered = 'true';
      }
    }
  }

  const images = element.querySelectorAll('img.report-photo');
  if (images.length) images[0].classList.add('report-hero-photo');
}

function normalizeMarkdownTables(markdown) {
  const lines = String(markdown || '').split('\n');
  const output = [];
  const isSeparator = (line) => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);
  const cells = (line) => {
    const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
    return trimmed.split(/(?<!\\)\|/).map((cell) => cell.trim());
  };
  for (let index = 0; index < lines.length; index += 1) {
    if (index + 1 < lines.length && isSeparator(lines[index + 1]) && lines[index].includes('|')) {
      const block = [lines[index], lines[index + 1]];
      let cursor = index + 2;
      while (cursor < lines.length && lines[cursor].trim() && lines[cursor].includes('|')) {
        block.push(lines[cursor]);
        cursor += 1;
      }
      const parsed = block.map(cells);
      const width = Math.max(...parsed.map((row) => row.length));
      const keep = Array.from({ length: width }, (_, column) => column).filter((column) =>
        parsed.some((row, rowIndex) => rowIndex !== 1 && String(row[column] || '').trim() !== '')
      );
      const normalized = parsed.map((row, rowIndex) => {
        const selected = keep.map((column) => row[column] || '');
        if (rowIndex === 1) return '| ' + selected.map(() => '---').join(' | ') + ' |';
        return '| ' + selected.join(' | ') + ' |';
      });
      output.push(...normalized);
      index = cursor - 1;
    } else {
      output.push(lines[index]);
    }
  }
  return output.join('\n');
}

function normalizeReportMarkdown(markdown) {
  const normalized = String(markdown || '')
    // Photos belong to structured provider cards, never free-form model Markdown.
    .replace(/!\[[^\]]*\]\((?:<[^>]+>|[^)]+)\)/g, '')
    .replace(/<img\b[^>]*>/gi, '')
    // Keep named Markdown links clickable; hide only naked URLs from prose.
    .replace(/(?<!\]\()https?:\/\/[^\s)]+/gi, '')
    .replace(/\\&/g, '&')
    .replace(/&#x20;/gi, '%20')
    .replace(/<br\s*\/?>/gi, ' · ');
  return normalizeMarkdownTables(normalized);
}

function renderAssistantMarkdown(element, markdown) {
  const normalizedMarkdown = normalizeReportMarkdown(markdown);
  if (window.marked && window.DOMPurify) {
    element.innerHTML = window.DOMPurify.sanitize(
      window.marked.parse(normalizedMarkdown, { breaks: true, gfm: true })
    );
    // Final guard: image elements are allowed only in provider-backed cards below.
    element.querySelectorAll('img').forEach((image) => image.remove());
    bindReportImages(element);
    decorateReportSections(element);

    // Make report links safe, visually obvious, and open separately from the trip report.
    element.querySelectorAll('a[href]').forEach((link) => {
      let parsedUrl;
      try {
        parsedUrl = new URL(link.getAttribute('href'), window.location.origin);
      } catch {
        link.removeAttribute('href');
        return;
      }
      if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
        link.removeAttribute('href');
        return;
      }
      link.href = parsedUrl.href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.classList.add('report-link');
    });
  } else {
    element.textContent = normalizedMarkdown;
  }
}


let imagePreviewDialog = null;

function bindReportImages(element) {
  if (element.dataset.imagePreviewBound === 'true') return;
  element.dataset.imagePreviewBound = 'true';
  element.addEventListener('click', (event) => {
    const image = event.target.closest('img');
    if (!image || !element.contains(image) || !image.src) return;
    if (!imagePreviewDialog) {
      imagePreviewDialog = document.createElement('dialog');
      imagePreviewDialog.className = 'image-preview-dialog';
      const close = document.createElement('button');
      close.type = 'button';
      close.className = 'image-preview-close';
      close.textContent = 'Close';
      close.setAttribute('aria-label', 'Close image preview');
      const preview = document.createElement('img');
      preview.alt = '';
      imagePreviewDialog.append(close, preview);
      close.addEventListener('click', () => imagePreviewDialog.close());
      imagePreviewDialog.addEventListener('click', (clickEvent) => {
        if (clickEvent.target === imagePreviewDialog) imagePreviewDialog.close();
      });
      document.body.append(imagePreviewDialog);
    }
    const previewImage = imagePreviewDialog.querySelector('img');
    previewImage.src = image.currentSrc || image.src;
    previewImage.alt = image.alt || 'Travel photo preview';
    if (!imagePreviewDialog.open) imagePreviewDialog.showModal();
  });
}

function insertReportSection(container, section, headingPattern) {
  const headings = Array.from(container.querySelectorAll('h2, h3'));
  const heading = headings.find((item) => headingPattern.test(item.textContent.trim()));
  if (!heading) {
    container.append(section);
    return;
  }
  let cursor = heading;
  while (cursor.nextElementSibling && !/^H[23]$/.test(cursor.nextElementSibling.tagName)) {
    cursor = cursor.nextElementSibling;
  }
  cursor.after(section);
}

function renderBudgetCard(container, summary) {
  if (container.querySelector('.budget-summary-card')) return;
  if (!summary || !Number.isFinite(Number(summary.total_budget)) || Number(summary.total_budget) <= 0) return;
  const section = document.createElement('section');
  section.className = 'budget-summary-card';
  const heading = document.createElement('h3');
  heading.textContent = 'Trip budget';
  section.append(heading);

  const formatMoney = (value) => new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0
  }).format(Number(value) || 0);
  const currency = summary.currency || 'INR';
  const travelers = Math.max(1, Number(summary.travelers) || 1);

  const group = document.createElement('p');
  group.className = 'budget-summary-total';
  group.textContent = 'Group budget: ' + currency + ' ' + formatMoney(summary.total_budget);
  section.append(group);

  const perPersonTarget = document.createElement('p');
  perPersonTarget.className = 'budget-summary-status';
  perPersonTarget.textContent = 'Budget per person: ' + currency + ' ' +
    formatMoney(Number(summary.total_budget) / travelers);
  section.append(perPersonTarget);

  if (summary.verified_group_total !== null && summary.verified_group_total !== undefined && Number.isFinite(Number(summary.verified_group_total))) {
    const verified = document.createElement('p');
    verified.className = 'budget-summary-status';
    verified.textContent = (summary.complete === true ? 'Provider-backed trip total: ' : 'Provider-backed partial subtotal: ') +
      currency + ' ' + formatMoney(summary.verified_group_total);
    section.append(verified);
  }
  if (summary.verified_per_person !== null && summary.verified_per_person !== undefined && Number.isFinite(Number(summary.verified_per_person))) {
    const verifiedPerson = document.createElement('p');
    verifiedPerson.className = 'budget-summary-status';
    verifiedPerson.textContent = 'Provider-backed per person: ' + currency + ' ' +
      formatMoney(summary.verified_per_person);
    section.append(verifiedPerson);
  }
  if (summary.complete === true && summary.remaining !== null && summary.remaining !== undefined && Number.isFinite(Number(summary.remaining))) {
    const remaining = document.createElement('p');
    remaining.className = 'budget-summary-status';
    remaining.textContent = 'Remaining budget: ' + currency + ' ' + formatMoney(summary.remaining);
    section.append(remaining);
  }
  if (Array.isArray(summary.items) && summary.items.length) {
    const costs = document.createElement('ul');
    costs.className = 'budget-provider-costs';
    summary.items.forEach((item) => {
      if (!item || !Number.isFinite(Number(item.amount))) return;
      const line = document.createElement('li');
      const groupAmount = item.scope === 'per_person'
        ? Number(item.amount) * travelers : Number(item.amount);
      line.textContent = item.category + ': ' + currency + ' ' + formatMoney(groupAmount);
      costs.append(line);
    });
    if (costs.childElementCount) section.append(costs);
  }
  insertReportSection(container, section, /^10\./);
}


function renderFlightCards(container, flights) {
  if (!Array.isArray(flights) || !flights.length || container.querySelector('.flight-results')) return;
  const section = document.createElement('section');
  section.className = 'flight-results place-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Flight dataset matches';
  section.append(heading);
  const grid = document.createElement('div');
  grid.className = 'place-card-grid';
  flights.slice(0, 6).forEach((flight, index) => {
    const card = document.createElement('article');
    card.className = 'transport-option-card flight-option-card';
    const title = document.createElement('h4');
    title.textContent = flight.name || flight.airline || flight.flight_number || ('Flight record ' + (index + 1));
    card.append(title);
    const route = [flight.origin || flight.source_city, flight.destination || flight.destination_city].filter(Boolean).join(' → ');
    if (route) {
      const routeLine = document.createElement('p');
      routeLine.textContent = route;
      card.append(routeLine);
    }
    const details = [
      flight.flight_number ? 'Flight: ' + flight.flight_number : null,
      flight.departure_time ? 'Departure: ' + flight.departure_time : null,
      flight.arrival_time ? 'Arrival: ' + flight.arrival_time : null,
      flight.duration ? 'Duration: ' + flight.duration : null,
      flight.stops !== null && flight.stops !== undefined ? 'Stops: ' + flight.stops : null,
      flight.class ? 'Class: ' + flight.class : null,
      flight.departure_date ? 'Travel date: ' + flight.departure_date : null,
      flight.price !== null && flight.price !== undefined ? 'Historical dataset fare: ' + (flight.currency || 'INR') + ' ' + Number(flight.price).toLocaleString() : null,
      flight.estimated_price !== null && flight.estimated_price !== undefined ? 'Model-estimated fare (not live): ₹' + Number(flight.estimated_price).toLocaleString() : null,
      flight.rating ? 'Rating: ' + flight.rating : null
    ].filter(Boolean);
    if (details.length) {
      const meta = document.createElement('p');
      meta.className = 'hotel-card-meta';
      meta.textContent = details.join(' · ');
      card.append(meta);
    }
    const notice = document.createElement('small');
    notice.textContent = 'Historical dataset record — not a live fare or availability result.';
    card.append(notice);
    grid.append(card);
  });
  section.append(grid);
  insertReportSection(container, section, /^3\./);
}


function renderDatasetTransportCards(container, transport) {
  if (!transport || typeof transport !== 'object' || container.querySelector('.dataset-transport-results')) return;
  const categories = [
    ['trains', 'Train dataset matches'],
    ['buses', 'Bus dataset matches'],
  ];
  const entries = categories.flatMap(([key, title]) => {
    const payload = transport[key] || {};
    return Array.isArray(payload.items) && payload.items.length ? [{ key, title, items: payload.items }] : [];
  });
  if (!entries.length) return;
  const section = document.createElement('section');
  section.className = 'place-results dataset-transport-results';
  entries.forEach(({ title, items }) => {
    const heading = document.createElement('h3');
    heading.textContent = title;
    section.append(heading);
    const grid = document.createElement('div');
    grid.className = 'place-card-grid';
    items.slice(0, 6).forEach((item) => {
      const card = document.createElement('article');
      card.className = 'transport-option-card';
      const name = document.createElement('h4');
      name.textContent = item.name || item.train_name || item.operator || item.bus_name || 'Dataset record';
      card.append(name);
      const route = [item.origin || item.source_city || item.source_station, item.destination || item.destination_city || item.destination_station].filter(Boolean).join(' → ');
      if (route) {
        const routeLine = document.createElement('p');
        routeLine.textContent = route;
        card.append(routeLine);
      }
      const details = [
        item.train_number ? 'Train no. ' + item.train_number : null,
        item.journey_date || item.departure_date ? 'Travel date: ' + (item.journey_date || item.departure_date) : null,
      item.category_detail ? 'Class/type: ' + item.category_detail : null,
        item.operator ? 'Operator: ' + item.operator : null,
        item.departure_time ? 'Departure: ' + item.departure_time : null,
        item.arrival_time ? 'Arrival: ' + item.arrival_time : null,
        item.duration ? 'Duration: ' + item.duration : null,
        item.discount ? 'Discount: ' + item.discount : null,
        item.discount_percentage ? 'Discount: ' + item.discount_percentage + '%' : null,
        item.price !== null && item.price !== undefined ? (item.fare_max !== null && item.fare_max !== undefined ? 'Historical dataset fare range: ₹' + Number(item.price).toLocaleString() + '–₹' + Number(item.fare_max).toLocaleString() : 'Historical dataset fare: ₹' + Number(item.price).toLocaleString()) : null,
        item.estimated_price !== null && item.estimated_price !== undefined ? 'Model-estimated fare (not live): ₹' + Number(item.estimated_price).toLocaleString() : null
      ].filter(Boolean);
      if (details.length) {
        const meta = document.createElement('p');
        meta.className = 'hotel-card-meta';
        meta.textContent = details.join(' · ');
        card.append(meta);
      }
      if (item.booking_url && /^https?:\/\//i.test(item.booking_url)) {
        const link = document.createElement('a');
        link.href = item.booking_url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = 'Open dataset listing ↗';
        card.append(link);
      }
      const note = document.createElement('small');
      note.textContent = 'Historical dataset record — not live schedule, fare, seat availability.';
      card.append(note);
      grid.append(card);
    });
    section.append(grid);
  });
  insertReportSection(container, section, /^3\./);
}


function renderHotelCards(container, hotels) {
  if (container.querySelector('.hotel-results')) return;
  const seen = new Set();
  hotels = (Array.isArray(hotels) ? hotels : []).filter((hotel) => {
    const key = String(hotel && hotel.name || '').trim().toLocaleLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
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
      image.onerror = () => {
        const placeholder = document.createElement('div');
        placeholder.className = 'hotel-card-no-image';
        placeholder.setAttribute('aria-label', 'Photo placeholder');
        image.replaceWith(placeholder);
      };
      card.append(image);
    } else {
      const placeholder = document.createElement('div');
      placeholder.className = 'hotel-card-no-image';
      placeholder.setAttribute('aria-label', 'Photo placeholder');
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
    }
    const rateStatus = hotel.room_rate_status === 'available' ? 'Exact-date room rate returned' :
      hotel.room_rate_status === 'sold_out' ? 'Sold out for selected dates' :
      hotel.room_rate_status === 'public_displayed_offer' ? 'Public displayed offer; availability can change' : null;
    const taxLabel = hotel.tax_status === 'tax_inclusive' ? 'taxes included' :
      hotel.tax_status === 'tax_excluded' ? 'taxes/fees not included' : null;
    const sourceText = String(hotel.booking_provider || hotel.provider || '');
    const source = /booking\.com/i.test(sourceText) ? 'Booking.com' :
      /skyscanner/i.test(sourceText) ? 'Skyscanner' : '';
    const retrieved = hotel.source_fetched_at && !Number.isNaN(Date.parse(hotel.source_fetched_at))
      ? 'Source updated: ' + new Date(hotel.source_fetched_at).toLocaleString() : null;
    const details = [
      hotel.city,
      hotel.area || hotel.location,
      hotel.category_detail,
      hotel.check_in && hotel.check_out ? 'Stay: ' + hotel.check_in + ' to ' + hotel.check_out : null,
      hotel.price ? (hotel.price_label || 'Displayed price') + ': ' + hotel.price + (taxLabel ? ' (' + taxLabel + ')' : '') : null,
      hotel.estimated_price !== null && hotel.estimated_price !== undefined ? 'Model-estimated historical price (not live): ₹' + Number(hotel.estimated_price).toLocaleString() : null,
      hotel.rating,
      hotel.discount ? 'Discount: ' + hotel.discount : null,
      hotel.discount_percentage ? 'Discount: ' + hotel.discount_percentage + '%' : null,
      rateStatus,
      hotel.room_name,
      hotel.free_cancellation === true ? 'Free cancellation' : null,
      hotel.meal_plan,
      source ? 'Source: ' + source : null,
      retrieved,
      hotel.cached === true ? 'Cached provider result' : null
    ].filter(Boolean);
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
  insertReportSection(container, section, /^4\./);
}


function createPlaceCard(place) {
  const card = document.createElement('article');
  card.className = 'place-card';
  if (place.image_url && /^https?:\/\//i.test(place.image_url)) {
    const image = document.createElement('img');
    image.className = 'place-card-image';
    image.src = place.image_url;
    image.alt = place.name ? 'Photo of ' + place.name : 'Place photo';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    image.onerror = () => {
      const fallback = document.createElement('div');
      fallback.className = 'place-card-no-image';
      fallback.setAttribute('aria-label', 'Photo placeholder');
      image.replaceWith(fallback);
    };
    card.append(image);
  } else {
    const placeholder = document.createElement('div');
    placeholder.className = 'place-card-no-image';
    placeholder.setAttribute('aria-label', 'Photo placeholder');
    card.append(placeholder);
  }
  const body = document.createElement('div');
  body.className = 'place-card-body';
  const name = document.createElement('h4');
  name.textContent = place.name || 'Place';
  body.append(name);
  const sourceText = String(place.source || '');
  if (place.is_popular === true) {
    const popular = document.createElement('span');
    popular.className = 'place-popular-evidence';
    popular.textContent = 'Popular · high rating and review volume';
    body.append(popular);
  }
  const source = /google maps/i.test(sourceText) ? 'Google Maps' :
    /indiarestros/i.test(sourceText) ? 'IndiaRestros' :
    /booking\.com/i.test(sourceText) ? 'Booking.com' : '';
  const meta = [
    place.category,
    place.cuisine || place.category_detail,
    place.address || place.location,
    place.city,
    place.duration ? 'Visit time: ' + place.duration + ' hours' : null,
    place.best_time_to_visit ? 'Best time: ' + place.best_time_to_visit : null,
    place.weekly_off ? 'Weekly off: ' + place.weekly_off : null,
    source ? 'Source: ' + source : null
  ];
  if (place.price !== null && place.price !== undefined) meta.push('Historical dataset value: ₹' + Number(place.price).toLocaleString());
  if (place.estimated_price !== null && place.estimated_price !== undefined) meta.push('Model estimate (not live): ₹' + Number(place.estimated_price).toLocaleString());
  if (place.rating !== null && place.rating !== undefined) meta.push('Rating ' + place.rating);
  if (place.review_count !== null && place.review_count !== undefined) meta.push(Number(place.review_count).toLocaleString() + ' reviews');
  else if (place.reviews !== null && place.reviews !== undefined) meta.push(String(place.reviews) + ' reviews');
  if (place.open_status) meta.push(String(place.open_status));
  const details = document.createElement('p');
  details.className = 'place-card-meta';
  details.textContent = meta.filter(Boolean).join(' · ');
  body.append(details);
  if (place.route_from_reference && place.route_from_reference.status === 'route_estimate') {
    const route = place.route_from_reference;
    const routeNote = document.createElement('p');
    routeNote.className = 'place-card-route';
    const origin = route.origin;
    const mode = route.mode || 'driving';
    const routeDetails = [route.distance, route.duration].filter(Boolean).join(' · ');
    if (routeDetails) {
      routeNote.textContent = (origin ? 'From ' + origin + ': ' : '') + routeDetails + ' (' + mode + '; Google Maps estimate)';
      body.append(routeNote);
    }
  }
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
  const listingUrl = place.website || place.booking_url || place.map_url;
  if (listingUrl && /^https?:\/\//i.test(listingUrl)) {
    const website = document.createElement('a');
    website.href = listingUrl;
    website.target = '_blank';
    website.rel = 'noopener noreferrer';
    website.textContent = 'Website ↗';
    links.append(website);
  }
  if (place.price !== null && place.price !== undefined) {
    const cost = document.createElement('p');
    cost.className = 'place-card-meta';
    cost.textContent = (place.price_label || 'Historical dataset value') + ': ₹' + Number(place.price).toLocaleString();
    body.append(cost);
  }
  if (place.ticket_price !== null && place.ticket_price !== undefined) {
    const ticket = document.createElement('p');
    ticket.className = 'place-card-meta';
    ticket.textContent = 'Listed ticket price: ' + (place.ticket_currency || '') + ' ' + place.ticket_price;
    body.append(ticket);
  }
  if (place.activity_duration) {
    const duration = document.createElement('p');
    duration.className = 'place-card-meta';
    duration.textContent = 'Duration: ' + place.activity_duration;
    body.append(duration);
  }
  if (place.free_cancellation === true) {
    const cancellation = document.createElement('p');
    cancellation.className = 'place-card-meta';
    cancellation.textContent = 'Free cancellation listed by provider';
    body.append(cancellation);
  }
  if (Array.isArray(place.menu_items) && place.menu_items.length) {
    const menu = document.createElement('div');
    menu.className = 'place-card-menu';
    const menuTitle = document.createElement('strong');
    menuTitle.textContent = 'Published menu prices';
    menu.append(menuTitle);
    const list = document.createElement('ul');
    place.menu_items.slice(0, 6).forEach((item) => {
      const line = document.createElement('li');
      const amount = item.price !== null && item.price !== undefined ? ' — ₹' + item.price : '';
      const veg = item.veg === true ? ' · Veg' : item.veg === false ? ' · Non-veg' : '';
      line.textContent = String(item.name || 'Menu item') + amount + veg;
      list.append(line);
    });
    menu.append(list);
    if (place.menu_updated) {
      const freshness = document.createElement('small');
      freshness.textContent = 'Menu data updated: ' + place.menu_updated;
      menu.append(freshness);
    }
    body.append(menu);
  }
  if (place.source_url && /^https?:\/\//i.test(place.source_url)) {
    const sourceLink = document.createElement('a');
    sourceLink.href = place.source_url;
    sourceLink.target = '_blank';
    sourceLink.rel = 'noopener noreferrer';
    sourceLink.textContent = 'Menu / source ↗';
    links.append(sourceLink);
  }
  body.append(links);
  card.append(body);
  return card;
}

function deduplicatePlaces(places) {
  const unique = new Map();
  (Array.isArray(places) ? places : []).forEach((place) => {
    if (!place || typeof place !== 'object') return;
    const name = String(place.name || '').trim().toLocaleLowerCase().replace(/\s+/g, ' ');
    const category = String(place.category || '').trim().toLocaleLowerCase();
    const address = String(place.address || '').trim().toLocaleLowerCase().replace(/\s+/g, ' ');
    const key = [category, name, address].join('|');
    if (!name) return;
    if (!unique.has(key)) {
      unique.set(key, { ...place });
      return;
    }
    const current = unique.get(key);
    Object.entries(place).forEach(([field, value]) => {
      if ((current[field] === null || current[field] === undefined || current[field] === '') &&
          value !== null && value !== undefined && value !== '') current[field] = value;
    });
  });
  return Array.from(unique.values());
}

function renderPlaceCards(container, places, route = null) {
  if (container.querySelector('.map-report-section')) return;
  places = deduplicatePlaces(places);
  const routeCoordinates = route && route.geometry && Array.isArray(route.geometry.coordinates) ? route.geometry.coordinates : [];
  if (!places.length && routeCoordinates.length < 2) return;

  const mapSection = document.createElement('section');
  mapSection.className = 'place-results map-report-section';
  const mapHeading = document.createElement('h3');
  mapHeading.textContent = 'Interactive trip map';
  mapSection.append(mapHeading);
  const mapped = places.filter((place) =>
    Number.isFinite(Number(place.latitude)) &&
    Number.isFinite(Number(place.longitude)) &&
    Number(place.latitude) >= -90 && Number(place.latitude) <= 90 &&
    Number(place.longitude) >= -180 && Number(place.longitude) <= 180
  );

  if ((mapped.length || routeCoordinates.length >= 2) && window.L) {
    const mapWrap = document.createElement('div');
    mapWrap.className = 'trip-map-wrap';
    const mapNode = document.createElement('div');
    mapNode.className = 'trip-map';
    mapNode.id = 'trip-map-' + crypto.randomUUID();
    mapNode.setAttribute('aria-label', 'Interactive map of trip locations');
    mapWrap.append(mapNode);
    mapSection.append(mapWrap);
    const map = window.L.map(mapNode, { scrollWheelZoom: false });
    mapNode.classList.add('dataset-only-map');
    mapNode.setAttribute('data-map-mode', 'offline-dataset-coordinates');
    const localBounds = [];
    const routeBounds = [];
    if (routeCoordinates.length >= 2) {
      const latLngs = routeCoordinates.map((point) => [Number(point[1]), Number(point[0])])
        .filter((point) => Number.isFinite(point[0]) && Number.isFinite(point[1]));
      if (latLngs.length >= 2) {
        const line = window.L.polyline(latLngs, { color: '#326f9b', weight: 4, opacity: 0.78 }).addTo(map);
        line.bindPopup('Road route estimate — not public transport');
        routeBounds.push(...latLngs);
      }
    }
    const placeRouteBounds = [];
    mapped.forEach((place) => {
      const coordinates = place.route_geometry && place.route_geometry.coordinates;
      if (!Array.isArray(coordinates) || coordinates.length < 2) return;
      const latLngs = coordinates.map((point) => [Number(point[1]), Number(point[0])])
        .filter((point) => Number.isFinite(point[0]) && Number.isFinite(point[1]));
      if (latLngs.length < 2) return;
      const line = window.L.polyline(latLngs, { color: '#3978a5', weight: 3, opacity: 0.72 }).addTo(map);
      const origin = place.route_geometry_origin || 'provider-resolved airport';
      const distance = place.route_geometry_distance_km !== null && place.route_geometry_distance_km !== undefined
        ? ' · ' + place.route_geometry_distance_km + ' km' : '';
      const duration = place.route_geometry_duration_minutes !== null && place.route_geometry_duration_minutes !== undefined
        ? ' · ' + place.route_geometry_duration_minutes + ' min' : '';
      line.bindPopup('OSRM driving route from ' + origin + distance + duration);
      placeRouteBounds.push(...latLngs);
    });
    mapped.forEach((place, index) => {
      const latLng = [Number(place.latitude), Number(place.longitude)];
      const marker = window.L.circleMarker(latLng, {
        radius: 8, color: '#ffffff', weight: 2,
        fillColor: place.category === 'attraction' ? '#2d7657' :
          (['cafe', 'restaurant'].includes(place.category) ? '#bd8740' : '#547d9b'),
        fillOpacity: 0.95
      }).addTo(map);
      const popup = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = place.name || 'Place';
      const type = document.createElement('div');
      type.textContent = place.category || 'Place';
      popup.append(title, type);
      if (place.is_popular === true) {
        const popular = document.createElement('div');
        popular.textContent = 'Popular · strong rating and review evidence';
        popup.append(popular);
      }
      if (place.route_from_reference && place.route_from_reference.status === 'route_estimate') {
        const route = place.route_from_reference;
        const routeDetails = [route.distance, route.duration].filter(Boolean).join(' · ');
        if (routeDetails) {
          const routeLine = document.createElement('div');
          routeLine.textContent = (route.origin ? 'From ' + route.origin + ': ' : '') +
            routeDetails + ' (' + (route.mode || 'driving') + ')';
          popup.append(routeLine);
        }
      }
      marker.bindPopup(popup);
      marker.bindTooltip(String(index + 1));
      localBounds.push(latLng);
    });
    // Keep the map focused on destination pins; a long intercity route must not zoom
    // local Goa attractions into an unreadable strip.
    const destinationBounds = [...localBounds, ...placeRouteBounds];
    if (destinationBounds.length === 1) map.setView(destinationBounds[0], 13);
    else if (destinationBounds.length > 1) map.fitBounds(destinationBounds, { padding: [24, 24], maxZoom: 13 });
    else if (routeBounds.length > 1) map.fitBounds(routeBounds, { padding: [24, 24], maxZoom: 8 });
    else map.setView([20.5937, 78.9629], 5);
    requestAnimationFrame(() => map.invalidateSize());
  }

  const routedPlaces = places.filter((place) =>
    (place.route_from_reference && place.route_from_reference.status === 'route_estimate') ||
    (place.route_geometry && Array.isArray(place.route_geometry.coordinates))
  );
  if (routedPlaces.length) {
    const routeNote = document.createElement('p');
    routeNote.className = 'map-route-note';
    const reference = (routedPlaces[0].route_from_reference && routedPlaces[0].route_from_reference.origin) || routedPlaces[0].route_geometry_origin || 'the provider-resolved reference point';
    routeNote.textContent = 'Map lines use OSRM road geometry from ' + reference + '; point-to-point distance/time estimates are shown only on matching pins when returned. The reference point is not a hotel unless explicitly identified as one.';
    mapSection.append(routeNote);
  }

  const attractions = places.filter((place) => ['attraction', 'activity'].includes(place.category));
  const photoAttractions = attractions.filter((place) => place.image_url && /^https?:\/\//i.test(place.image_url));
  if (photoAttractions.length) {
    const gallery = document.createElement('section');
    gallery.className = 'place-results destination-gallery-results';
    const heading = document.createElement('h3');
    heading.textContent = 'Destination photo gallery';
    gallery.append(heading);
    const grid = document.createElement('div');
    grid.className = 'place-card-grid';
    photoAttractions.slice(0, 12).forEach((place) => {
      const figure = document.createElement('figure');
      figure.className = 'place-card destination-photo-card';
      const image = document.createElement('img');
      image.className = 'place-card-image';
      image.src = place.image_url;
      image.alt = 'Photo of ' + place.name;
      image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      image.onerror = () => figure.remove();
      const caption = document.createElement('figcaption');
      caption.textContent = place.name;
      figure.append(image, caption);
      grid.append(figure);
    });
    gallery.append(grid);
    insertReportSection(container, gallery, /^2\./);
  }
  if (attractions.length) {
    const sightseeing = document.createElement('section');
    sightseeing.className = 'place-results sightseeing-results';
    const heading = document.createElement('h3');
    heading.textContent = 'Sightseeing options';
    sightseeing.append(heading);
    const grid = document.createElement('div');
    grid.className = 'place-card-grid';
    attractions.forEach((place) => grid.append(createPlaceCard(place)));
    sightseeing.append(grid);
    insertReportSection(container, sightseeing, /^5\./);
  }

  const foodPlaces = places.filter((place) => ['restaurant', 'cafe'].includes(place.category));
  if (foodPlaces.length) {
    const food = document.createElement('section');
    food.className = 'place-results restaurant-results';
    const heading = document.createElement('h3');
    heading.textContent = 'Restaurant and cafe options';
    food.append(heading);
    const grid = document.createElement('div');
    grid.className = 'place-card-grid';
    foodPlaces.forEach((place) => grid.append(createPlaceCard(place)));
    food.append(grid);
    insertReportSection(container, food, /^6\./);
  }

  if (mapped.length || routeCoordinates.length >= 2) {
    insertReportSection(container, mapSection, /^7\./);
  }
}


function mergeHotelMapPins(places, hotels) {
  const hotelPins = (Array.isArray(hotels) ? hotels : [])
    .filter((hotel) => Number.isFinite(Number(hotel.latitude)) && Number.isFinite(Number(hotel.longitude)))
    .map((hotel) => ({ ...hotel, category: 'hotel' }));
  return [...(Array.isArray(places) ? places : []), ...hotelPins];
}

function addMessage(role, text, loading = false, hotels = [], places = [], route = null, budgetSummary = null, flights = []) {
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
  if (role === 'assistant' && flights.length) renderFlightCards(content, flights);
  if (role === 'assistant' && hotels.length) renderHotelCards(content, hotels);
  const mapPlaces = mergeHotelMapPins(places, hotels);
  if (role === 'assistant' && (mapPlaces.length || (route && route.geometry))) renderPlaceCards(content, mapPlaces, route);
  if (role === 'assistant' && budgetSummary) renderBudgetCard(content, budgetSummary);
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [], places = [], route = null, budgetSummary = null, flights = [] }) => addMessage(role, text, false, hotels, places, route, budgetSummary, flights));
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
  const requestText = chat.pendingRequest
    ? chat.pendingRequest + "\nFollow-up details: " + text
    : text;
  chat.pendingRequest = null;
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
  let flightCards = [];
  let hotelCards = [];
  let placeCards = [];
  let roadRoute = null;
  let budgetSummary = null;

  try {
    const response = await fetch('/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Accept': 'text/event-stream' },
      body: JSON.stringify({ message: requestText, thread_id: chat.id }),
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
        chat.pendingRequest = event.needs_input === true ? requestText : null;
        flightCards = Array.isArray(event.flight_cards) ? event.flight_cards : [];
        hotelCards = Array.isArray(event.hotel_cards) ? event.hotel_cards : [];
        if (flightCards.length) renderFlightCards(assistant.content, flightCards);
        if (event.transport_cards) renderDatasetTransportCards(assistant.content, event.transport_cards);
        placeCards = Array.isArray(event.place_cards) ? event.place_cards : [];
        roadRoute = event.road_route || null;
        budgetSummary = event.budget_summary || null;
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
        const mapPlaces = mergeHotelMapPins(placeCards, hotelCards);
        if (mapPlaces.length || (roadRoute && roadRoute.geometry)) renderPlaceCards(assistant.content, mapPlaces, roadRoute);
        if (budgetSummary) renderBudgetCard(assistant.content, budgetSummary);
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
    chat.messages.push({ role: 'assistant', text: answer, flights: flightCards, hotels: hotelCards, places: placeCards, route: roadRoute, budgetSummary });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, flights: flightCards, hotels: hotelCards, places: placeCards, route: roadRoute });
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
