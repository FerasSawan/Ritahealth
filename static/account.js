// Account management page JavaScript

let authToken = null;
let currentUser = null;

const ACTIVITY_MULTIPLIERS = {
    sedentary: 1.2,
    light: 1.375,
    moderate: 1.55,
    very: 1.725
};

document.addEventListener('DOMContentLoaded', () => {
    // Check authentication
    authToken = localStorage.getItem('authToken');
    const storedUser = localStorage.getItem('currentUser');
    currentUser = storedUser ? JSON.parse(storedUser) : null;

    if (!authToken || !currentUser) {
        window.location.replace('/login');
        return;
    }

    loadAccountData();
    setupAccountForm();
});

function forceLogin() {
    localStorage.removeItem('authToken');
    localStorage.removeItem('currentUser');
    window.location.replace('/login');
}

async function loadAccountData() {
    try {
        // Load user info
        const userResponse = await fetch('/api/auth/me', {
            headers: { 'Authorization': `Bearer ${authToken}` }
        });

        if (userResponse.status === 401) {
            forceLogin();
            return;
        }

        if (userResponse.ok) {
            const userData = await userResponse.json();
            currentUser = userData;

            document.getElementById('username').value = userData.username || '';
            document.getElementById('name').value = userData.name || '';
            document.getElementById('email').value = userData.email || '';
            document.getElementById('phoneNumber').value = userData.phone_number || '';
        }

        // Load settings
        const settingsResponse = await fetch('/api/account/settings', {
            headers: { 'Authorization': `Bearer ${authToken}` }
        });

        if (settingsResponse.status === 401) {
            forceLogin();
            return;
        }

        if (settingsResponse.ok) {
            const settings = await settingsResponse.json();

            if (settings.height_cm) document.getElementById('height').value = settings.height_cm;
            if (settings.weight_kg) document.getElementById('weight').value = settings.weight_kg;

            if (settings.onboarding_data) {
                const onboardingData = typeof settings.onboarding_data === 'string'
                    ? JSON.parse(settings.onboarding_data)
                    : settings.onboarding_data;

                // Older accounts stored weight/height under different keys
                const storedWeight = onboardingData.weight_kg || onboardingData.weight;
                const storedHeight = onboardingData.height_cm || onboardingData.height;
                if (!settings.height_cm && storedHeight) document.getElementById('height').value = storedHeight;
                if (!settings.weight_kg && storedWeight) document.getElementById('weight').value = storedWeight;
                if (onboardingData.age) document.getElementById('age').value = onboardingData.age;
                if (onboardingData.gender) document.getElementById('gender').value = onboardingData.gender;
                if (onboardingData.activity_level) document.getElementById('activityLevel').value = onboardingData.activity_level;
            }

            if (settings.water_goal_ml) document.getElementById('waterGoal').value = settings.water_goal_ml;
            if (settings.calorie_goal) document.getElementById('calorieGoal').value = settings.calorie_goal;
            if (settings.protein_goal) document.getElementById('proteinGoal').value = settings.protein_goal;
            if (settings.fat_goal) document.getElementById('fatGoal').value = settings.fat_goal;
            if (settings.carb_goal) document.getElementById('carbGoal').value = settings.carb_goal;
        }
    } catch (error) {
        console.error('Error loading account data:', error);
        const errorDiv = document.getElementById('accountError');
        errorDiv.textContent = 'Could not load your settings, check your connection and refresh.';
        errorDiv.style.display = 'block';
    }
}

