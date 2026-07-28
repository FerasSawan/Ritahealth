// Shared UI behaviors: custom number steppers, animated logo injection,
// and device-level personalization (accent theme + quick-add amounts)

const RITA_THEMES = {
    ocean:  { accent: '#2e6f7e', accent2: '#24505b' },
    mint:   { accent: '#1f7f56', accent2: '#175f41' },
    sunset: { accent: '#c97f2b', accent2: '#96551a' },
    berry:  { accent: '#7a4a6f', accent2: '#5d3855' },
    crimson:{ accent: '#b3472f', accent2: '#8a3421' }
};

function applyAccent(name) {
    const theme = RITA_THEMES[name] || RITA_THEMES.sunset;
    const root = document.documentElement.style;
    root.setProperty('--accent', theme.accent);
    root.setProperty('--accent-2', theme.accent2);
    root.setProperty('--accent-deep', theme.accent2);
    root.setProperty('--accent-grad', theme.accent);
}

function getQuickAddAmounts() {
    try {
        const saved = JSON.parse(localStorage.getItem('rita-quickadd'));
        if (Array.isArray(saved) && saved.length === 3 && saved.every(n => Number.isFinite(n))) {
            return saved;
        }
    } catch (e) { /* fall through to default */ }
    return [250, 500, 750];
}

applyAccent(localStorage.getItem('rita-accent') || 'sunset');

// Replace the emoji/placeholder logo with the animated SVG droplet
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-logo]').forEach((el) => {
        el.classList.add('rita-logo');
        el.setAttribute('aria-hidden', 'true');
        el.innerHTML = `
            <svg viewBox="0 0 32 32" class="drop-svg">
                <path class="drop-shape"
                      d="M16 2.5 C16 2.5 6 14.5 6 21 a10 10 0 0 0 20 0 C26 14.5 16 2.5 16 2.5 Z"/>
                <ellipse class="drop-shine" cx="12" cy="19.5" rx="2" ry="3.2"/>
            </svg>
            <span class="ripple"></span>
            <span class="ripple ripple-2"></span>`;
    });
});

// Custom steppers: any .num-field gets − / + buttons wired to its input.
// Buttons hold data-step; input min/max/step attributes are respected.
document.addEventListener('click', (e) => {
    const btn = e.target.closest('.step-btn');
    if (!btn) return;
    e.preventDefault();
    const field = btn.closest('.num-field');
    const input = field && field.querySelector('input');
    if (!input || input.readOnly || input.disabled) return;

    const step = parseFloat(btn.dataset.step || input.step || 1);
    const min = input.min !== '' ? parseFloat(input.min) : -Infinity;
    const max = input.max !== '' ? parseFloat(input.max) : Infinity;
    const current = parseFloat(input.value);
    const base = Number.isFinite(current) ? current : (Number.isFinite(min) && min > 0 ? min : 0);
    let next = Math.min(max, Math.max(min, base + step));
    // avoid float dust on decimal steps
    next = Math.round(next * 100) / 100;
    input.value = next;
    input.dispatchEvent(new Event('input', { bubbles: true }));

    // tactile feedback
    btn.classList.remove('step-pop');
    void btn.offsetWidth;
    btn.classList.add('step-pop');
});
