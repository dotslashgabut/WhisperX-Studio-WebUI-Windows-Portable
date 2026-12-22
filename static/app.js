const $ = (id) => document.getElementById(id);
let selectedFile = null;
let uploadPreviewMedia = null;
let uploadPreviewUrl = null;
let activeSource = 'file';
let microphoneStream = null;
let microphoneRecorder = null;
let microphoneChunks = [];
let recordingStartedAt = 0;
let recordingTimer = null;
let discardMicrophoneRecording = false;
let microphoneRequestId = 0;
let activeJob = null;
let activeJobKind = 'transcription';
let latestTranscript = '';
let polling = false;
let playbackMedia = null;
let playbackWords = [];
let playbackSegments = [];
let activeHighlight = null;
let activeSegmentHighlight = null;
let activeWordHighlight = null;
let playbackFrame = 0;

const prettyBytes = (bytes) => {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / (1024 ** i)).toFixed(i > 1 ? 2 : 1)} ${units[i]}`;
};
const safeText = (value) => String(value ?? '');
const formatClock = (seconds) => {
  const s = Math.max(0, Number(seconds || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = (s % 60).toFixed(2);
  return h ? `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(Math.floor(sec)).padStart(2,'0')}` : `${String(m).padStart(2,'0')}:${String(Math.floor(sec)).padStart(2,'0')}`;
};
const formatPlaybackClock = (seconds) => {
  const s = Math.max(0, Number(seconds || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = (s % 60).toFixed(2).padStart(5, '0');
  return h ? `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${sec}` : `${String(m).padStart(2,'0')}:${sec}`;
};

async function refreshModelCacheStatus() {
  try {
    const response = await fetch('/api/models', { cache: 'no-store' });
    if (!response.ok) throw new Error('Unable to read model cache.');
    const data = await response.json();
    const selected = $('model').value;
    const entry = data.cache?.[selected];
    const status = $('model-cache-status');
    const button = $('download-model');
    if (!entry) return;
    if (entry.downloaded) {
      status.textContent = `✓ ${selected} is already downloaded`;
      button.textContent = '✓ Already downloaded';
      button.disabled = Boolean(activeJob);
      button.title = 'This model is already present in the local cache.';
    } else if (data.offline_mode) {
      status.textContent = `Offline mode · ${selected} is not cached`;
      button.textContent = 'Offline · model unavailable';
      button.disabled = true;
      button.title = 'Connect to the internet and download this model first.';
    } else {
      status.textContent = 'Model downloads on first use';
      button.textContent = '↓ Download model';
      button.disabled = Boolean(activeJob);
      button.title = 'Download this model into the local cache.';
    }
  } catch (error) {
    $('model-cache-status').textContent = 'Model cache status unavailable';
  }
}

async function checkHealth() {
  try {
    const response = await fetch('/api/health');
    const data = await response.json();
    const ready = data.whisperx_installed && data.torch_installed;
    $('health-dot').style.background = ready ? 'var(--lime)' : 'var(--orange)';
    $('health-label').textContent = ready ? 'LOCAL ENGINE READY' : 'ENGINE NEEDS SETUP';
    $('runtime-version').textContent = `Py ${data.python || '—'}`;
    $('runtime-device').textContent = data.cuda_available ? 'NVIDIA CUDA' : 'CPU';
    $('runtime-engine').textContent = data.whisperx_installed ? `WhisperX ${data.whisperx_version || ''}` : 'Not installed';
    $('health-message').textContent = data.offline_mode
      ? 'OFFLINE MODE · local cached models only'
      : (data.cuda_available ? (data.cuda_device || 'CUDA ready') : (data.cuda_error ? 'CUDA libraries missing; CPU mode ready' : 'CPU inference available'));
    if (!ready) $('health-message').textContent = 'Run Setup_CPU.bat from the project folder';
    refreshModelCacheStatus();
  } catch (error) {
    $('health-label').textContent = 'LOCAL API OFFLINE';
    $('health-message').textContent = 'Start the server with Start_WebUI.bat';
    $('health-dot').style.background = 'var(--red)';
  }
}

function setUploadPreviewButton(state) {
  const button = $('upload-preview-toggle');
  const icons = {
    play: '<svg class="preview-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10-6.5z"/></svg>',
    pause: '<svg class="preview-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 5.5h3.5v13H7.5zM13 5.5h3.5v13H13z"/></svg>',
    loading: '<svg class="preview-icon is-loading" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/></svg>'
  };
  const labels = { play: 'Play preview', pause: 'Pause preview', loading: 'Loading preview', unavailable: 'Preview unavailable' };
  button.innerHTML = icons[state] || icons.play;
  button.setAttribute('aria-label', labels[state] || labels.play);
  button.title = labels[state] || labels.play;
}

function clearUploadPreview() {
  if (uploadPreviewMedia) {
    uploadPreviewMedia.pause();
    uploadPreviewMedia.removeAttribute('src');
    uploadPreviewMedia.load();
  }
  uploadPreviewMedia = null;
  $('upload-preview-media').replaceChildren();
  if (uploadPreviewUrl) URL.revokeObjectURL(uploadPreviewUrl);
  uploadPreviewUrl = null;
  $('upload-preview').hidden = true;
  $('upload-preview-toggle').disabled = true;
  setUploadPreviewButton('play');
  $('upload-preview-seek').value = '0';
  $('upload-preview-seek').disabled = true;
  $('upload-preview-time').textContent = '00:00 / 00:00';
  $('upload-preview-error').hidden = true;
}
function formatPreviewTime(value) {
  const seconds = Math.max(0, Number(value) || 0);
  const minutes = Math.floor(seconds / 60);
  const wholeSeconds = Math.floor(seconds % 60);
  return `${String(minutes).padStart(2, '0')}:${String(wholeSeconds).padStart(2, '0')}`;
}
function updateUploadPreview() {
  if (!uploadPreviewMedia) return;
  const duration = Number.isFinite(uploadPreviewMedia.duration) ? uploadPreviewMedia.duration : 0;
  const current = Number(uploadPreviewMedia.currentTime) || 0;
  $('upload-preview-time').textContent = `${formatPreviewTime(current)} / ${formatPreviewTime(duration)}`;
  $('upload-preview-seek').value = duration > 0 ? String(Math.round(current / duration * 1000)) : '0';
  setUploadPreviewButton(uploadPreviewMedia.paused || uploadPreviewMedia.ended ? 'play' : 'pause');
}
function prepareUploadPreview(file) {
  clearUploadPreview();
  const extension = file.name.split('.').pop().toLowerCase();
  const isVideo = (file.type || '').startsWith('video/') || ['mp4', 'mkv', 'mov', 'webm', 'avi', 'mpeg', 'mpg'].includes(extension);
  uploadPreviewUrl = URL.createObjectURL(file);
  const media = document.createElement(isVideo ? 'video' : 'audio');
  media.className = 'upload-preview-player';
  media.preload = 'metadata';
  media.playsInline = true;
  media.src = uploadPreviewUrl;
  media.addEventListener('loadedmetadata', () => {
    $('upload-preview-toggle').disabled = false;
    $('upload-preview-seek').disabled = !(media.duration > 0);
    updateUploadPreview();
  });
  media.addEventListener('timeupdate', updateUploadPreview);
  media.addEventListener('durationchange', updateUploadPreview);
  media.addEventListener('play', updateUploadPreview);
  media.addEventListener('pause', updateUploadPreview);
  media.addEventListener('ended', updateUploadPreview);
  media.addEventListener('error', () => {
    $('upload-preview-error').hidden = false;
    $('upload-preview-error').textContent = 'This browser cannot preview the selected media codec. You can still submit the file to WhisperX.';
    $('upload-preview-toggle').disabled = true;
    setUploadPreviewButton('unavailable');
  });
  $('upload-preview-media').appendChild(media);
  uploadPreviewMedia = media;
  $('upload-preview').hidden = false;
  $('upload-preview-toggle').disabled = true;
  setUploadPreviewButton('loading');
}
function setFile(file) {
  if (!file) return;
  clearUploadPreview();
  selectedFile = file;
  $('selected-name').textContent = file.name;
  $('selected-size').textContent = prettyBytes(file.size);
  $('selected-file').hidden = false;
  $('dropzone').style.display = 'none';
  $('transcribe').disabled = false;
  $('progress-panel').hidden = true;
  $('result-panel').hidden = true;
  prepareUploadPreview(file);
}
function clearFile() {
  clearUploadPreview();
  selectedFile = null;
  $('file-input').value = '';
  $('selected-file').hidden = true;
  $('dropzone').style.display = 'flex';
  $('transcribe').disabled = true;
}
$('browse-files').addEventListener('click', (event) => { event.stopPropagation(); $('file-input').click(); });
$('dropzone').addEventListener('click', () => $('file-input').click());
$('dropzone').addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); $('file-input').click(); } });
$('file-input').addEventListener('change', (event) => setFile(event.target.files[0]));
$('remove-file').addEventListener('click', clearFile);

function formatRecordingTime(totalSeconds) {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}
function updateRecordingTimer() {
  $('mic-timer').textContent = formatRecordingTime((Date.now() - recordingStartedAt) / 1000);
}
function releaseMicrophone() {
  if (microphoneStream) {
    microphoneStream.getTracks().forEach((track) => track.stop());
    microphoneStream = null;
  }
}
function setMicrophoneState(state, message) {
  const dot = $('mic-status-dot');
  dot.classList.toggle('is-recording', state === 'recording');
  dot.classList.toggle('is-ready', state === 'ready');
  $('mic-status').textContent = message;
  $('start-recording').disabled = ['recording', 'requesting', 'processing'].includes(state);
  $('stop-recording').disabled = state !== 'recording';
  $('mic-source').classList.toggle('is-recording', state === 'recording');
}
function switchAudioSource(source) {
  if (source === activeSource) return;
  microphoneRequestId += 1;
  if (microphoneRecorder && microphoneRecorder.state === 'recording') {
    discardMicrophoneRecording = true;
    microphoneRecorder.stop();
  } else {
    releaseMicrophone();
  }
  clearFile();
  activeSource = source;
  const useMicrophone = source === 'microphone';
  $('source-file-tab').classList.toggle('is-active', !useMicrophone);
  $('source-mic-tab').classList.toggle('is-active', useMicrophone);
  $('source-file-tab').setAttribute('aria-selected', String(!useMicrophone));
  $('source-mic-tab').setAttribute('aria-selected', String(useMicrophone));
  $('file-source').hidden = useMicrophone;
  $('mic-source').hidden = !useMicrophone;
  $('progress-panel').hidden = true;
  $('result-panel').hidden = true;
  $('mic-error').hidden = true;
  $('start-recording').innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/></svg> Start recording';
  $('mic-timer').textContent = '00:00';
  setMicrophoneState('idle', 'Microphone is idle');
}
$('source-file-tab').addEventListener('click', () => switchAudioSource('file'));
$('source-mic-tab').addEventListener('click', () => switchAudioSource('microphone'));

async function startMicrophoneRecording() {
  $('mic-error').hidden = true;
  if (!navigator.mediaDevices?.getUserMedia) {
    $('mic-error').textContent = window.isSecureContext
      ? 'This browser does not support microphone capture. Try a recent version of Chrome, Edge, or Firefox.'
      : 'Microphone access requires a secure page. Open this WebUI through localhost or HTTPS.';
    $('mic-error').hidden = false;
    return;
  }
  if (!window.MediaRecorder) {
    $('mic-error').textContent = 'MediaRecorder is not supported by this browser. Try a recent version of Chrome, Edge, or Firefox.';
    $('mic-error').hidden = false;
    return;
  }

  clearFile();
  $('mic-timer').textContent = '00:00';
  setMicrophoneState('requesting', 'Waiting for microphone permission…');
  const requestId = ++microphoneRequestId;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    });
    if (requestId !== microphoneRequestId || activeSource !== 'microphone') {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    microphoneStream = stream;
    const mimeCandidates = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'];
    const mimeType = mimeCandidates.find((type) => MediaRecorder.isTypeSupported(type));
    microphoneRecorder = mimeType
      ? new MediaRecorder(microphoneStream, { mimeType })
      : new MediaRecorder(microphoneStream);
    microphoneChunks = [];
    discardMicrophoneRecording = false;

    microphoneRecorder.addEventListener('dataavailable', (event) => {
      if (event.data && event.data.size > 0) microphoneChunks.push(event.data);
    });
    microphoneRecorder.addEventListener('error', (event) => {
      const reason = event.error?.message || 'The browser could not continue recording.';
      $('mic-error').textContent = `Recording error: ${reason}`;
      $('mic-error').hidden = false;
    });
    microphoneRecorder.addEventListener('stop', () => {
      if (recordingTimer) window.clearInterval(recordingTimer);
      recordingTimer = null;
      releaseMicrophone();
      const shouldDiscard = discardMicrophoneRecording;
      discardMicrophoneRecording = false;
      const actualMime = microphoneRecorder?.mimeType || microphoneChunks[0]?.type || 'audio/webm';
      const extension = actualMime.includes('ogg') ? 'ogg' : actualMime.includes('mp4') ? 'm4a' : 'webm';
      const blob = new Blob(microphoneChunks, { type: actualMime });
      microphoneRecorder = null;
      $('start-recording').innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/></svg> Start another recording';
      if (shouldDiscard) {
        microphoneChunks = [];
        setMicrophoneState('idle', 'Recording discarded');
        $('mic-timer').textContent = '00:00';
        return;
      }
      if (!blob.size) {
        microphoneChunks = [];
        setMicrophoneState('idle', 'No audio captured');
        $('mic-error').textContent = 'The recording is empty. Check your microphone input and try again.';
        $('mic-error').hidden = false;
        return;
      }
      const recording = new File([blob], `microphone-recording-${new Date().toISOString().replace(/[:.]/g, '-')}.${extension}`, {
        type: actualMime,
        lastModified: Date.now()
      });
      microphoneChunks = [];
      setMicrophoneState('ready', 'Recording ready · review it below before transcription');
      setFile(recording);
    });

    recordingStartedAt = Date.now();
    microphoneRecorder.start(250);
    setMicrophoneState('recording', 'Recording · microphone is active');
    $('start-recording').innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/></svg> Recording…';
    recordingTimer = window.setInterval(updateRecordingTimer, 250);
    updateRecordingTimer();
  } catch (error) {
    if (requestId !== microphoneRequestId) return;
    releaseMicrophone();
    microphoneRecorder = null;
    setMicrophoneState('idle', 'Microphone is idle');
    $('start-recording').innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/></svg> Start recording';
    let message = error.message || 'Unable to access the microphone.';
    if (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError') {
      message = 'Microphone permission was denied. Allow microphone access in your browser site settings, then try again.';
    } else if (error.name === 'NotFoundError' || error.name === 'DevicesNotFoundError') {
      message = 'No microphone was found. Connect or enable a microphone, then try again.';
    } else if (error.name === 'NotReadableError' || error.name === 'TrackStartError') {
      message = 'The microphone is unavailable or being used by another application.';
    }
    $('mic-error').textContent = message;
    $('mic-error').hidden = false;
  }
}
function stopMicrophoneRecording() {
  if (!microphoneRecorder || microphoneRecorder.state !== 'recording') return;
  microphoneRecorder.stop();
  $('start-recording').innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/></svg> Start another recording';
  setMicrophoneState('processing', 'Finishing recording…');
  $('stop-recording').disabled = true;
}
$('start-recording').addEventListener('click', startMicrophoneRecording);
$('stop-recording').addEventListener('click', stopMicrophoneRecording);
window.addEventListener('beforeunload', () => {
  microphoneRequestId += 1;
  if (recordingTimer) window.clearInterval(recordingTimer);
  releaseMicrophone();
});
$('upload-preview-toggle').addEventListener('click', async () => {
  if (!uploadPreviewMedia) return;
  if (uploadPreviewMedia.paused || uploadPreviewMedia.ended) {
    try { await uploadPreviewMedia.play(); } catch (error) { $('upload-preview-error').hidden = false; $('upload-preview-error').textContent = `Preview could not start: ${error.message}`; }
  } else uploadPreviewMedia.pause();
  updateUploadPreview();
});
$('upload-preview-seek').addEventListener('input', () => {
  if (!uploadPreviewMedia || !Number.isFinite(uploadPreviewMedia.duration)) return;
  uploadPreviewMedia.currentTime = Number($('upload-preview-seek').value) / 1000 * uploadPreviewMedia.duration;
  updateUploadPreview();
});
['dragenter','dragover'].forEach((name) => $('dropzone').addEventListener(name, (event) => { event.preventDefault(); $('dropzone').classList.add('dragover'); }));
['dragleave','drop'].forEach((name) => $('dropzone').addEventListener(name, (event) => { event.preventDefault(); $('dropzone').classList.remove('dragover'); }));
$('dropzone').addEventListener('drop', (event) => setFile(event.dataTransfer.files[0]));
$('batch-size').addEventListener('input', () => $('batch-value').textContent = $('batch-size').value);
$('diarize').addEventListener('change', () => $('token-box').hidden = !$('diarize').checked);
function applyTaskMode() {
  const translate = $('task-mode').value === 'translate';
  $('task-mode-hint').textContent = translate
    ? 'Translate speech into English. Translation text cannot be word-aligned to the original-language audio, so playback and lyric exports use segment timestamps.'
    : 'Transcribe speech in its original language. Word-level alignment is available when supported.';
  $('align').disabled = translate;
  $('align-row').title = translate ? 'Word-level alignment is unavailable for translated text.' : '';
  $('start-label').textContent = translate ? 'Start translation' : 'Start transcription';
  $('progress-title').textContent = translate ? 'Preparing translation' : 'Preparing transcription';
}
$('task-mode').addEventListener('change', applyTaskMode);
applyTaskMode();

function showProgress(title='Working on your audio') {
  $('progress-panel').hidden = false;
  $('result-panel').hidden = true;
  $('progress-title').textContent = title;
  $('progress-percent').textContent = '0%';
  $('progress-bar').style.width = '0%';
  $('progress-message').textContent = 'Uploading file…';
  $('progress-state').textContent = 'QUEUED';
  $('abort-job').hidden = true;
  $('abort-job').disabled = false;
  $('abort-job').textContent = '■ Abort';
  $('processing-spinner').classList.remove('done');
  $('processing-spinner').style.display = 'inline-block';
  $('error-message').hidden = true;
}
function updateProgress(job) {
  const percent = Math.max(0, Math.min(100, Number(job.progress || 0)));
  $('progress-percent').textContent = `${percent}%`;
  $('progress-bar').style.width = `${percent}%`;
  $('progress-message').textContent = job.message || 'Processing…';
  $('progress-state').textContent = job.status === 'cancelling' ? 'ABORTING' : safeText(job.status).toUpperCase();
  if (job.status === 'cancelling') {
    $('abort-job').disabled = true;
    $('abort-job').textContent = 'Aborting…';
    $('progress-title').textContent = 'Abort requested';
  }
  if (job.status === 'cancelled') {
    $('abort-job').hidden = true;
    $('processing-spinner').style.display = 'none';
    $('progress-title').textContent = 'Job aborted';
    $('progress-message').textContent = job.message || 'The job was cancelled.';
  }
  if (job.status === 'completed') {
    $('abort-job').hidden = true;
    $('processing-spinner').classList.add('done');
    $('progress-title').textContent = job.kind === 'model_download' ? 'Model ready' : 'Your audio is ready';
    $('progress-message').textContent = job.message || (job.kind === 'model_download' ? 'Model is available locally.' : 'Processing complete.');
    $('processing-spinner').style.display = 'none';
  }
  if (job.status === 'failed') {
    $('abort-job').hidden = true;
    $('processing-spinner').style.display = 'none';
    $('error-message').hidden = false;
    $('error-message').textContent = job.error || 'Unknown error.';
    $('progress-title').textContent = 'Something went wrong';
  }
}
async function waitForJob(jobId) {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      const statusUrl = activeJobKind === 'model' ? `/api/jobs/${jobId}` : `/v2/audio/transcriptions/${jobId}`;
      const response = await fetch(statusUrl);
      const job = await response.json();
      if (!response.ok) throw new Error(job.detail || 'Unable to read job status.');
      updateProgress(job);
      if (job.status === 'completed') {
        if (job.result?.segments) renderResult(job.result);
        break;
      }
      if (job.status === 'failed' || job.status === 'cancelled') break;
      await new Promise(resolve => setTimeout(resolve, 1200));
    }
  } catch (error) {
    $('error-message').hidden = false;
    $('error-message').textContent = error.message;
  } finally {
    const finishedJobKind = activeJobKind;
    polling = false;
    $('abort-job').hidden = true;
    $('abort-job').disabled = false;
    $('abort-job').textContent = '■ Abort';
    activeJob = null;
    activeJobKind = 'transcription';
    $('transcribe').disabled = !selectedFile;
    $('download-model').disabled = false;
    if (finishedJobKind === 'model') await refreshModelCacheStatus();
  }
}

$('transcribe').addEventListener('click', async () => {
  if (!selectedFile) return;
  if ($('diarize').checked && !$('hf-token').value.trim()) {
    $('token-box').hidden = false;
    $('hf-token').focus();
    return;
  }
  const form = new FormData();
  form.append('file', selectedFile);
  form.append('model', $('model').value);
  form.append('device', $('device').value);
  form.append('compute_type', $('compute').value);
  form.append('language', $('language').value);
  form.append('task', $('task-mode').value);
  form.append('auto_fallback', $('auto-fallback').checked ? 'true' : 'false');
  form.append('batch_size', $('batch-size').value);
  form.append('align', $('task-mode').value === 'transcribe' && $('align').checked ? 'true' : 'false');
  form.append('diarize', $('diarize').checked ? 'true' : 'false');
  form.append('hf_token', $('hf-token').value);
  form.append('min_speakers', $('min-speakers').value || '0');
  form.append('max_speakers', $('max-speakers').value || '0');
  $('transcribe').disabled = true;
  $('download-model').disabled = true;
  showProgress('Uploading your audio');
  try {
    const response = await fetch('/v2/audio/transcriptions', { method: 'POST', body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Unable to start transcription.');
    activeJob = data.job_id;
    activeJobKind = 'transcription';
    showProgress($('task-mode').value === 'translate' ? 'Translating speech into English' : 'Transcribing speech');
    $('abort-job').hidden = false;
    waitForJob(activeJob);
  } catch (error) {
    $('error-message').hidden = false;
    $('error-message').textContent = error.message;
    $('progress-title').textContent = 'Upload failed';
    $('progress-state').textContent = 'FAILED';
    $('transcribe').disabled = !selectedFile;
    $('download-model').disabled = false;
  }
});

$('abort-job').addEventListener('click', async () => {
  const jobId = activeJob;
  if (!jobId) return;
  const button = $('abort-job');
  button.disabled = true;
  button.textContent = 'Aborting…';
  try {
    const abortUrl = activeJobKind === 'model' ? `/api/jobs/${jobId}/abort` : `/v2/audio/transcriptions/${jobId}/abort`;
    const response = await fetch(abortUrl, { method: 'POST' });
    const job = await response.json();
    if (!response.ok) throw new Error(job.detail || 'Unable to abort this job.');
    updateProgress(job);
  } catch (error) {
    button.disabled = false;
    button.textContent = '■ Abort';
    $('progress-message').textContent = `Abort failed: ${error.message}`;
  }
});

function seekPlayback(seconds, autoplay = true) {
  if (!playbackMedia || !Number.isFinite(Number(seconds))) return;
  const target = Math.max(0, Number(seconds));
  try {
    playbackMedia.currentTime = target;
    if (autoplay) playbackMedia.play().catch(() => {});
  } catch (error) {
    console.warn('Unable to seek playback:', error);
  }
}

function playbackSyncFrame() {
  syncPlayback();
  if (playbackMedia && !playbackMedia.paused && !playbackMedia.ended) {
    playbackFrame = requestAnimationFrame(playbackSyncFrame);
  } else {
    playbackFrame = 0;
  }
}

function startPlaybackSync() {
  if (!playbackFrame) playbackFrame = requestAnimationFrame(playbackSyncFrame);
}

function stopPlaybackSync() {
  if (playbackFrame) cancelAnimationFrame(playbackFrame);
  playbackFrame = 0;
  syncPlayback();
}

function setNowPlayingLabel(text) {
  const label = $('playback-current');
  label.textContent = text;
  // Keep the visual two-line clamp while making the complete text available on hover.
  label.title = text;
}

function syncPlayback() {
  if (!playbackMedia) return;
  const current = Number(playbackMedia.currentTime || 0);
  $('playback-time').textContent = `${formatPlaybackClock(current)} / ${formatPlaybackClock(playbackMedia.duration || 0)}`;

  let currentSegment = null;
  for (const item of playbackSegments) {
    if (current >= item.start && current <= item.end) {
      currentSegment = item;
      break;
    }
  }

  let currentWord = null;
  if (currentSegment) {
    const words = currentSegment.words;
    for (let index = 0; index < words.length; index++) {
      const word = words[index];
      const nextStart = words[index + 1]?.start;
      const wordEnd = Number.isFinite(word.end) ? word.end : (Number.isFinite(nextStart) ? nextStart : currentSegment.end);
      if (current >= word.start && current <= Math.max(word.start, wordEnd)) {
        currentWord = word;
        break;
      }
    }
  }

  const nextSegmentHighlight = currentSegment?.node || null;
  const nextWordHighlight = currentWord?.node || null;
  const nextScrollTarget = nextWordHighlight || nextSegmentHighlight;
  if (activeSegmentHighlight !== nextSegmentHighlight) {
    activeSegmentHighlight?.classList.remove('is-active');
    nextSegmentHighlight?.classList.add('is-active');
    activeSegmentHighlight = nextSegmentHighlight;
  }
  if (activeWordHighlight !== nextWordHighlight) {
    activeWordHighlight?.classList.remove('is-active');
    nextWordHighlight?.classList.add('is-active');
    activeWordHighlight = nextWordHighlight;
  }
  if (activeHighlight !== nextScrollTarget) {
    activeHighlight = nextScrollTarget;
    if (nextScrollTarget && playbackMedia && !playbackMedia.paused) {
      nextScrollTarget.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
    }
  }

  if (currentWord) {
    const speaker = currentSegment?.speaker ? `${currentSegment.speaker}: ` : '';
    setNowPlayingLabel(`${speaker}${currentWord.label.trim()}`);
  } else if (currentSegment) {
    const speaker = currentSegment.speaker ? `${currentSegment.speaker}: ` : '';
    setNowPlayingLabel(`${speaker}${currentSegment.label}`);
  } else {
    setNowPlayingLabel(playbackMedia.paused ? 'Playback paused' : 'No timed text at this moment');
  }
}

function renderPlayback(result) {
  const host = $('playback-media');
  host.replaceChildren();
  playbackMedia = null;
  playbackWords = [];
  playbackSegments = [];
  activeHighlight = null;
  activeSegmentHighlight = null;
  activeWordHighlight = null;
  if (playbackFrame) cancelAnimationFrame(playbackFrame);
  playbackFrame = 0;

  if (!result.media_url) {
    $('playback-panel').hidden = true;
    return;
  }

  const extension = String(result.source_file || '').split('.').pop().toLowerCase();
  const videoExtensions = new Set(['mp4', 'mkv', 'mov', 'webm', 'avi', 'mpeg', 'mpg']);
  const media = document.createElement(videoExtensions.has(extension) ? 'video' : 'audio');
  media.className = 'preview-player';
  media.controls = true;
  media.preload = 'metadata';
  media.setAttribute('playsinline', '');
  media.src = result.media_url;
  media.addEventListener('timeupdate', syncPlayback);
  media.addEventListener('seeked', syncPlayback);
  media.addEventListener('loadedmetadata', syncPlayback);
  media.addEventListener('play', startPlaybackSync);
  media.addEventListener('pause', stopPlaybackSync);
  media.addEventListener('ended', stopPlaybackSync);
  host.appendChild(media);
  playbackMedia = media;
  $('playback-panel').hidden = false;

  const hasWordTimes = (result.segments || []).some(segment =>
    Array.isArray(segment.words) && segment.words.some(word =>
      word.start !== undefined && word.start !== null && word.end !== undefined && word.end !== null &&
      Number.isFinite(Number(word.start)) && Number.isFinite(Number(word.end))
    )
  );
  $('sync-status').textContent = result.task === 'translate' ? 'SEGMENT-LEVEL SYNC · ENGLISH' : (hasWordTimes ? 'WORD-LEVEL SYNC' : 'LINE-LEVEL SYNC');
  setNowPlayingLabel('Press play to follow the transcript');
  $('playback-time').textContent = '00:00.00';
}

function renderResult(result) {
  $('result-panel').hidden = false;
  $('result-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  const mins = Math.floor((result.duration || 0) / 60);
  const secs = Math.floor((result.duration || 0) % 60);
  const modelLabel = result.fallback_used && result.requested_model && result.requested_model !== result.model ? `${safeText(result.requested_model)} → ${safeText(result.model)} (fallback)` : safeText(result.model);
  $('result-meta').textContent = `${result.task === 'translate' ? 'TRANSLATED TO ENGLISH' : 'TRANSCRIBED'} · SOURCE ${safeText(result.source_language || result.language).toUpperCase()}  ·  ${mins}m ${secs}s  ·  ${modelLabel}  ·  ${safeText(result.device).toUpperCase()}`;
  $('result-panel').querySelector('h2').textContent = result.task === 'translate' ? 'English translation' : 'Your transcript';
  const warnings = result.warnings || [];
  $('warning-list').hidden = !warnings.length;
  $('warning-list').replaceChildren(...warnings.map(warning => {
    const div = document.createElement('div'); div.className = 'warning-item'; div.textContent = warning; return div;
  }));
  const links = result.files || {};
  const makeExportLink = ([type, href]) => {
    const anchor = document.createElement('a');
    anchor.href = href;
    anchor.textContent = `↓ ${type.toUpperCase()}`;
    anchor.download = '';
    anchor.title = ({
      lrc: 'Line-synced lyrics',
      elrc: 'Enhanced LRC with word timestamps when aligned',
      ttml: 'Timed Text Markup Language with timed word spans when aligned',
    })[type] || `Download ${type.toUpperCase()}`;
    return anchor;
  };
  const lyricTypes = new Set(['lrc', 'elrc', 'ttml']);
  $('export-links').replaceChildren(...Object.entries(links).filter(([type]) => !lyricTypes.has(type)).map(makeExportLink));
  $('lyric-export-links').replaceChildren(...Object.entries(links).filter(([type]) => lyricTypes.has(type)).map(makeExportLink));

  renderPlayback(result);
  const list = $('transcript-list');
  list.replaceChildren();
  playbackWords = [];
  playbackSegments = [];
  latestTranscript = (result.segments || []).map(segment => segment.text || '').join('\n');

  for (const segment of (result.segments || [])) {
    const start = Number(segment.start || 0);
    const end = Number(segment.end ?? start);
    const row = document.createElement('div');
    row.className = 'segment';
    row.dataset.start = String(start);
    row.dataset.end = String(end);

    const time = document.createElement('button');
    time.type = 'button';
    time.className = 'segment-time';
    time.textContent = `${formatClock(start)} — ${formatClock(end)}`;
    time.title = 'Play from this line';
    time.addEventListener('click', () => seekPlayback(start));

    const body = document.createElement('div');
    body.className = 'segment-body';
    const speakerId = segment.speaker || segment.speaker_id;
    if (speakerId) {
      const speaker = document.createElement('span');
      speaker.className = 'segment-speaker';
      speaker.textContent = speakerId;
      body.appendChild(speaker);
    }

    const text = document.createElement('div');
    text.className = 'segment-text';
    const alignedWords = [];
    if (Array.isArray(segment.words) && segment.words.length) {
      for (const word of segment.words) {
        const wordLabel = String(word.word || word.text || '');
        if (!wordLabel) continue;
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'word-chip';
        chip.textContent = wordLabel;
        const wordStart = Number(word.start);
        const wordEnd = Number(word.end);
        const hasStart = word.start !== undefined && word.start !== null && Number.isFinite(wordStart);
        const hasEnd = word.end !== undefined && word.end !== null && Number.isFinite(wordEnd);
        if (hasStart) {
          chip.title = hasEnd ? `${formatClock(wordStart)} – ${formatClock(wordEnd)} · click to play` : `${formatClock(wordStart)} · click to play`;
          chip.addEventListener('click', () => seekPlayback(wordStart));
          alignedWords.push({ start: wordStart, end: hasEnd ? wordEnd : null, label: wordLabel, node: chip });
        } else {
          chip.disabled = true;
          chip.title = 'No word-level timestamp available';
        }
        text.appendChild(chip);
      }
    }
    if (!text.childNodes.length) {
      const plain = document.createElement('button');
      plain.type = 'button';
      plain.className = 'segment-plain';
      plain.textContent = segment.text || '';
      plain.addEventListener('click', () => seekPlayback(start));
      text.appendChild(plain);
    }
    body.appendChild(text);
    row.append(time, body);
    list.appendChild(row);
    playbackSegments.push({
      start,
      end,
      label: String(segment.text || ''),
      speaker: speakerId ? String(speakerId) : '',
      node: row,
      words: alignedWords,
    });
  }
  if (!result.segments?.length) list.textContent = 'No speech segments were detected.';
  syncPlayback();
}

$('copy-transcript').addEventListener('click', async () => {
  if (!latestTranscript) return;
  try {
    await navigator.clipboard.writeText(latestTranscript);
    $('copy-transcript').textContent = '✓ Copied';
    setTimeout(() => $('copy-transcript').textContent = '▢ Copy text', 1600);
  } catch { $('copy-transcript').textContent = 'Copy unavailable'; }
});

$('model').addEventListener('change', refreshModelCacheStatus);

$('download-model').addEventListener('click', async () => {
  const button = $('download-model');
  const model = $('model').value;
  button.disabled = true;
  $('transcribe').disabled = true;
  button.textContent = 'Checking local cache…';
  $('error-message').hidden = true;
  showProgress(`Checking ${model}`);
  try {
    const form = new FormData(); form.append('model', model);
    activeJobKind = 'model';
    const response = await fetch('/api/models/download', { method: 'POST', body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Unable to start model download.');

    if (data.already_cached || (data.status === 'completed' && !data.job_id)) {
      $('progress-percent').textContent = '100%';
      $('progress-bar').style.width = '100%';
      $('progress-state').textContent = 'COMPLETED';
      $('progress-title').textContent = 'Model already downloaded';
      $('progress-message').textContent = data.message || `${model} is already present in the local cache.`;
      $('abort-job').hidden = true;
      $('processing-spinner').style.display = 'none';
      button.textContent = '✓ Already downloaded';
      button.disabled = true;
      $('transcribe').disabled = !selectedFile;
      activeJobKind = 'transcription';
      await refreshModelCacheStatus();
      return;
    }

    activeJob = data.job_id;
    showProgress(`Downloading ${model}`);
    $('abort-job').hidden = false;
    button.textContent = 'Downloading…';
    waitForJob(activeJob);
  } catch (error) {
    $('error-message').hidden = false;
    $('error-message').textContent = error.message;
    $('progress-title').textContent = 'Model unavailable';
    $('progress-state').textContent = 'FAILED';
    $('progress-message').textContent = 'No download was started.';
    button.disabled = false;
    button.textContent = '↓ Download model';
    $('transcribe').disabled = !selectedFile;
    activeJobKind = 'transcription';
    refreshModelCacheStatus();
  }
});

checkHealth();
refreshModelCacheStatus();
setInterval(checkHealth, 30000);
