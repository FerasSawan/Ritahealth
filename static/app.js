// Authentication state
let authToken = null;
let currentUser = null;
let displayedMessageIds = new Set(); // Track displayed message IDs to prevent duplicates
let streamAbort = null;              // AbortController for the SSE fetch stream
let streamFailures = 0;
let sending = false;

const GREETING = "Hey! I'm RITA, your health tracking buddy. Tell me what you ate or drank and I'll keep score, try \"I drank 500ml\" or \"I had a big mac and fries\".";
const ONBOARDING_GREETING = "hey! i'm rita. i track your water and food, you just talk to me. first, let's set you up: how tall are you, and what do you weigh?";

// Initialize - App page only
document.addEventListener('DOMContentLoaded', () => {
    authToken = localStorage.getItem('authToken');
    const storedUser = localStorage.getItem('currentUser');
    currentUser = storedUser ? JSON.parse(storedUser) : null;

    if (!authToken || !currentUser) {
        window.location.replace('/login');
        return;
    }

    initializeApp();

    // Verify session in background; redirect only on a definitive 401
    verifySession().then(valid => {
        if (!valid) {
            logout();
        }
    }).catch(() => { /* network error - let the user keep working */ });
});

function initializeApp() {
    const nameEl = document.getElementById('userDisplayName');
    if (nameEl) {
        nameEl.textContent = currentUser.name || currentUser.username;
    }

    const form = document.getElementById('chatForm');
    if (form) {
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            sendMessage();
        });
    }

    const photoButton = document.getElementById('photoButton');
    const photoInput = document.getElementById('photoInput');
    if (photoButton && photoInput) {
        photoButton.addEventListener('click', () => photoInput.click());
        photoInput.addEventListener('change', () => {
            if (photoInput.files && photoInput.files[0]) {
                sendPhoto(photoInput.files[0]);
                photoInput.value = ''; // allow re-selecting the same file
            }
        });
    }

    const chips = document.getElementById('suggestionChips');
    if (chips) {
        chips.addEventListener('click', (e) => {
            const chip = e.target.closest('.chip');
            if (!chip || sending) return;
            document.getElementById('messageInput').value = chip.dataset.msg;
            sendMessage();
        });
    }

    const quickAdd = document.getElementById('quickAdd');
    if (quickAdd) {
        // amounts are customizable on the Stats page (saved per device)
        const amounts = getQuickAddAmounts();
        quickAdd.querySelectorAll('.water-chip').forEach((chip, i) => {
            chip.dataset.ml = amounts[i];
            chip.textContent = `+${amounts[i]}`;
        });
        quickAdd.addEventListener('click', (e) => {
            const chip = e.target.closest('.water-chip');
            if (chip) quickAddWater(parseInt(chip.dataset.ml), chip);
        });
    }

    const logoutButton = document.getElementById('logoutButton');
    if (logoutButton) {
        logoutButton.addEventListener('click', (e) => {
            e.preventDefault();
            logout();
        });
    }

    loadMessageHistory().finally(() => {
        // Connect after history renders so the stream only has to deliver new rows
        connectMessageStream();
    });
    loadStats();
    loadHistory();
}

async function verifySession() {
    if (!authToken) return false;
    try {
        const response = await fetch('/api/auth/verify-session', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json'
            }
        });
        if (response.status === 401) return false;
        return true;
    } catch (error) {
        return true; // network error - don't kick the user out
    }
}

