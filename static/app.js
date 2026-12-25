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
    if (heading.parentElement && heading.parentElement.classList.contains('transport-option-card')) return;
    const parent = heading.parentNode;
    if (!parent) return;
    const card = document.createElement('article');
    card.className = 'transport-option-card';
    parent.insertBefore(card, heading);
    let node = heading;
    while (node) {
      if (node !== heading && node.nodeType === 1 && /^H[23]$/.test(node.tagName)) break;
      const next = node.nextSibling;
      card.append(node);
      node = next;
    }
  });

  // Group each dated itinerary day into a visual card. Insert the wrapper before
  // moving its heading so it can never become its own ancestor.
  const dayHeadings = Array.from(element.querySelectorAll('h3')).filter((heading) =>
    /^day\s+\d+\b/i.test(heading.textContent.trim())
  );
  dayHeadings.forEach((heading) => {
    if (heading.parentElement && heading.parentElement.classList.contains('itinerary-day-card')) return;
    const parent = heading.parentNode;
    if (!parent) return;
    const card = document.createElement('article');
    card.className = 'itinerary-day-card';
    parent.insertBefore(card, heading);
    let node = heading;
    while (node) {
      if (node !== heading && node.nodeType === 1 && /^H[23]$/.test(node.tagName)) break;
      const next = node.nextSibling;
      card.append(node);
      node = next;
    }
  });

  const weatherHeading = Array.from(element.querySelectorAll('h2')).find((heading) =>
    /^8\./.test(heading.textContent.trim())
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

function renderAssistantMarkdown(element, markdown) {
  if (window.marked && window.DOMPurify) {
    element.innerHTML = window.DOMPurify.sanitize(
      window.marked.parse(markdown, { breaks: true, gfm: true })
    );
    element.querySelectorAll('img').forEach((image) => {
      image.loading = 'lazy';
      image.decoding = 'async';
      image.referrerPolicy = 'no-referrer';
      image.classList.add('report-photo');
      image.onerror = () => {
        const note = document.createElement('span');
        note.className = 'photo-unavailable';
        note.textContent = 'Photo not available from source';
        image.replaceWith(note);
      };
    });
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
    element.textContent = markdown;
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
  if (!container || !section || container === section || section.contains(container)) return;
  const headings = Array.from(container.querySelectorAll('h2, h3'));
  const heading = headings.find((item) => headingPattern.test(item.textContent.trim()));
  if (!heading || section.contains(heading)) {
    container.append(section);
    return;
  }
  let cursor = heading;
  while (cursor.nextElementSibling && !/^H[23]$/.test(cursor.nextElementSibling.tagName)) {
    cursor = cursor.nextElementSibling;
  }
  cursor.parentNode.insertBefore(section, cursor.nextElementSibling);
}

function renderBudgetCard(container, summary) {
  if (!summary || !summary.total_budget || !summary.envelopes || typeof summary.envelopes !== 'object') return;
  const section = document.createElement('section');
  section.className = 'budget-summary-card';
  const heading = document.createElement('h3');
  heading.textContent = 'Budget planner';
  section.append(heading);

  const formatMoney = (value) => new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0
  }).format(Number(value) || 0);
  const total = document.createElement('p');
  total.className = 'budget-summary-total';
  total.textContent = 'Group budget: ' + summary.currency + ' ' + formatMoney(summary.total_budget);
  section.append(total);

  const status = document.createElement('p');
  status.className = 'budget-summary-status';
  if (summary.complete && Number.isFinite(Number(summary.remaining))) {
    status.textContent = 'Verified costs: ' + summary.currency + ' ' + formatMoney(summary.verified_group_total) +
      ' · Remaining: ' + summary.currency + ' ' + formatMoney(summary.remaining);
  } else {
    status.textContent = 'Verified cost evidence is incomplete. Remaining budget is intentionally hidden.';
  }
  section.append(status);

  const note = document.createElement('small');
  note.textContent = 'Planning targets only — not provider quotes or confirmed prices.';
  section.append(note);

  Object.entries(summary.envelopes).forEach(([label, amount]) => {
    const row = document.createElement('div');
    row.className = 'budget-envelope-row';
    const meta = document.createElement('div');
    meta.className = 'budget-envelope-meta';
    const name = document.createElement('span');
    name.textContent = label;
    const value = document.createElement('strong');
    value.textContent = summary.currency + ' ' + formatMoney(amount);
    meta.append(name, value);
    const track = document.createElement('div');
    track.className = 'budget-envelope-track';
    const fill = document.createElement('div');
    fill.className = 'budget-envelope-fill';
    const percent = Math.max(0, Math.min(100, Number(amount) / Number(summary.total_budget) * 100));
    fill.style.width = percent + '%';
    track.append(fill);
    row.append(meta, track);
    section.append(row);
  });
  insertReportSection(container, section, /^9\./);
}


