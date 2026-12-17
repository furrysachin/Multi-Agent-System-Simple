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
    const media = document.createElement('div');
    media.className = 'hotel-card-media';
    if (hotel.image_url && /^https?:\/\//i.test(hotel.image_url)) {
      const image = document.createElement('img');
      image.className = 'hotel-card-image';
      image.src = hotel.image_url;
      image.alt = hotel.name ? `Photo of ${hotel.name}` : 'Hotel photo';
      image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      image.onerror = () => {
        image.remove();
        const fallback = document.createElement('div');
        fallback.className = 'hotel-card-no-image';
        fallback.textContent = 'Hotel photo unavailable';
        media.append(fallback);
      };
      media.append(image);
    } else {
      const placeholder = document.createElement('div');
      placeholder.className = 'hotel-card-no-image';
      placeholder.textContent = 'Photo not provided by source';
      media.append(placeholder);
    }
    card.append(media);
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

function addMessage(role, text, loading = false, hotels = []) {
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
  messageList.append(row);
  messageList.scrollTo({ top: messageList.scrollHeight, behavior: 'smooth' });
  return { row, content };
}

function renderMessages() {
  messageList.replaceChildren();
  welcome.hidden = activeChat.messages.length > 0;
  activeChat.messages.forEach(({ role, text, hotels = [] }) => addMessage(role, text, false, hotels));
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
        if (hotelCards.length) renderHotelCards(assistant.content, hotelCards);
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
    chat.messages.push({ role: 'assistant', text: answer, hotels: hotelCards });
  } catch (error) {
    const errorText = error.message || 'Could not reach the assistant. Please try again.';
    const finalText = answer ? answer + '\n\n' + errorText : errorText;
    assistant.content.classList.remove('stream-status');
    renderAssistantMarkdown(assistant.content, finalText);
    chat.messages.push({ role: 'assistant', text: finalText, hotels: hotelCards });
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