function logout() {
    const token = authToken || localStorage.getItem('authToken');
    localStorage.removeItem('authToken');
    localStorage.removeItem('currentUser');
    authToken = null;
    currentUser = null;
    displayedMessageIds.clear();
    if (streamAbort) {
        streamAbort.abort();
        streamAbort = null;
    }
    if (token) {
        fetch('/api/auth/logout', {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${token}` }
        }).catch(() => {});
    }
    window.location.replace('/login');
}

function setSending(isSending) {
    sending = isSending;
    const input = document.getElementById('messageInput');
    const button = document.getElementById('sendButton');
    if (button) {
        button.disabled = isSending;
        button.textContent = isSending ? '…' : 'Send';
    }
    if (input) {
        input.disabled = isSending;
    }
    toggleTypingIndicator(isSending);
    if (!isSending && input) {
        input.focus();
    }
}

// today stats panel
let lastWaterPct = null; // to detect pours and the moment the goal is crossed
const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// Animate a number from its current displayed value to `to`
function countUp(el, to, format) {
    const from = parseInt((el.textContent || '').replace(/[^\d]/g, '')) || 0;
    if (REDUCED_MOTION || from === to) {
        el.textContent = format(to);
        return;
    }
    const start = performance.now();
    const duration = 600;
    function tick(now) {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        el.textContent = format(Math.round(from + (to - from) * eased));
        if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
}

// Pour stream + rising bubbles while the glass fills
function pourAnimation(glass) {
    if (REDUCED_MOTION) return;
    glass.classList.remove('pouring');
    void glass.offsetWidth;
    glass.classList.add('pouring');
    setTimeout(() => glass.classList.remove('pouring'), 1000);

    const liquid = glass.querySelector('.liquid');
    for (let i = 0; i < 6; i++) {
        const bubble = document.createElement('span');
        bubble.className = 'bubble';
        bubble.style.left = `${15 + Math.random() * 70}%`;
        bubble.style.animationDelay = `${Math.random() * 0.5}s`;
        bubble.style.width = bubble.style.height = `${4 + Math.random() * 5}px`;
        liquid.appendChild(bubble);
        bubble.addEventListener('animationend', () => bubble.remove());
    }
}

// Goal crossed: glass glows and droplets burst outward
function celebrateGlass(glass) {
    if (REDUCED_MOTION) return;
    glass.classList.remove('celebrate');
    void glass.offsetWidth;
    glass.classList.add('celebrate');
    setTimeout(() => glass.classList.remove('celebrate'), 1800);

    for (let i = 0; i < 12; i++) {
        const drop = document.createElement('span');
        drop.className = 'burst-drop';
        const angle = (i / 12) * 2 * Math.PI + Math.random() * 0.4;
        drop.style.setProperty('--dx', `${Math.cos(angle) * (55 + Math.random() * 35)}px`);
        drop.style.setProperty('--dy', `${Math.sin(angle) * (55 + Math.random() * 35)}px`);
        glass.appendChild(drop);
        drop.addEventListener('animationend', () => drop.remove());
    }
}

async function quickAddWater(amountMl, chip) {
    if (!authToken || !amountMl) return;
    if (chip) chip.disabled = true;
    try {
        const response = await fetch('/api/water/quick', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ amount_ml: amountMl })
        });
        if (response.status === 401) { logout(); return; }
        if (!response.ok) return;
        renderStats(await response.json());
        loadHistory();
    } catch (e) { /* panel stays as-is */ } finally {
        if (chip) chip.disabled = false;
    }
}

async function loadStats() {
    if (!authToken) return;
    try {
        const response = await fetch('/api/stats', {
            headers: { 'Authorization': `Bearer ${authToken}` }
        });
        if (!response.ok) return;
        renderStats(await response.json());
    } catch (e) { /* stats are decorative; fail silently */ }
}

function renderStats(s) {
    const pct = s.water.goal_ml ? s.water.total_ml / s.water.goal_ml : 0;

    const glass = document.getElementById('waterGlass');
    if (glass) {
        glass.style.setProperty('--fill', `${Math.min(pct, 1) * 100}%`);
        // pour + bubbles when the level rises, splash the moment the goal is crossed
        if (lastWaterPct !== null && pct > lastWaterPct) pourAnimation(glass);
        if (lastWaterPct !== null && lastWaterPct < 1 && pct >= 1) celebrateGlass(glass);
    }
    lastWaterPct = pct;

    const pctEl = document.getElementById('waterPct');
    if (pctEl) {
        pctEl.textContent = `${Math.round(pct * 100)}%`;
        pctEl.classList.toggle('goal-met', pct >= 1);
    }
    const totalEl = document.getElementById('waterTotal');
    if (totalEl) countUp(totalEl, s.water.total_ml, n => `${n.toLocaleString()} ml`);
    const remEl = document.getElementById('waterRemaining');
    if (remEl) {
        remEl.textContent = pct >= 1
            ? 'Goal met, nice work!'
            : `${(s.water.goal_ml - s.water.total_ml).toLocaleString()} ml to go of ${s.water.goal_ml.toLocaleString()}`;
    }

    const metrics = {
        calories: { v: s.calories.total, g: s.calories.goal },
        protein: { v: s.protein_g.total, g: s.protein_g.goal },
        fat: { v: s.fat_g.total, g: s.fat_g.goal },
        carbs: { v: s.carbs_g.total, g: s.carbs_g.goal }
    };
    for (const [key, m] of Object.entries(metrics)) {
        const row = document.querySelector(`.macro-row[data-metric="${key}"]`);
        if (!row) continue;
        row.querySelector('[data-v]').textContent = m.v.toLocaleString();
        row.querySelector('[data-g]').textContent = m.g.toLocaleString();
        const frac = m.g ? Math.min(m.v / m.g, 1) : 0;
        row.querySelector('.bar-fill').style.width = `${frac * 100}%`;
        row.querySelector('.macro-value').classList.toggle('goal-met', m.g && m.v >= m.g);
    }

    // streak pill in the header, only shown once there's a real streak
    const pill = document.getElementById('streakPill');
    if (pill) {
        const days = s.streak_days || 0;
        pill.hidden = days < 2;
        document.getElementById('streakDays').textContent = days;
        pill.title = `${days}-day logging streak, log anything today to keep it alive`;
    }

    // compact strip for mobile
    const strip = document.getElementById('statsStrip');
    if (strip) {
        strip.innerHTML = '';
        const chips = [
            ['var(--m-water)', `<b>${s.water.total_ml.toLocaleString()}</b>/${s.water.goal_ml.toLocaleString()} ml`],
            ['var(--m-cal)', `<b>${s.calories.total.toLocaleString()}</b>/${s.calories.goal.toLocaleString()} cal`],
            ['var(--m-protein)', `<b>${s.protein_g.total}</b>/${s.protein_g.goal}g protein`],
            ['var(--m-carbs)', `<b>${s.carbs_g.total}</b>/${s.carbs_g.goal}g carbs`]
        ];
        for (const [color, html] of chips) {
            const chip = document.createElement('span');
            chip.className = 'strip-chip';
            chip.innerHTML = `<span class="dot" style="background:${color}"></span>${html}`;
            strip.appendChild(chip);
        }
    }
}

// 7-day trends chart
async function loadHistory() {
    if (!authToken) return;
    try {
        const response = await fetch('/api/history?days=7', {
            headers: { 'Authorization': `Bearer ${authToken}` }
        });
        if (!response.ok) return;
        renderHistory(await response.json());
    } catch (e) { /* decorative; fail silently */ }
}

function renderHistory(h) {
    const wrap = document.getElementById('trendChart');
    if (!wrap) return;
    wrap.innerHTML = '';
    for (const d of h.days) {
        const wPct = h.goals.water_ml ? Math.min(1, d.water_ml / h.goals.water_ml) : 0;
        const cPct = h.goals.calories ? Math.min(1, d.calories / h.goals.calories) : 0;
        const col = document.createElement('div');
        col.className = 'trend-day';
        col.title = `${d.weekday}: ${d.water_ml.toLocaleString()}ml water, ${d.calories.toLocaleString()} cal`;
        col.innerHTML =
            `<div class="trend-bars">` +
            `<div class="trend-bar water" style="height:${Math.max(4, wPct * 100)}%"></div>` +
            `<div class="trend-bar cal" style="height:${Math.max(4, cPct * 100)}%"></div>` +
            `</div><span class="trend-label">${d.weekday[0]}</span>`;
        wrap.appendChild(col);
    }
}

function toggleTypingIndicator(show) {
    const chatMessages = document.getElementById('chatMessages');
    let indicator = document.getElementById('typingIndicator');
    if (show) {
        if (!indicator) {
            indicator = document.createElement('div');
            indicator.id = 'typingIndicator';
            indicator.className = 'message bot-message typing-indicator';
            indicator.innerHTML = '<div class="message-content"><span></span><span></span><span></span></div>';
            chatMessages.appendChild(indicator);
        }
        scrollToBottom(true);
    } else if (indicator) {
        indicator.remove();
    }
}

// tag a bubble with its saved db id, drop any duplicate the stream already drew
function claimMessageId(el, id) {
    if (id == null || !el) return;
    const dup = document.querySelector(`[data-message-id="${id}"]`);
    if (dup && dup !== el) dup.remove();
    el.setAttribute('data-message-id', id);
    displayedMessageIds.add(id);
}

// Empty bot bubble that fills up token-by-token while the reply streams
function addStreamingBubble() {
    const chatMessages = document.getElementById('chatMessages');
    const div = document.createElement('div');
    div.className = 'message bot-message streaming';
    const avatar = document.createElement('span');
    avatar.className = 'avatar';
    avatar.setAttribute('aria-hidden', 'true');
    avatar.textContent = 'r';
    const content = document.createElement('div');
    content.className = 'message-content';
    div.append(avatar, content);
    chatMessages.appendChild(div);
    scrollToBottom(true);
    return { el: div, content };
}

// Show/update the "logging Big Mac..." line while the agent works.
// One line per bubble: a second tool call just updates the text.
function setToolStatus(content, label) {
    let status = content.querySelector('.tool-status');
    if (!status) {
        status = document.createElement('div');
        status.className = 'tool-status';
        status.innerHTML = '<span class="tool-status-dot" aria-hidden="true"></span><span class="tool-status-text"></span>';
        content.appendChild(status);
    }
    status.querySelector('.tool-status-text').textContent = label + '…';
}

function clearToolStatus(content) {
    const status = content.querySelector('.tool-status');
    if (status) status.remove();
}

async function sendMessage() {
    if (sending) return;
    const messageInput = document.getElementById('messageInput');
    const message = messageInput.value.trim();
    if (!message) return;

    const tempUserMessageId = 'temp_' + Date.now() + '_user';
    addMessage(message, 'user', tempUserMessageId, 'web');
    setSending(true);

    let bot = null;

    try {
        const response = await fetch('/chat/stream', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${authToken}`
            },
            body: JSON.stringify({ message })
        });

        if (response.status === 401) {
            logout();
            return;
        }
        if (!response.ok || !response.body) {
            throw new Error(`Request failed (${response.status})`);
        }
        messageInput.value = ''; // only clear once we know it went through
        bot = await consumeReplyStream(response, tempUserMessageId);
    } catch (error) {
        console.error('Error sending message:', error);
        if (bot) bot.el.remove();
        removeMessage(tempUserMessageId);
        addMessage("Sorry, I couldn't send that, check your connection and try again. Your message is still in the box.", 'bot');
        messageInput.value = message; // let the user retry without retyping
    } finally {
        setSending(false);
    }
}

