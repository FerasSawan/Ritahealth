// hidden evals dashboard, password goes out as a header on each run

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('runButton').addEventListener('click', runEvals);
    document.getElementById('adminPassword').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') runEvals();
    });
});

async function runEvals() {
    const password = document.getElementById('adminPassword').value;
    const button = document.getElementById('runButton');
    const errorDiv = document.getElementById('adminError');
    const results = document.getElementById('evalResults');
    const summary = document.getElementById('evalSummary');
    const score = document.getElementById('evalScore');
    const meta = document.getElementById('evalMeta');
    const progress = document.getElementById('evalProgress');

    errorDiv.style.display = 'none';
    if (!password) {
        errorDiv.textContent = 'Enter the admin password.';
        errorDiv.style.display = 'block';
        return;
    }

    button.disabled = true;
    button.textContent = 'Running…';
    results.innerHTML = '';
    summary.hidden = false;
    score.textContent = '…';
    progress.style.width = '0%';

    let total = 0;
    let finished = 0;
    let passed = 0;

    try {
        const response = await fetch('/api/admin/evals/run', {
            method: 'POST',
            headers: { 'X-Admin-Password': password }
        });
        if (response.status === 401) throw new Error('Wrong password');
        if (response.status === 503) throw new Error('Admin access not configured on the server');
        if (!response.ok || !response.body) throw new Error(`Request failed (${response.status})`);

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

                if (data.type === 'start') {
                    total = data.total;
                    meta.textContent = `${data.model} · ${total} cases`;
                } else if (data.type === 'case') {
                    finished++;
                    if (data.passed) passed++;
                    score.textContent = `${passed}/${finished}`;
                    progress.style.width = `${total ? (finished / total) * 100 : 0}%`;

                    const row = document.createElement('div');
                    row.className = `eval-row ${data.passed ? 'pass' : 'fail'}`;
                    row.innerHTML =
                        `<span class="eval-badge">${data.passed ? 'PASS' : 'FAIL'}</span>` +
                        `<span class="eval-msg"></span><span class="eval-calls"></span>`;
                    row.querySelector('.eval-msg').textContent = data.message;
                    row.querySelector('.eval-calls').textContent = data.calls;
                    results.appendChild(row);
                } else if (data.type === 'done') {
                    const pct = data.total ? Math.round((data.passed / data.total) * 100) : 0;
                    score.textContent = `${data.passed}/${data.total} (${pct}%)`;
                    score.classList.toggle('all-pass', data.passed === data.total);
                }
            }
        }
    } catch (error) {
        errorDiv.textContent = error.message || 'Eval run failed.';
        errorDiv.style.display = 'block';
        summary.hidden = finished === 0;
    } finally {
        button.disabled = false;
        button.textContent = 'Run evals';
    }
}