function renderTransportCards(container, options) {
  if (!Array.isArray(options) || !options.length || container.querySelector('.transport-results')) return;
  const section = document.createElement('section');
  section.className = 'transport-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Live transport options';
  section.append(heading);
  const grid = document.createElement('div');
  grid.className = 'transport-card-grid';
  options.forEach((option) => {
    const card = document.createElement('article');
    card.className = 'transport-card';
    const top = document.createElement('div');
    top.className = 'transport-card-top';
    const mode = document.createElement('span');
    mode.className = 'transport-mode';
    mode.textContent = option.mode || 'Transport';
    const status = document.createElement('span');
    status.className = 'transport-status';
    status.textContent = option.status || 'Provider result';
    top.append(mode, status);
    const title = document.createElement('h4');
    title.textContent = option.title || option.mode || 'Travel option';
    const route = document.createElement('p');
    route.className = 'transport-route';
    route.textContent = option.route || 'Route not provided';
    const facts = document.createElement('div');
    facts.className = 'transport-facts';
    [['Date', option.date], ['Departure', option.departure], ['Arrival', option.arrival],
      ['Duration', option.duration], ['Distance', option.distance], ['Group fare', option.price]]
      .filter(([, value]) => value !== null && value !== undefined && String(value).trim())
      .forEach(([label, value]) => {
        const fact = document.createElement('div');
        const caption = document.createElement('span');
        caption.textContent = label;
        const strong = document.createElement('strong');
        strong.textContent = String(value);
        fact.append(caption, strong);
        facts.append(fact);
      });
    if (!option.price) {
      const noPrice = document.createElement('p');
      noPrice.className = 'transport-no-price';
      noPrice.textContent = 'Fare not returned by provider';
      facts.append(noPrice);
    }
    card.append(top, title, route, facts);
    if (option.url && /^https?:\/\//i.test(option.url)) {
      const link = document.createElement('a');
      link.href = option.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.className = 'transport-booking-link';
      link.textContent = option.mode === 'Car / Road' ? 'Open driving directions ↗' : 'View provider option ↗';
      card.append(link);
    } else {
      const unavailable = document.createElement('span');
      unavailable.className = 'hotel-no-link';
      unavailable.textContent = 'Provider booking link not supplied';
      card.append(unavailable);
    }
    if (option.source) {
      const source = document.createElement('small');
      source.className = 'place-card-source';
      source.textContent = 'Source: ' + option.source;
      card.append(source);
    }
    grid.append(card);
  });
  section.append(grid);
  insertReportSection(container, section, /^3\./);
}