// read one SSE reply stream into a bot bubble
async function consumeReplyStream(response, tempUserMessageId) {
    let bot = null;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let sep;
        while ((sep = buffer.indexOf('\n\n')) !== -1) {
            const rawEvent = buffer.slice(0, sep);
            buffer = buffer.slice(sep + 2);
            const dataLine = rawEvent.split('\n').find(l => l.startsWith('data: '));
            if (!dataLine) continue;
            const data = JSON.parse(dataLine.slice(6));

            if (data.type === 'tool') {
                if (!bot) {
                    toggleTypingIndicator(false);
                    bot = addStreamingBubble();
                }
                setToolStatus(bot.content, data.label);
                scrollToBottom();
            } else if (data.type === 'token') {
                if (!bot) {
                    toggleTypingIndicator(false);
                    bot = addStreamingBubble();
                }
                clearToolStatus(bot.content);
                bot.content.textContent += data.text;
                scrollToBottom();
            } else if (data.type === 'done') {
                if (!bot) {
                    toggleTypingIndicator(false);
                    bot = addStreamingBubble();
                }
                clearToolStatus(bot.content);
                bot.content.textContent = data.reply; // server has the final say
                bot.el.classList.remove('streaming');
                const userEl = document.querySelector(`[data-message-id="${tempUserMessageId}"]`);
                displayedMessageIds.delete(tempUserMessageId);
                claimMessageId(userEl, data.incoming_message_id);
                claimMessageId(bot.el, data.outgoing_message_id);
                loadStats(); // reflect whatever just got logged
                loadHistory();
            }
        }
    }
    return bot;
}

