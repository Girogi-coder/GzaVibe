// ── Mobile nav ──────────────────────────────────────────────────────────────
function toggleMenu() {
  document.getElementById('mobileMenu')?.classList.toggle('open');
}

// ── Loading indicator ────────────────────────────────────────────────────────
function showLoading(container) {
  container.innerHTML = `
    <div class="loading-pulse">
      <div class="dot"></div><div class="dot"></div><div class="dot"></div>
      <span>GzaVibe AI is thinking…</span>
    </div>`;
}

// ── Markdown-like formatter for AI responses ─────────────────────────────────
function formatAIText(text) {
  return text
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/^#{1,3}\s(.+)$/gm, '<h4>$1</h4>')
    .replace(/\n/g, '<br>');
}

// ── Generic AI fetch helper ──────────────────────────────────────────────────
async function fetchAI(endpoint, body) {
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!res.ok) throw new Error('Server error');
  return res.json();
}

// ── Escape HTML ──────────────────────────────────────────────────────────────
function escapeHtml(t) {
  return String(t)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ── Safety page ──────────────────────────────────────────────────────────────
async function analyzeSafety() {
  const city = document.getElementById('safetyCity')?.value.trim();
  const out  = document.getElementById('safetyResult');
  if (!city) { alert('Please enter a city or country.'); return; }
  if (!out) return;
  showLoading(out);
  try {
    const data = await fetchAI('/api/safety', { city });
    out.innerHTML = `
      <h4>🛡️ Safety Analysis: ${escapeHtml(city)}</h4>
      <div class="result-meta">🤖 GzaVibe AI · Just now</div>
      <div>${formatAIText(data.reply)}</div>`;
  } catch {
    out.innerHTML = '<p style="color:#c0392b">Error fetching safety data. Please try again.</p>';
  }
}

// ── Budget page ───────────────────────────────────────────────────────────────
async function analyzeBudget() {
  const city   = document.getElementById('budgetCity')?.value.trim();
  const budget = document.getElementById('budgetAmount')?.value || '50';
  const days   = document.getElementById('budgetDays')?.value || '1';
  const out    = document.getElementById('budgetResult');
  if (!city) { alert('Please enter a city or country.'); return; }
  if (!out) return;
  showLoading(out);
  try {
    const data = await fetchAI('/api/budget', { city, budget, days });
    out.innerHTML = `
      <h4>💰 Budget Plan: ${escapeHtml(city)} · $${escapeHtml(budget)}/day · ${escapeHtml(days)} day(s)</h4>
      <div class="result-meta">🤖 GzaVibe AI · Just now</div>
      <div>${formatAIText(data.reply)}</div>`;
  } catch {
    out.innerHTML = '<p style="color:#c0392b">Error generating budget plan. Please try again.</p>';
  }
}

// ── Hidden Gems page ──────────────────────────────────────────────────────────
const GEM_CAT_EMOJI = {
  'Historical':  '🏛️',
  'Nature':      '🌿',
  'Museum':      '🏺',
  'Landmark':    '📍',
  'Market':      '🛍️',
  'Culture':     '🎭',
  'Attraction':  '🎡',
  'Café':        '☕',
  'Restaurant':  '🍽️',
  'Viewpoint':   '🌅',
  'Nightlife':   '🌙',
  'Park':        '🌳',
};

let _openGemIdx = null;

async function findGems() {
  const city = document.getElementById('gemsCity')?.value.trim();
  const out  = document.getElementById('gemsResult');
  if (!city) { alert('Please enter a city or country.'); return; }
  if (!out) return;

  _openGemIdx = null;
  showLoading(out);

  try {
    const data = await fetchAI('/api/gems', { city });

    if (data.error) {
      out.innerHTML = `<div class="result-card" style="border-left-color:#ef4444;color:#ef4444;">${escapeHtml(data.error)}</div>`;
      return;
    }

    // Database result → accordion list
    if (data.source === 'database' && data.places?.length) {
      _renderGemsAccordion(out, city, data.places);

    // No DB data → ask AI to generate a structured gem list
    } else {
      await _fetchAIGems(city, out);
    }

  } catch(e) {
    console.error(e);
    out.innerHTML = '<p style="color:#c0392b">Error finding gems. Please try again.</p>';
  }
}

// Route through your existing backend — backend calls the AI and returns JSON
async function _fetchAIGems(city, out) {
  try {
    const data = await fetchAI('/api/gems', { city, ai_json: true });

    // Backend should return { places: [...] } or { reply: "<json string>" }
    let places = data.places || null;

    if (!places && data.reply) {
      const clean = data.reply.replace(/```json|```/gi, '').trim();
      places = JSON.parse(clean);
    }

    if (!Array.isArray(places) || !places.length) throw new Error('Empty list');

    _renderGemsAccordion(out, city, places);

  } catch(e) {
    console.error('AI gem generation failed:', e);
    out.innerHTML = `
      <h4>💎 Hidden Gems: ${escapeHtml(city)}</h4>
      <div class="result-meta">🤖 GzaVibe AI · Just now</div>
      <p style="color:#c0392b">Could not generate gems for this city. Please try again.</p>`;
  }
}

function _renderGemsAccordion(container, city, places) {
  const hasCoords = places.filter(p => p.lat && p.lat !== 0 && p.lng && p.lng !== 0);

  let html = `<div class="gems-accordion">`;

  places.forEach((place, idx) => {
    const emoji    = GEM_CAT_EMOJI[place.category] || '💎';
    const info     = place.history || 'A local favourite worth discovering.';
    const guideUrl = `/guide?city=${encodeURIComponent(city)}&gem=${encodeURIComponent(place.name)}`;

    html += `
      <div class="gem-item" id="gem-${idx}">
        <div class="gem-header" onclick="_toggleGem(${idx})">
          <span class="gem-emoji">${emoji}</span>
          <div class="gem-header-text">
            <div class="gem-header-name">${escapeHtml(place.name)}</div>
            <div class="gem-header-cat">${escapeHtml(place.category || 'Hidden Gem')}</div>
          </div>
          <span class="gem-chevron">›</span>
        </div>
        <div class="gem-body">
          <div class="gem-info">${escapeHtml(info)}</div>
          <a class="gem-deepdive" href="${guideUrl}">📖 Explore in depth &nbsp;→</a>
        </div>
      </div>`;
  });

  html += `</div>`;

  if (hasCoords.length > 0) {
    html += `
      <div class="result-card" style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:1rem;border-left-color:var(--ocean-light);margin-top:1rem;">
        <div>
          <div style="font-weight:700;color:var(--dark);margin-bottom:.25rem;">
            🗺️ See all ${hasCoords.length} places on the map
          </div>
          <div style="font-size:.82rem;color:var(--text-muted);">
            Interactive map with pins and details for each gem
          </div>
        </div>
        <button class="btn btn-green" onclick="_showGemsOnMap('${escapeHtml(city)}', ${JSON.stringify(hasCoords).replace(/'/g, "&#39;")})">
          Open Map →
        </button>
      </div>`;
  }

  container.innerHTML = html;
}

function _toggleGem(idx) {
  const item = document.getElementById('gem-' + idx);
  if (!item) return;

  if (_openGemIdx !== null && _openGemIdx !== idx) {
    document.getElementById('gem-' + _openGemIdx)?.classList.remove('open');
  }

  item.classList.toggle('open');
  _openGemIdx = item.classList.contains('open') ? idx : null;

  if (item.classList.contains('open')) {
    setTimeout(() => item.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 60);
  }
}

function _showGemsOnMap(city, places) {
  sessionStorage.setItem('GzaVibe_gems_places', JSON.stringify({ city, places, ts: Date.now() }));
  window.location.href = '/map?gems=1';
}

// ── Explore page ──────────────────────────────────────────────────────────────
async function exploreCity(cityName) {
  const cityInput = document.getElementById('exploreCity');
  if (cityInput && cityName) cityInput.value = cityName;
  const city = cityName || cityInput?.value.trim();
  const out  = document.getElementById('exploreResult');
  if (!city) { alert('Please enter a city or country.'); return; }
  if (!out) return;
  showLoading(out);
  try {
    const data = await fetchAI('/api/explore', { city });
    out.innerHTML = `
      <h4>🌍 Exploring: ${escapeHtml(city)}</h4>
      <div class="result-meta">🤖 GzaVibe AI · Just now</div>
      <div>${formatAIText(data.reply)}</div>`;
  } catch {
    out.innerHTML = '<p style="color:#c0392b">Error loading city data. Please try again.</p>';
  }
}

// ── Chat page ─────────────────────────────────────────────────────────────────
let chatCity = '';

function setChatCity() {
  const input = document.getElementById('chatCityInput');
  chatCity = input?.value.trim() || '';
}

function useSuggested(q) {
  const ta = document.getElementById('chatTextarea');
  if (ta) { ta.value = q; ta.focus(); }
}

async function sendChat() {
  const ta   = document.getElementById('chatTextarea');
  const msgs = document.getElementById('chatMessages');
  if (!ta || !msgs) return;
  const message = ta.value.trim();
  if (!message) return;
  if (!chatCity) {
    alert('Please set a city first (top bar).');
    return;
  }
  ta.value = '';
  ta.style.height = 'auto';

  msgs.innerHTML += `
    <div class="msg user">
      <div class="msg-avatar">U</div>
      <div class="msg-bubble">${escapeHtml(message)}</div>
    </div>`;

  const loadId = 'load-' + Date.now();
  msgs.innerHTML += `
    <div class="msg bot" id="${loadId}">
      <div class="msg-avatar">🧭</div>
      <div class="msg-bubble" id="${loadId}-bubble">
        <div class="loading-pulse" style="padding:0">
          <div class="dot"></div><div class="dot"></div><div class="dot"></div>
        </div>
      </div>
    </div>`;
  msgs.scrollTop = msgs.scrollHeight;

  const bubble = document.getElementById(loadId + '-bubble');

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, city: chatCity })
    });
    if (!res.ok || !res.body) throw new Error('Server error');

    const reader  = res.body.getReader();
    const decoder = new TextDecoder();
    let fullText = '';
    let first = true;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = decoder.decode(value, { stream: true });
      fullText += chunk;
      if (first) { bubble.innerHTML = ''; first = false; }
      bubble.innerHTML = formatAIText(fullText);
      msgs.scrollTop = msgs.scrollHeight;
    }
  } catch {
    bubble.innerHTML = '<span style="color:#c0392b">Error. Please try again.</span>';
  }
  msgs.scrollTop = msgs.scrollHeight;
}