function renderHotelCards(container, hotels) {
  const section = document.createElement('section');
  section.className = 'hotel-results';
  const heading = document.createElement('h3');
  heading.textContent = 'Stay options · source-verified';
  section.append(heading);
  const grid = document.createElement('div');
  grid.className = 'hotel-card-grid';
  hotels.slice(0, 3).forEach((hotel) => {
    const card = document.createElement('article');
    card.className = 'hotel-card';
    const images = Array.isArray(hotel.images) ? hotel.images.slice(0, 3) : [];
    const imageSourceUrl = hotel.source_url || hotel.booking_url;
    const validImages = images.filter((image) => image
      && /^https?:\/\//i.test(image.image_url || '')
      && image.http_status === 200
      && /^image\//i.test(image.content_type || '')
      && Number(image.size_bytes) > 0
      && Number(image.size_bytes) <= 15 * 1024 * 1024
      && image.image_credit === imageSourceUrl);
    if (validImages.length) {
      const gallery = document.createElement('div');
      gallery.className = 'hotel-card-gallery';
      validImages.forEach((entry) => {
        const image = document.createElement('img');
        image.className = 'hotel-card-image';
        image.src = entry.image_url;
        image.alt = hotel.name ? 'Photo of ' + hotel.name : 'Hotel photo';
        image.loading = 'lazy';
        image.referrerPolicy = 'no-referrer';
        image.onerror = () => image.remove();
        gallery.append(image);
      });
      card.append(gallery);
      const credit = validImages[0].image_credit;
      if (credit && /^https?:\/\//i.test(credit)) {
        const creditLine = document.createElement('small');
        creditLine.className = 'hotel-card-source';
        const creditLink = document.createElement('a');
        creditLink.href = credit;
        creditLink.target = '_blank';
        creditLink.rel = 'noopener noreferrer';
        creditLink.textContent = 'Photo credit · source page';
        creditLine.append(creditLink);
        card.append(creditLine);
      }
    } else {
      const placeholder = document.createElement('div');
      placeholder.className = 'hotel-card-no-image';
      placeholder.textContent = 'Photo not provided by source';
      card.append(placeholder);
    }
    const body = document.createElement('div');
    body.className = 'hotel-card-body';
    const name = document.createElement('h4');
    name.textContent = hotel.name || 'Stay option';
    body.append(name);
    const hasVerifiedArea = Boolean(hotel.area && String(hotel.area).trim());
    const hasVerifiedNightlyPrice = hotel.price_per_night !== null
      && hotel.price_per_night !== undefined && Number(hotel.price_per_night) > 0;
    const completeness = document.createElement('p');
    completeness.className = 'hotel-card-completeness';
    completeness.textContent = hasVerifiedArea && hasVerifiedNightlyPrice
      ? 'Key details source-verified'
      : 'Partial listing · area or nightly price not verified';
    body.append(completeness);

    const facts = document.createElement('div');
    facts.className = 'hotel-card-facts';
    const addFact = (label, value) => {
      if (value === null || value === undefined || String(value).trim() === '') return;
      const fact = document.createElement('p');
      const strong = document.createElement('strong');
      strong.textContent = label + ': ';
      fact.append(strong, document.createTextNode(String(value)));
      facts.append(fact);
    };
    addFact('Type', hotel.property_type);
    addFact('Area', hotel.area);
    addFact('Address', hotel.address);
    addFact('Guests searched', hotel.guests || hotel.occupancy);
    addFact('Nightly price', hotel.price_per_night !== null && hotel.price_per_night !== undefined
      ? (hotel.currency || 'INR') + ' ' + Number(hotel.price_per_night).toLocaleString('en-IN') +
        (hotel.price_basis === 'per_room' ? ' / room / night' :
          hotel.price_basis === 'per_bed' ? ' / bed / night' : ' / night')
      : 'Not found - check source link');
    if (hotel.total_price !== null && hotel.total_price !== undefined) {
      const calculationBasis = hotel.price_basis === 'per_bed'
        ? ' (calculated: per-bed price × ' + hotel.guests + ' guests × ' + hotel.nights + ' nights)'
        : ' (calculated: per-room price × ' + hotel.nights + ' nights)';
      addFact('Stay total', (hotel.currency || 'INR') + ' ' +
        Number(hotel.total_price).toLocaleString('en-IN') +
        (hotel.total_price_basis === 'calculated' ? calculationBasis : ' (listed by source)'));
    }
    addFact('Nights', hotel.nights);
    addFact('Rating', hotel.rating !== null && hotel.rating !== undefined
      ? hotel.rating + (hotel.review_count !== null && hotel.review_count !== undefined
        ? ' · ' + Number(hotel.review_count).toLocaleString('en-IN') + ' reviews' : '') : null);
    addFact('Taxes', hotel.taxes_note);
    addFact('Cancellation', hotel.cancellation);
    addFact('Amenities', Array.isArray(hotel.amenities) ? hotel.amenities.join(', ') : null);
    addFact('Source evidence', hotel.evidence_quote);
    if (hotel.budget_share_percent !== null && hotel.budget_share_percent !== undefined) {
      addFact('Stay share of trip budget', hotel.budget_share_percent + '% · ' + (hotel.budget_fit || 'not assessed'));
    }
    body.append(facts);

    const links = document.createElement('div');
    links.className = 'hotel-card-links';
    const sourceUrl = hotel.source_url || hotel.booking_url;
    if (sourceUrl && /^https?:\/\//i.test(sourceUrl)) {
      const link = document.createElement('a');
      link.className = 'hotel-booking-link';
      link.href = sourceUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      let domain = hotel.source_domain || '';
      if (!domain) { try { domain = new URL(sourceUrl).hostname; } catch { domain = 'source'; } }
      link.textContent = 'Check on ' + domain + ' ↗';
      links.append(link);
    } else {
      const noLink = document.createElement('span');
      noLink.className = 'hotel-no-link';
      noLink.textContent = 'Source link not provided';
      links.append(noLink);
    }
    if (hotel.map_link && /^https?:\/\//i.test(hotel.map_link)) {
      const map = document.createElement('a');
      map.href = hotel.map_link;
      map.target = '_blank';
      map.rel = 'noopener noreferrer';
      map.textContent = 'Map ↗';
      links.append(map);
    }
    body.append(links);
    if (hotel.source_domain || hotel.retrieved_at) {
      const source = document.createElement('small');
      source.className = 'hotel-card-source';
      source.textContent = 'Listed on ' + (hotel.source_domain || 'source') +
        (hotel.retrieved_at ? ' · retrieved ' + hotel.retrieved_at : '');
      body.append(source);
    }
    const note = document.createElement('p');
    note.className = 'hotel-card-note';
    note.textContent = 'Research only. Nightly prices and terms are source evidence; calculated stay totals are labelled. No availability or booking is confirmed.';
    body.append(note);
    card.append(body);
    grid.append(card);
  });
  if (!hotels.length) {
    const empty = document.createElement('p');
    empty.className = 'hotel-card-meta';
    empty.textContent = 'No grounded stay options found - check the research links and try another date or area.';
    section.append(empty);
  } else {
    section.append(grid);
  }
  insertReportSection(container, section, /^3\./);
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
      fallback.textContent = 'Photo not provided by source';
      image.replaceWith(fallback);
    };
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
  if (place.open_status) meta.push(String(place.open_status));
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
  return card;
}

