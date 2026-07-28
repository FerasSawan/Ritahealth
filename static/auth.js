// Shared authentication JavaScript for login and signup pages

function browserTimezone() {
    try {
        return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
    } catch (e) {
        return null;
    }
}

// Check if already logged in
document.addEventListener('DOMContentLoaded', () => {
    const authToken = localStorage.getItem('authToken');
    if (authToken) {
        // Verify token is still valid
        verifySession().then(user => {
            if (user) {
                // onboarding now happens in-chat on /app, wizard stays reachable manually
                window.location.replace('/app');
            } else {
                localStorage.removeItem('authToken');
                localStorage.removeItem('currentUser');
            }
        });
    }

    // Setup form handlers
    const currentPage = window.location.pathname;
    if (currentPage.includes('login')) {
        setupLogin();
    } else if (currentPage.includes('signup')) {
        setupSignup();
    }
});

async function verifySession() {
    const authToken = localStorage.getItem('authToken');
    if (!authToken) return null;

    try {
        const response = await fetch('/api/auth/verify-session', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json'
            }
        });
        if (!response.ok) return null;
        const data = await response.json();
        return data.user || null;
    } catch (error) {
        return null;
    }
}

function showError(errorDiv, message) {
    errorDiv.textContent = message;
    errorDiv.style.display = 'block';
}

function setLoading(form, isLoading, label) {
    const button = form.querySelector('button[type="submit"]');
    if (!button) return;
    if (isLoading) {
        button.dataset.label = button.textContent;
        button.textContent = label;
        button.disabled = true;
    } else {
        button.textContent = button.dataset.label || button.textContent;
        button.disabled = false;
    }
}

function setupLogin() {
    const form = document.getElementById('loginForm');
    const errorDiv = document.getElementById('loginError');

    errorDiv.style.display = 'none';

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        errorDiv.textContent = '';
        errorDiv.style.display = 'none';

        const username = document.getElementById('loginUsername').value;
        const password = document.getElementById('loginPassword').value;

        setLoading(form, true, 'Logging in…');
        try {
            const response = await fetch('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password, timezone: browserTimezone() })
            });

            const data = await response.json();

            if (data.success && data.token) {
                localStorage.setItem('authToken', data.token);
                localStorage.setItem('currentUser', JSON.stringify(data.user));
                window.location.replace('/app');
            } else {
                showError(errorDiv, data.message || data.detail || 'Login failed');
            }
        } catch (error) {
            console.error('Login error:', error);
            showError(errorDiv, 'Login failed. Please try again.');
        } finally {
            setLoading(form, false);
        }
    });
}

function setupSignup() {
    const form = document.getElementById('signupForm');
    const errorDiv = document.getElementById('signupError');

    errorDiv.style.display = 'none';

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        errorDiv.textContent = '';
        errorDiv.style.display = 'none';

        const username = document.getElementById('signupUsername').value;
        const password = document.getElementById('signupPassword').value;
        const phoneNumber = document.getElementById('signupPhone').value;
        const name = document.getElementById('signupName').value;
        const email = document.getElementById('signupEmail').value;
        const waterGoal = document.getElementById('signupWaterGoal').value;
        const activityLevel = document.getElementById('signupActivityLevel').value;
        const fitnessGoals = document.getElementById('signupFitnessGoals').value;

        // Validation
        if (username.length < 2) {
            showError(errorDiv, 'Username must be at least 2 characters long');
            return;
        }

        if (password.length < 8) {
            showError(errorDiv, 'Password must be at least 8 characters long');
            return;
        }

        const requestBody = {
            username,
            password,
            timezone: browserTimezone()
        };

        if (phoneNumber && phoneNumber.trim()) requestBody.phone_number = phoneNumber.trim();

        if (name && name.trim()) requestBody.name = name.trim();
        if (email && email.trim()) requestBody.email = email.trim();
        if (waterGoal && waterGoal > 0) requestBody.daily_water_goal_ml = parseInt(waterGoal);
        if (activityLevel && activityLevel.trim()) requestBody.activity_level = activityLevel.trim();
        if (fitnessGoals && fitnessGoals.trim()) requestBody.fitness_goals = fitnessGoals.trim();

        setLoading(form, true, 'Creating account…');
        try {
            const response = await fetch('/api/auth/register', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(requestBody)
            });

            const data = await response.json();

            if (data.success && data.token) {
                localStorage.setItem('authToken', data.token);
                localStorage.setItem('currentUser', JSON.stringify(data.user));
                window.location.replace('/app');
            } else {
                showError(errorDiv, data.message || data.detail || 'Registration failed');
            }
        } catch (error) {
            console.error('Registration error:', error);
            showError(errorDiv, 'Registration failed. Please try again.');
        } finally {
            setLoading(form, false);
        }
    });
}