// User bubble containing the photo they just sent
function addPhotoMessage(objectUrl, messageId) {
    const chatMessages = document.getElementById('chatMessages');
    const div = document.createElement('div');
    div.className = 'message user-message photo-message';
    div.setAttribute('data-message-id', messageId);
    const content = document.createElement('div');
    content.className = 'message-content';
    const img = document.createElement('img');
    img.src = objectUrl;
    img.alt = 'Photo of your food';
    img.className = 'chat-photo';
    content.appendChild(img);
    div.appendChild(content);
    chatMessages.appendChild(div);
    displayedMessageIds.add(messageId);
    scrollToBottom(true);
}

async function sendPhoto(file) {
    if (sending) return;
    if (file.size > 8 * 1024 * 1024) {
        addMessage('That photo is over 8MB, most phones can pick a smaller size.', 'bot');
        return;
    }

    const tempUserMessageId = 'temp_' + Date.now() + '_photo';
    const objectUrl = URL.createObjectURL(file);
    addPhotoMessage(objectUrl, tempUserMessageId);
    setSending(true);

    let bot = null;
    try {
        const formData = new FormData();
        formData.append('photo', file);
        const response = await fetch('/chat/photo', {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${authToken}` },
            body: formData
        });

        if (response.status === 401) {
            logout();
            return;
        }
        if (!response.ok || !response.body) {
            throw new Error(`Photo upload failed (${response.status})`);
        }
        bot = await consumeReplyStream(response, tempUserMessageId);
    } catch (error) {
        console.error('Error sending photo:', error);
        if (bot) bot.el.remove();
        removeMessage(tempUserMessageId);
        addMessage("Sorry, I couldn't process that photo, try again.", 'bot');
    } finally {
        setSending(false);
    }
}

function removeMessage(messageId) {
    displayedMessageIds.delete(messageId);
    const el = document.querySelector(`[data-message-id="${messageId}"]`);
    if (el) el.remove();
}

function isNearBottom(container) {
    return container.scrollHeight - container.scrollTop - container.clientHeight < 120;
}

function scrollToBottom(force = false) {
    const chatMessages = document.getElementById('chatMessages');
    if (force || isNearBottom(chatMessages)) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
}

function renderGreetingIfEmpty() {
    const chatMessages = document.getElementById('chatMessages');
    if (!chatMessages.querySelector('.message')) {
        const greeting = currentUser && currentUser.onboarding_completed === false ? ONBOARDING_GREETING : GREETING;
        addMessage(greeting, 'bot', 'greeting');
    }
}

function addMessage(text, type, messageId = null, source = null) {
    if (messageId != null && displayedMessageIds.has(messageId)) {
        return;
    }

    const chatMessages = document.getElementById('chatMessages');
    const shouldScroll = isNearBottom(chatMessages);

    let messageType = type;
    if (source === 'blueio') {
        messageType = type === 'user' ? 'phone-user' : 'phone-bot';
    }

    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${messageType}-message`;
    if (messageId) {
        messageDiv.setAttribute('data-message-id', messageId);
    }

    const contentDiv = document.createElement('div');
    contentDiv.className = 'message-content';
    contentDiv.textContent = text;

    if (messageType === 'bot' || messageType === 'phone-bot' || messageType === 'reminder' || messageType === 'coach') {
        const avatar = document.createElement('span');
        avatar.className = 'avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.textContent = messageType === 'reminder' ? '!' : messageType === 'coach' ? '*' : 'r';
        messageDiv.appendChild(avatar);
    }
    messageDiv.appendChild(contentDiv);

    // Keep the typing indicator visually last
    const indicator = document.getElementById('typingIndicator');
    if (indicator) {
        chatMessages.insertBefore(messageDiv, indicator);
    } else {
        chatMessages.appendChild(messageDiv);
    }

    if (messageId) {
        displayedMessageIds.add(messageId);
    }

    if (shouldScroll) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
}

// live messages via SSE over fetch, EventSource can't send the auth header
async function connectMessageStream() {
    if (!authToken) return;
    if (streamAbort) {
        streamAbort.abort();
    }
    streamAbort = new AbortController();

    try {
        const response = await fetch('/api/messages/stream', {
            headers: { 'Authorization': `Bearer ${authToken}` },
            signal: streamAbort.signal
        });

        if (response.status === 401) {
            logout();
            return;
        }
        if (!response.ok || !response.body) {
            throw new Error(`Stream failed (${response.status})`);
        }

        streamFailures = 0;
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });

            let sep;
            while ((sep = buffer.indexOf('\n\n')) !== -1) {
                const rawEvent = buffer.slice(0, sep);
                buffer = buffer.slice(sep + 2);
                const dataLine = rawEvent.split('\n').find(l => l.startsWith('data: '));
                if (!dataLine) continue;
                try {
                    const data = JSON.parse(dataLine.slice(6));
                    if (data.type === 'new_message' && data.message) {
                        const msg = data.message;
                        let messageType = 'bot';
                        if (msg.direction === 'incoming') messageType = 'user';
                        else if (msg.source === 'reminder') messageType = 'reminder';
                        else if (msg.source === 'coach') messageType = 'coach';
                        addMessage(msg.text, messageType, msg.id, msg.source);
                        if (msg.direction === 'outgoing') { loadStats(); loadHistory(); } // SMS logs update panels too
                    }
                } catch (e) {
                    console.error('Bad stream event:', e);
                }
            }
        }
        throw new Error('Stream ended');
    } catch (error) {
        if (streamAbort && streamAbort.signal.aborted) return; // deliberate close
        streamFailures += 1;
        if (streamFailures >= 5) {
            // Persistent failure - check whether the session died
            const valid = await verifySession();
            if (!valid) {
                logout();
                return;
            }
            streamFailures = 0;
        }
        const delay = Math.min(30000, 2000 * Math.pow(2, streamFailures));
        setTimeout(() => {
            if (authToken) connectMessageStream();
        }, delay);
    }
}

async function loadMessageHistory() {
    if (!authToken) return;
    try {
        const response = await fetch('/api/messages/history', {
            headers: { 'Authorization': `Bearer ${authToken}` }
        });

        if (response.status === 401) {
            logout();
            return;
        }
        if (!response.ok) {
            throw new Error(`History failed (${response.status})`);
        }

        const data = await response.json();
        if (data.messages && data.messages.length > 0) {
            // Oldest first; addMessage dedupes by id so this is idempotent
            data.messages.reverse().forEach(msg => {
                let messageType = 'bot';
                if (msg.direction === 'incoming') messageType = 'user';
                else if (msg.source === 'reminder') messageType = 'reminder';
                else if (msg.source === 'coach') messageType = 'coach';
                addMessage(msg.text, messageType, msg.id, msg.source);
            });
            scrollToBottom(true);
        }
        renderGreetingIfEmpty();
    } catch (error) {
        console.error('Error loading message history:', error);
        renderGreetingIfEmpty();
    }
}
