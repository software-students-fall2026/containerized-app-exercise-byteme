const STATUS_LABELS = {
    empty: 'Empty',
    low_stock: 'Low', 
    medium_stock: 'Medium', 
    high_stock: "High",
    full: 'Full',
};

function statusLabel(status){
    return STATUS_LABELS[status] || status;
}

function percent(ratio){
    return Math.round(ratio * 100) + '%';
}

function formatTime(timestamp){
    const date = new Date(timestamp);
    if (Number.isNaN(date.getTime())){
        return timestamp;
    }
    return date.toLocaleString([], {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
    })
}

function loadPhoto(){
    const card = document.getElementById('photo_card');
    const img = document.getElementById('latest_photo');
    img.onload = () => {
        card.hidden = false;
    };
    img.onerror = () => {
        card.hidden = true;
    };
    img.src = '/latest-photo?t=' + Date.now();
}

function renderShelves(shelves){
    const box = document.getElementById('shelves');
    box.innerHTML = '';

    for (const shelf of shelves){
        const row = document.createElement('div');
        row.className = 'shelf status-'+ shelf.status;

        const name = document.createElement('strong');
        name.textContent = shelf.shelf_id;

        const level = document.createElement('span');
        level.textContent = ` ${percent(shelf.fill_ratio)} (${statusLabel(shelf.status)})`;

        row.append(name, level);

        const missing = shelf.missing || [];
        if(missing.length > 0){
            const note = document.createElement('div');
            note.className = 'missing';
            note.textContent = 'Missing: ' + missing.join(', ');
            row.append(note);
        }
        box.append(row);
    }
}

function renderAlerts(alerts){
    const box = document.getElementById('alerts');
    box.innerHTML = '';

    for (const alert of alerts){
        const parts = [`${alert.shelf_id}: ${statusLabel(alert.status)}`];
        if (alert.missing && alert.missing.length > 0){
            parts.push('missing ' + alert.missing.join(', '));
        }
        const div = document.createElement('div');
        div.className = 'alert';
        div.textContent = parts.join(', ');
        box.append(div);
    }
}

function renderFillChart(fillHistory){
    const data = {
        ...fillHistory,
        labels: fillHistory.labels.map(formatTime),
    };

    new Chart(document.getElementById('fill_chart'), {
        type: 'line',
        data: data,
        options: {
            spanGaps: true,
            scales: {
                y: {
                    min: 0,
                    max: 1,
                    ticks: { callback: (value) => percent(value)},
                },
            },
            plugins: {
                tooltip: {
                    callbacks: {
                        label: (ctx) => `${ctx.dataset.label}: ${percent(ctx.parsed.y)}`,
                    },
                },
            },
        },
    });
}

async function load(){
    loadPhoto();

    let data;
    try {
        const response = await fetch('/api/inventory');
        if(!response.ok){
            throw new Error('HTTP ' + response.status);
        }
        data = await response.json();
    }
    catch (error){
        document.getElementById('alerts').textContent = 'Could not load inventory data.'
        return;
    }

    const shelves = data.shelves || [];
    if (shelves.length === 0){
        document.getElementById('empty').hidden = false;
        return;
    }

    renderShelves(shelves);
    renderAlerts(data.alerts || []);
    renderFillChart(data.fill_history);

}
 

load();
