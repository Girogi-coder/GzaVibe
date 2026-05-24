// ── Mobile nav ──────────────────────────────────────────────────────────────
function toggleMenu() {
  document.getElementById('mobileMenu')?.classList.toggle('open');
}

// ── Loading indicator ────────────────────────────────────────────────────────
function showLoading(container) {
  container.innerHTML = `
    <div class="loading-pulse">
      <div class="dot"></div><div class="dot"></div><div class="dot"></div>
      <span>LocalScout AI is thinking…</span>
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
  const res  = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!res.ok) throw new Error('Server error');
  return res.json();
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
      <h4>🛡️ Safety Analysis: ${city}</h4>
      <div class="result-meta">🤖 LocalScout AI · Just now</div>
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
      <h4>💰 Budget Plan: ${city} · $${budget}/day · ${days} day(s)</h4>
      <div class="result-meta">🤖 LocalScout AI · Just now</div>
      <div>${formatAIText(data.reply)}</div>`;
  } catch {
    out.innerHTML = '<p style="color:#c0392b">Error generating budget plan. Please try again.</p>';
  }
}

// ── Hidden Gems page ──────────────────────────────────────────────────────────
async function findGems() {
  const city = document.getElementById('gemsCity')?.value.trim();
  const out  = document.getElementById('gemsResult');
  if (!city) { alert('Please enter a city or country.'); return; }
  if (!out) return;
  showLoading(out);
  try {
    const data = await fetchAI('/api/gems', { city });
    out.innerHTML = `
      <h4>💎 Hidden Gems: ${city}</h4>
      <div class="result-meta">🤖 LocalScout AI · Just now</div>
      <div>${formatAIText(data.reply)}</div>`;
  } catch {
    out.innerHTML = '<p style="color:#c0392b">Error finding gems. Please try again.</p>';
  }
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
      <h4>🌍 Exploring: ${city}</h4>
      <div class="result-meta">🤖 LocalScout AI · Just now</div>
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

  // Append user bubble
  msgs.innerHTML += `
    <div class="msg user">
      <div class="msg-avatar">U</div>
      <div class="msg-bubble">${escapeHtml(message)}</div>
    </div>`;

  // Loading bubble
  const loadId = 'load-' + Date.now();
  msgs.innerHTML += `
    <div class="msg bot" id="${loadId}">
      <div class="msg-avatar">🧭</div>
      <div class="msg-bubble">
        <div class="loading-pulse" style="padding:0">
          <div class="dot"></div><div class="dot"></div><div class="dot"></div>
        </div>
      </div>
    </div>`;
  msgs.scrollTop = msgs.scrollHeight;

  try {
    const data = await fetchAI('/api/chat', { message, city: chatCity });
    document.getElementById(loadId)?.remove();
    msgs.innerHTML += `
      <div class="msg bot">
        <div class="msg-avatar">🧭</div>
        <div class="msg-bubble">${formatAIText(data.reply)}</div>
      </div>`;
  } catch {
    document.getElementById(loadId)?.remove();
    msgs.innerHTML += `
      <div class="msg bot">
        <div class="msg-avatar">🧭</div>
        <div class="msg-bubble" style="color:#c0392b">Error. Please try again.</div>
      </div>`;
  }
  msgs.scrollTop = msgs.scrollHeight;
}

function escapeHtml(t) {
  return t.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// Enter key in chat
document.addEventListener('keydown', function(e) {
  const ta = document.getElementById('chatTextarea');
  if (ta && document.activeElement === ta && e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendChat();
  }
});

// Auto-resize textarea
document.addEventListener('input', function(e) {
  if (e.target.id === 'chatTextarea') {
    e.target.style.height = 'auto';
    e.target.style.height = Math.min(e.target.scrollHeight, 120) + 'px';
  }
});