function setupAccountForm() {
    const form = document.getElementById('accountForm');
    const errorDiv = document.getElementById('accountError');
    const successDiv = document.getElementById('accountSuccess');
    const logoutButton = document.getElementById('logoutButton');

    errorDiv.style.display = 'none';
    successDiv.style.display = 'none';

    // never auto-overwrite goals, the recalculate link fills them on request
    const recalcLink = document.getElementById('recalcGoals');
    if (recalcLink) {
        recalcLink.addEventListener('click', (e) => {
            e.preventDefault();
            const weight = parseFloat(document.getElementById('weight').value);
            const height = parseFloat(document.getElementById('height').value);
            const age = parseInt(document.getElementById('age').value);
            const gender = document.getElementById('gender').value;
            const activity = document.getElementById('activityLevel').value;

            if (!weight || !height || !age || !gender) {
                errorDiv.textContent = 'Fill in weight, height, age, and gender first to recalculate.';
                errorDiv.style.display = 'block';
                return;
            }
            errorDiv.style.display = 'none';
            const bmr = calculateBMR(weight, height, age, gender);
            const multiplier = ACTIVITY_MULTIPLIERS[activity] || 1.375;
            const calories = Math.round(bmr * multiplier);
            const proteinG = Math.round(weight * 2.20462 * 0.8);
            const fatG = Math.round(calories * 0.25 / 9);            // 25% of calories
            const carbG = Math.round(Math.max(0, calories - proteinG * 4 - fatG * 9) / 4); // remainder
            document.getElementById('calorieGoal').value = calories;
            document.getElementById('proteinGoal').value = proteinG;
            document.getElementById('fatGoal').value = fatG;
            document.getElementById('carbGoal').value = carbG;
        });
    }

    logoutButton.addEventListener('click', () => {
        const token = authToken;
        if (token) {
            fetch('/api/auth/logout', {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${token}` }
            }).catch(() => {});
        }
        forceLogin();
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        errorDiv.textContent = '';
        successDiv.textContent = '';
        errorDiv.style.display = 'none';
        successDiv.style.display = 'none';

        const username = document.getElementById('username').value;
        const name = document.getElementById('name').value;
        const email = document.getElementById('email').value;
        const phoneNumber = document.getElementById('phoneNumber').value;
        const weight = parseFloat(document.getElementById('weight').value);
        const height = parseFloat(document.getElementById('height').value);
        const age = parseInt(document.getElementById('age').value);
        const gender = document.getElementById('gender').value;
        const activity = document.getElementById('activityLevel').value;
        const waterGoal = parseInt(document.getElementById('waterGoal').value);
        const calorieGoal = parseInt(document.getElementById('calorieGoal').value);
        const proteinGoal = parseInt(document.getElementById('proteinGoal').value);
        const fatGoal = parseInt(document.getElementById('fatGoal').value);
        const carbGoal = parseInt(document.getElementById('carbGoal').value);
        const currentPassword = document.getElementById('currentPassword').value.trim();
        const newPassword = document.getElementById('newPassword').value.trim();
        const confirmPassword = document.getElementById('confirmPassword').value.trim();

        // Validate password change
        if (newPassword) {
            if (!currentPassword) {
                errorDiv.textContent = 'Current password is required to change password';
                errorDiv.style.display = 'block';
                return;
            }
            if (newPassword !== confirmPassword) {
                errorDiv.textContent = 'New passwords do not match';
                errorDiv.style.display = 'block';
                return;
            }
            if (newPassword.length < 8) {
                errorDiv.textContent = 'New password must be at least 8 characters long';
                errorDiv.style.display = 'block';
                return;
            }
        }

        const onboardingData = {};
        if (weight) onboardingData.weight_kg = weight;
        if (height) onboardingData.height_cm = height;
        if (age) onboardingData.age = age;
        if (gender) onboardingData.gender = gender;
        if (activity) onboardingData.activity_level = activity;

        const submitButton = form.querySelector('button[type="submit"]');
        const originalLabel = submitButton.textContent;
        submitButton.disabled = true;
        submitButton.textContent = 'Saving…';

        try {
            const response = await fetch('/api/account/update', {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${authToken}`,
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    username,
                    name: name || null,
                    email: email || null,
                    phone_number: phoneNumber,
                    height_cm: height || null,
                    weight_kg: weight || null,
                    onboarding_data: onboardingData,
                    water_goal_ml: waterGoal || null,
                    calorie_goal: calorieGoal || null,
                    protein_goal: proteinGoal || null,
                    fat_goal: fatGoal || null,
                    carb_goal: carbGoal || null,
                    current_password: currentPassword || null,
                    new_password: newPassword || null
                })
            });

            if (response.status === 401) {
                forceLogin();
                return;
            }

            const data = await response.json();

            if (response.ok) {
                successDiv.textContent = 'Settings saved successfully!';
                successDiv.style.display = 'block';

                if (data.user) {
                    const merged = Object.assign({}, currentUser, data.user);
                    localStorage.setItem('currentUser', JSON.stringify(merged));
                    currentUser = merged;
                }
                document.getElementById('currentPassword').value = '';
                document.getElementById('newPassword').value = '';
                document.getElementById('confirmPassword').value = '';
                setTimeout(() => {
                    successDiv.textContent = '';
                    successDiv.style.display = 'none';
                }, 3000);
            } else {
                errorDiv.textContent = data.detail || data.message || 'Failed to save settings';
                errorDiv.style.display = 'block';
            }
        } catch (error) {
            console.error('Account update error:', error);
            errorDiv.textContent = 'Failed to save settings. Please try again.';
            errorDiv.style.display = 'block';
        } finally {
            submitButton.disabled = false;
            submitButton.textContent = originalLabel;
        }
    });
}

// Calculate BMR using Mifflin-St Jeor equation
function calculateBMR(weightKg, heightCm, age, gender) {
    const baseBMR = (10 * weightKg) + (6.25 * heightCm) - (5 * age);
    return gender === 'female' ? baseBMR - 161 : baseBMR + 5;
}