// ── Global keyboard / input listeners ────────────────────────────────────────
document.addEventListener('keydown', function(e) {
  const ta = document.getElementById('chatTextarea');
  if (ta && document.activeElement === ta && e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendChat();
  }
});

document.addEventListener('input', function(e) {
  if (e.target.id === 'chatTextarea') {
    e.target.style.height = 'auto';
    e.target.style.height = Math.min(e.target.scrollHeight, 120) + 'px';
  }
});

// ── Guide page: auto-load from gems deep-dive link ───────────────────────────
// If arriving from /gems via the "Explore in depth" button,
// pre-fill the city and fire a deep-dive question automatically.
document.addEventListener('DOMContentLoaded', function() {
  const p    = new URLSearchParams(location.search);
  const gem  = p.get('gem');
  const city = p.get('city');

  // Only runs on the Guide page when arriving from a gem deep-dive link
  if (!gem || !city || !document.getElementById('city-input')) return;

  // 1. Fill the city input and set it as the active city
  const cityInput = document.getElementById('city-input');
  cityInput.value = city;
  if (typeof setCity === 'function') setCity();

  // 2. Wait a tick so setCity() finishes updating currentCity,
  //    then fire the deep-dive question automatically — no click needed
  setTimeout(function() {
    const question = `Tell me everything about "${gem}" — its history, what to expect when visiting, and any local tips.`;

    // Put question in the chat input so the user can see what was asked
    const chatInput = document.getElementById('chat-input');
    if (chatInput) chatInput.value = question;

    // Fire sendChat() which reads from chat-input and sends it
    if (typeof sendChat === 'function') sendChat();
  }, 100);
});