function renderPlaceCards(container, places, route = null) {
  places = Array.isArray(places) ? places : [];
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
    window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a>',
      maxZoom: 19
    }).addTo(map);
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
      marker.bindPopup(popup);
      marker.bindTooltip(String(index + 1));
      localBounds.push(latLng);
    });
    // Keep the map focused on destination pins; a long intercity route must not zoom
    // local Goa attractions into an unreadable strip.
    if (localBounds.length === 1) map.setView(localBounds[0], 13);
    else if (localBounds.length > 1) map.fitBounds(localBounds, { padding: [24, 24], maxZoom: 13 });
    else if (routeBounds.length > 1) map.fitBounds(routeBounds, { padding: [24, 24], maxZoom: 8 });
    else map.setView([20.5937, 78.9629], 5);
    requestAnimationFrame(() => map.invalidateSize());
  } else {
    const note = document.createElement('p');
    note.className = 'map-unavailable-note';
    note.textContent = 'Map pins are unavailable because the provider did not return usable coordinates. No locations have been guessed.';
    mapSection.append(note);
  }

  const attractions = places.filter((place) => place.category === 'attraction');
  if (attractions.length) {
    const gallery = document.createElement('section');
    gallery.className = 'place-results destination-gallery-results';
    const heading = document.createElement('h3');
    heading.textContent = 'Provider photo gallery';
    gallery.append(heading);
    const grid = document.createElement('div');
    grid.className = 'place-card-grid';
    attractions.forEach((place) => grid.append(createPlaceCard(place)));
    gallery.append(grid);
    insertReportSection(container, gallery, /^2\./);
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

  insertReportSection(container, mapSection, /^7\./);
}



