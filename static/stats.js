// Stats & personalization page. Reads /api/history once (30 days) and renders
// summaries, a range-togglable chart, and averages. Personalization is saved
// in localStorage and applied globally by ui.js.

let history30 = null;

document.addEventListener('DOMContentLoaded', () => {
    const token = localStorage.getItem('authToken');
    if (!token) {
        window.location.replace('/login');
        return;
    }

    document.getElementById('logoutButton').addEventListener('click', () => {
        localStorage.removeItem('authToken');
        localStorage.removeItem('currentUser');
        window.location.replace('/login');
    });

    document.getElementById('rangeToggle').addEventListener('click', (e) => {
        const btn = e.target.closest('.chip');
        if (!btn || !history30) return;
        document.querySelectorAll('#rangeToggle .chip').forEach(c => c.classList.remove('active'));
        btn.classList.add('active');
        renderChart(parseInt(btn.dataset.range));
    });

    initPersonalize();
    loadHistory(token);
});

async function loadHistory(token) {
    try {
        const response = await fetch('/api/history?days=30', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (response.status === 401) { window.location.replace('/login'); return; }
        if (!response.ok) return;
        history30 = await response.json();
        renderSummary();
        renderChart(30);
        renderAverages();
    } catch (e) { /* leave placeholders */ }
}

function renderSummary() {
    const { days, goals, streak_days } = history30;
    const logged = days.filter(d => d.water_ml > 0 || d.calories > 0);

    const avg = (key) => logged.length
        ? Math.round(logged.reduce((s, d) => s + d[key], 0) / logged.length) : 0;
    const goalDays = days.filter(d => d.water_ml >= goals.water_ml).length;
    const best = days.reduce((m, d) => d.water_ml > m.water_ml ? d : m, days[0]);

    document.getElementById('sumStreak').textContent = streak_days;
    document.getElementById('sumGoalDays').textContent = `${goalDays}/${days.length}`;
    document.getElementById('sumAvgWater').textContent = `${avg('water_ml').toLocaleString()} ml`;
    document.getElementById('sumAvgCal').textContent = avg('calories').toLocaleString();
    document.getElementById('sumAvgProtein').textContent = `${avg('protein_g')}g`;
    document.getElementById('sumBestDay').textContent = best.water_ml > 0
        ? `${best.weekday} · ${(best.water_ml / 1000).toFixed(1)}L` : '–';
}

function renderChart(rangeDays) {
    const wrap = document.getElementById('bigChart');
    wrap.innerHTML = '';
    const { goals } = history30;
    const days = history30.days.slice(-rangeDays);
    for (const d of days) {
        const wPct = goals.water_ml ? Math.min(1, d.water_ml / goals.water_ml) : 0;
        const cPct = goals.calories ? Math.min(1, d.calories / goals.calories) : 0;
        const col = document.createElement('div');
        col.className = 'trend-day';
        col.title = `${d.weekday} ${d.date}: ${d.water_ml.toLocaleString()}ml water, ${d.calories.toLocaleString()} cal`;
        col.innerHTML =
            `<div class="trend-bars">` +
            `<div class="trend-bar water" style="height:${Math.max(3, wPct * 100)}%"></div>` +
            `<div class="trend-bar cal" style="height:${Math.max(3, cPct * 100)}%"></div>` +
            `</div>` +
            (rangeDays <= 7 ? `<span class="trend-label">${d.weekday[0]}</span>` : '');
        wrap.appendChild(col);
    }
}

function renderAverages() {
    const { days, goals } = history30;
    const logged = days.filter(d => d.water_ml > 0 || d.calories > 0);
    const avg = (key) => logged.length
        ? Math.round(logged.reduce((s, d) => s + d[key], 0) / logged.length) : 0;

    const metrics = {
        calories: { v: avg('calories'), g: goals.calories },
        protein: { v: avg('protein_g'), g: goals.protein_g },
        fat: { v: avg('fat_g'), g: goals.fat_g },
        carbs: { v: avg('carbs_g'), g: goals.carbs_g }
    };
    for (const [key, m] of Object.entries(metrics)) {
        const row = document.querySelector(`.macro-row[data-metric="${key}"]`);
        if (!row) continue;
        row.querySelector('[data-v]').textContent = m.v.toLocaleString();
        row.querySelector('[data-g]').textContent = m.g.toLocaleString();
        const frac = m.g ? Math.min(m.v / m.g, 1) : 0;
        row.querySelector('.bar-fill').style.width = `${frac * 100}%`;
    }
}

// personalization

function initPersonalize() {
    const swatchWrap = document.getElementById('accentSwatches');
    const current = localStorage.getItem('rita-accent') || 'sunset';
    for (const [name, theme] of Object.entries(RITA_THEMES)) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'swatch' + (name === current ? ' active' : '');
        btn.title = name;
        btn.style.background = `linear-gradient(135deg, ${theme.accent}, ${theme.accent2})`;
        btn.addEventListener('click', () => {
            localStorage.setItem('rita-accent', name);
            applyAccent(name);
            document.querySelectorAll('.swatch').forEach(s => s.classList.remove('active'));
            btn.classList.add('active');
        });
        swatchWrap.appendChild(btn);
    }

    const inputs = document.querySelectorAll('#quickAddEdit input');
    const amounts = getQuickAddAmounts();
    inputs.forEach((input, i) => { input.value = amounts[i]; });
    document.getElementById('saveQuickAdd').addEventListener('click', () => {
        const values = [...inputs].map(i => Math.min(2000, Math.max(50, parseInt(i.value) || 250)));
        localStorage.setItem('rita-quickadd', JSON.stringify(values));
        inputs.forEach((input, i) => { input.value = values[i]; });
        const hint = document.getElementById('personalizeHint');
        hint.textContent = 'Saved! Your chat page quick-add buttons are updated.';
        setTimeout(() => { hint.textContent = 'Saved on this device.'; }, 2500);
    });
}
