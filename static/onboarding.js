// Onboarding wizard: three steps (about you → activity → your plan).
// State lives in `answers`; each step validates before Next unlocks.

let authToken = null;
let currentUser = null;

const ACTIVITY_MULTIPLIERS = {
    sedentary: 1.2,
    light: 1.375,
    moderate: 1.55,
    very: 1.725
};

const TOTAL_STEPS = 3;
let step = 0;
const answers = { gender: null, activity: null };

document.addEventListener('DOMContentLoaded', () => {
    authToken = localStorage.getItem('authToken');
    const storedUser = localStorage.getItem('currentUser');
    currentUser = storedUser ? JSON.parse(storedUser) : null;

    if (!authToken || !currentUser) {
        window.location.replace('/login');
        return;
    }

    setupWizard();
});

function updateStoredUser(user) {
    // Merge so we never lose fields an endpoint didn't echo back
    const merged = Object.assign({}, currentUser, user || {});
    localStorage.setItem('currentUser', JSON.stringify(merged));
}

// Calculate BMR using the Mifflin-St Jeor equation
function calculateBMR(weightKg, heightCm, age, gender) {
    const baseBMR = (10 * weightKg) + (6.25 * heightCm) - (5 * age);
    return gender === 'female' ? baseBMR - 161 : baseBMR + 5;
}

function setupWizard() {
    // step 1: gender pills
    document.getElementById('genderPills').addEventListener('click', (e) => {
        const pill = e.target.closest('.gender-pill');
        if (!pill) return;
        answers.gender = pill.dataset.gender;
        document.querySelectorAll('.gender-pill').forEach(p => p.classList.toggle('active', p === pill));
        refreshNav();
    });

    // step 2: activity cards
    document.getElementById('activityCards').addEventListener('click', (e) => {
        const card = e.target.closest('.choice-card');
        if (!card) return;
        answers.activity = card.dataset.activity;
        document.querySelectorAll('.choice-card').forEach(c => c.classList.toggle('active', c === card));
        refreshNav();
    });

    ['weight', 'height', 'age'].forEach(id => {
        document.getElementById(id).addEventListener('input', refreshNav);
    });

    document.getElementById('nextButton').addEventListener('click', () => {
        if (step < TOTAL_STEPS - 1) {
            goToStep(step + 1);
        } else {
            submitOnboarding(buildPayload(), document.getElementById('nextButton'), 'Saving…');
        }
    });
    document.getElementById('backButton').addEventListener('click', () => goToStep(step - 1));
    document.getElementById('skipLink').addEventListener('click', (e) => {
        e.preventDefault();
        submitOnboarding({ onboarding_data: { skipped: true } }, document.getElementById('nextButton'), 'Skipping…');
    });

    refreshNav();
}

function stepIsValid() {
    if (step === 0) {
        const weight = parseFloat(document.getElementById('weight').value);
        const height = parseFloat(document.getElementById('height').value);
        const age = parseInt(document.getElementById('age').value);
        return weight >= 30 && height >= 100 && age >= 13 && !!answers.gender;
    }
    if (step === 1) return !!answers.activity;
    return true; // plan step is always submittable
}

function refreshNav() {
    const next = document.getElementById('nextButton');
    next.disabled = !stepIsValid();
    next.textContent = step === TOTAL_STEPS - 1 ? 'Start tracking' : 'Next';
    document.getElementById('backButton').hidden = step === 0;
    document.getElementById('wizCount').textContent = `Step ${step + 1} of ${TOTAL_STEPS}`;
    document.getElementById('wizProgress').style.width = `${((step + 1) / TOTAL_STEPS) * 100}%`;
}

function goToStep(target) {
    step = target;
    document.querySelectorAll('.wstep').forEach(s => {
        s.classList.toggle('active', parseInt(s.dataset.step) === step);
    });
    if (step === 2) revealPlan();
    refreshNav();
}

function calculateGoals() {
    const weight = parseFloat(document.getElementById('weight').value);
    const height = parseFloat(document.getElementById('height').value);
    const age = parseInt(document.getElementById('age').value);

    const bmr = calculateBMR(weight, height, age, answers.gender);
    return {
        calories: Math.round(bmr * ACTIVITY_MULTIPLIERS[answers.activity]),
        protein: Math.round(weight * 2.20462 * 0.8) // 0.8g per lb of body weight
    };
}

// count the goals up from zero, looks better than just printing them
function revealPlan() {
    const goals = calculateGoals();
    animateValue(document.getElementById('planCalories'), goals.calories);
    animateValue(document.getElementById('planProtein'), goals.protein);
}

function animateValue(el, to) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        el.textContent = to.toLocaleString();
        return;
    }
    const start = performance.now();
    function tick(now) {
        const t = Math.min(1, (now - start) / 700);
        const eased = 1 - Math.pow(1 - t, 3);
        el.textContent = Math.round(to * eased).toLocaleString();
        if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
}

function buildPayload() {
    const goals = calculateGoals();
    return {
        onboarding_data: {
            weight_kg: parseFloat(document.getElementById('weight').value),
            height_cm: parseFloat(document.getElementById('height').value),
            age: parseInt(document.getElementById('age').value),
            gender: answers.gender,
            activity_level: answers.activity
        },
        water_goal_ml: parseInt(document.getElementById('waterGoal').value) || 2000,
        calorie_goal: goals.calories,
        protein_goal: goals.protein
    };
}

async function submitOnboarding(payload, button, busyLabel) {
    const errorDiv = document.getElementById('onboardingError');
    errorDiv.textContent = '';
    errorDiv.style.display = 'none';
    const originalLabel = button.textContent;
    button.disabled = true;
    button.textContent = busyLabel;
    try {
        const response = await fetch('/api/account/onboarding', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(payload)
        });

        if (response.status === 401) {
            localStorage.removeItem('authToken');
            localStorage.removeItem('currentUser');
            window.location.replace('/login');
            return;
        }

        const data = await response.json();
        if (response.ok) {
            updateStoredUser(data.user);
            window.location.replace('/app');
        } else {
            errorDiv.textContent = data.detail || data.message || 'Failed to save onboarding data';
            errorDiv.style.display = 'block';
            button.disabled = false;
            button.textContent = originalLabel;
        }
    } catch (error) {
        console.error('Onboarding error:', error);
        errorDiv.textContent = 'Failed to save onboarding data. Please try again.';
        errorDiv.style.display = 'block';
        button.disabled = false;
        button.textContent = originalLabel;
    }
}
