const toggleBtn = document.getElementById('toggleBtn');
const statusPill = document.getElementById('statusPill');
const statusText = document.getElementById('statusText');
const chatLog = document.getElementById('chatLog');

const audioQueue = [];
let isPlayingAudio = false;

let mediaRecorder;
let socket;
let mediaStream;
let sessionActive = false;

let currentUserBubble = null;
let currentAssistantBubble = null;
let finalTranscript = '';
let currentLlmResponse = '';
let activeStreamId = -1;

function setStatus(state, label) {
  statusPill.className = 'status-pill ' + state;
  statusText.textContent = label;
}

function addBubble(role) {
  const bubble = document.createElement('div');
  bubble.className = 'bubble ' + role;

  const label = document.createElement('span');
  label.className = 'bubble-label';
  label.textContent = role === 'user' ? 'You' : 'Assistant';

  const text = document.createElement('span');
  text.className = 'bubble-text';

  bubble.appendChild(label);
  bubble.appendChild(text);
  chatLog.appendChild(bubble);
  chatLog.scrollTop = chatLog.scrollHeight;
  return bubble;
}

function updateBubbleText(bubble, text) {
  bubble.querySelector('.bubble-text').textContent = text;
  chatLog.scrollTop = chatLog.scrollHeight;
}

function queueAudio(blob) {
  audioQueue.push(blob);
  playNextInQueue();
}

function playNextInQueue() {
  if (isPlayingAudio || audioQueue.length === 0) return;
  isPlayingAudio = true;
  const blob = audioQueue.shift();
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  audio.onended = () => {
    URL.revokeObjectURL(url);
    isPlayingAudio = false;
    playNextInQueue();
  };
  audio.play();
}

function stripMarkdown(text) {
  return text
    .replace(/^#{1,6}\s?/gm, '')
    .replace(/\*\*/g, '')
    .replace(/\*/g, '')
    .replace(/^-\s+/gm, '• ')
    .trim();
}

async function startSession() {
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });

    socket = new WebSocket(`ws://${window.location.host}/ws`);

    socket.onopen = () => {
      setStatus('listening', 'Listening…');

      mediaRecorder = new MediaRecorder(mediaStream, { mimeType: 'audio/webm;codecs=opus' });
      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0 && socket.readyState === WebSocket.OPEN) {
          socket.send(event.data);
        }
      };
      mediaRecorder.start(250);
    };

    socket.onmessage = (event) => {
      if (event.data instanceof Blob) {
        queueAudio(event.data);
        return;
      }

      const data = JSON.parse(event.data);

      if (data.status === 'thinking') setStatus('thinking', 'Thinking…');
      if (data.status === 'speaking') setStatus('speaking', 'Speaking…');
      if (data.status === 'listening') setStatus('listening', 'Listening…');

      if (data.transcript) {
        if (!currentUserBubble) {
          currentUserBubble = addBubble('user');
          finalTranscript = '';
        }
        if (data.is_final) {
          finalTranscript += data.transcript + ' ';
          updateBubbleText(currentUserBubble, finalTranscript);
        } else {
          updateBubbleText(currentUserBubble, finalTranscript + data.transcript);
        }
      }

      if (data.llm_chunk) {
        if (activeStreamId !== -1 && data.stream_id < activeStreamId) return;
        activeStreamId = data.stream_id;

        if (!currentAssistantBubble) {
          currentAssistantBubble = addBubble('assistant');
          currentLlmResponse = '';
        }
        currentLlmResponse += data.llm_chunk;
        updateBubbleText(currentAssistantBubble, stripMarkdown(currentLlmResponse));
      }

      if (data.llm_done) {
        // Finalize this turn's bubbles, ready for the next one
        currentUserBubble = null;
        currentAssistantBubble = null;
      }
    };

    socket.onerror = (err) => {
      setStatus('idle', 'Connection error');
      console.error(err);
    };

    sessionActive = true;
    toggleBtn.textContent = 'End Session';
    toggleBtn.classList.add('active');

  } catch (err) {
    setStatus('idle', 'Mic access denied');
    console.error(err);
  }
}

function endSession() {
  if (mediaRecorder) mediaRecorder.stop();
  if (mediaStream) mediaStream.getTracks().forEach(track => track.stop());
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: 'end_session' }));
    socket.close();
  }

  sessionActive = false;
  toggleBtn.textContent = 'Start Session';
  toggleBtn.classList.remove('active');
  setStatus('idle', 'Idle');
}

toggleBtn.onclick = () => {
  if (sessionActive) {
    endSession();
  } else {
    startSession();
  }
};