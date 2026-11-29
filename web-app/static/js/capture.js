
const video = document.getElementById('video');
const canvas = document.getElementById('canvas');
const photo = document.getElementById('photo');
const start_btn = document.getElementById('start_btn');
const photo_btn = document.getElementById('photo_btn');
const file_input = document.getElementById('file_input');
const status_msg = document.getElementById('status');
const result_box = document.getElementById('result');
let stream = null;

const STATUS_LABELS = {
    empty: 'Empty',
    low_stock: 'Low',
    medium_stock: 'Medium', 
    high_stock: 'High',
    full: 'Full',
};

function statusLabel(status){
    return STATUS_LABELS[status] || status;
}

function percent(ratio){
    return Math.round(ratio * 100) + '%';
}

function renderResult(shelves){
    result_box.innerHTML = '';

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
        result_box.append(row);
    }
}

start_btn.addEventListener('click', async () => {
    try {
        stream = await navigator.mediaDevices.getUserMedia({
        video: {width: 1280, height: 720, facingMode: 'environment'},
        audio: false
    });
    video.srcObject = stream;
    video.style.display = 'block';
    photo_btn.disabled = false;
    status_msg.textContent = '';
    }
    catch(error){
        status_msg.textContent = 'Camera unavailable. Use localhost/HTTPS, or upload a picture';
    }
});

async function uploadImage(blob, filename){
    const form = new FormData();
    form.append('image', blob, filename);
    status_msg.textContent = "Uploading...";
    result_box.innerHTML = '';

    try{
        const r = await fetch ('/upload', { method: 'POST', body: form});
        const result = await r.json();

        if(r.ok){
            const shelves = result.shelves || [];
            if (shelves.length === 0){
                status_msg.textContent = 'Analyzed, but no shelves were found.';
            }
            else{
                status_msg.textContent = 'Analysis complete:';
                renderResult(shelves);
            }
        }
        else{
          status_msg.textContent = 'Error: ' + (result.error || r.status);
        }
    }
    catch(error){
        status_msg.textContent = 'Upload Failed: ' + error.message;
    }
}

photo_btn.addEventListener('click', () => {
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);

    if (stream) {
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
    }
    video.srcObject = null;
    photo_btn.disabled = true;
    video.style.display = 'none';

    canvas.toBlob(
        (blob) => {
          photo.src = URL.createObjectURL(blob);
          uploadImage(blob, 'capture.jpg');
        },
        'image/jpeg', 0.9
    );
      
});

file_input.addEventListener('change', () =>{
    if(stream){
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
    }
    video.srcObject = null;
    photo_btn.disabled = true;
    video.style.display = 'none';

    const file = file_input.files[0];
    if (file){
        photo.src = URL.createObjectURL(file);
        uploadImage(file, file.name);
    }
});