function addReportToolbar(container) {
  if (container.querySelector('.report-toolbar')) return;
  const toolbar = document.createElement('div');
  toolbar.className = 'report-toolbar';
  const print = document.createElement('button');
  print.type = 'button';
  print.textContent = 'Download / Print itinerary';
  print.addEventListener('click', () => window.print());
  const note = document.createElement('span');
  note.textContent = 'Opens your browser print dialog · choose Save as PDF';
  toolbar.append(print, note);
  container.append(toolbar);
}

function mergeHotelMapPins(places, hotels) {
  const hotelPins = (Array.isArray(hotels) ? hotels : [])
    .filter((hotel) => Number.isFinite(Number(hotel.latitude)) && Number.isFinite(Number(hotel.longitude)))
    .map((hotel) => ({ ...hotel, category: 'hotel' }));
  return [...(Array.isArray(places) ? places : []), ...hotelPins];
}

function addMessage(role, text, loading = false, hotels = [], places = [], route = null, budgetSummary = null, transportCards = []) {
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
  if (role === 'assistant' && transportCards.length) renderTransportCards(content, transportCards);
  if (role === 'assistant' && hotels.length) renderHotelCards(content, hotels);
  const mapPlaces = mergeHotelMapPins(places, hotels);
  if (role === 'assistant' && (mapPlaces.length || (route && route.geometry))) renderPlaceCards(content, mapPlaces, route);
  if (role === 'assistant' && budgetSummary) renderBudgetCard(content, budgetSummary);
  if (role === 'assistant' && !loading) addReportToolbar(content);
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [], places = [], route = null, budgetSummary = null, transportCards = [] }) => addMessage(role, text, false, hotels, places, route, budgetSummary, transportCards));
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
  let budgetSummary = null;
  let transportCards = [];
  const progressPanel = document.createElement("div");
  progressPanel.className = "live-research-progress";
  assistant.row.append(progressPanel);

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
      } else if (event.type === 'warning') {
        const warning = document.createElement('div');
        warning.className = 'live-research-warning';
        warning.textContent = event.content || 'Some research details were not found.';
        progressPanel.append(warning);
      } else if (event.type === 'section' && event.section === 'budget') {
        const card = document.createElement('section');
        card.className = 'live-source-section';
        const heading = document.createElement('strong');
        heading.textContent = 'Budget · deterministic calculation';
        card.append(heading);
        if (event.budget_summary && event.budget_summary.complete &&
            Number.isFinite(Number(event.budget_summary.remaining))) {
          const detail = document.createElement('p');
          detail.textContent = 'Verified remaining buffer: ' + event.budget_summary.currency + ' ' +
            new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(event.budget_summary.remaining);
          card.append(detail);
        } else {
          const detail = document.createElement('p');
          detail.textContent = 'Verified cost evidence incomplete; total and remaining buffer withheld.';
          card.append(detail);
        }
        progressPanel.append(card);
      } else if (event.type === 'section' || event.type === 'photos') {
        const card = document.createElement('section');
        card.className = 'live-source-section';
        const heading = document.createElement('strong');
        const sectionLabels = { transport: '1. Transport', stay: '2. Where to stay',
          itinerary: '3. Day-wise itinerary', restaurants: '4. Restaurants' };
        heading.textContent = event.type === 'photos' ? 'Photo evidence' :
          (sectionLabels[event.section] || event.section || 'Research') + ' · ' + (event.items || []).length + ' grounded sources';
        card.append(heading);
        const links = document.createElement('div');
        links.className = 'source-chip-row';
        (event.sources || []).slice(0, 6).forEach((url) => {
          if (!/^https?:\/\//i.test(url)) return;
          const link = document.createElement('a');
          link.href = url; link.target = '_blank'; link.rel = 'noopener noreferrer';
          try { link.textContent = new URL(url).hostname; } catch { link.textContent = 'Source'; }
          links.append(link);
        });
        (event.items || []).slice(0, 3).forEach((item) => {
          const itemCard = document.createElement('article');
          itemCard.className = 'live-evidence-card';
          const imageUrl = item.images && item.images[0] && item.images[0].image_url;
          if (imageUrl && /^https?:\/\//i.test(imageUrl)) {
            const image = document.createElement('img'); image.src = imageUrl; image.alt = item.name || 'Source photo';
            image.loading = 'lazy'; image.referrerPolicy = 'no-referrer';
            image.onerror = () => image.remove(); itemCard.append(image);
            const creditUrl = item.images[0].source_url || item.image_credit;
            if (creditUrl && /^https?:\/\//i.test(creditUrl)) {
              const credit = document.createElement('small');
              credit.className = 'photo-credit';
              const creditLink = document.createElement('a');
              creditLink.href = creditUrl; creditLink.target = '_blank';
              creditLink.rel = 'noopener noreferrer'; creditLink.textContent = 'Photo source';
              credit.append(creditLink); itemCard.append(credit);
            }
          } else {
            const placeholder = document.createElement('span');
            placeholder.className = 'live-photo-placeholder';
            placeholder.textContent = 'Photo not provided by source';
            itemCard.append(placeholder);
          }
          const title = document.createElement('strong'); title.textContent = item.name || item.title || 'Source result';
          const snippet = document.createElement('p'); snippet.textContent = item.evidence_snippet || '';
          itemCard.append(title, snippet);
          if (item.source_url && /^https?:\/\//i.test(item.source_url)) {
            const link = document.createElement('a'); link.href = item.source_url; link.target = '_blank';
            link.rel = 'noopener noreferrer'; link.textContent = 'Open source'; itemCard.append(link);
          }
          card.append(itemCard);
        });
        if (links.childElementCount) card.append(links);
        progressPanel.append(card);
      } else if (event.type === 'replace') {
        answer = event.content || '';
        assistant.content.classList.remove('stream-status');
        renderAssistantMarkdown(assistant.content, answer);
        if (activeChat === chat) messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'auto' });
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
        budgetSummary = event.budget_summary || null;
        transportCards = Array.isArray(event.transport_cards) ? event.transport_cards : [];
        if (transportCards.length) renderTransportCards(assistant.content, transportCards);
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
        const mapPlaces = mergeHotelMapPins(placeCards, hotelCards);
        if (mapPlaces.length || (roadRoute && roadRoute.geometry)) renderPlaceCards(assistant.content, mapPlaces, roadRoute);
        if (budgetSummary) renderBudgetCard(assistant.content, budgetSummary);
        addReportToolbar(assistant.content);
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
    chat.messages.push({ role: 'assistant', text: answer, hotels: hotelCards, places: placeCards, route: roadRoute, budgetSummary, transportCards });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, hotels: hotelCards, places: placeCards, route: roadRoute, transportCards });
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
