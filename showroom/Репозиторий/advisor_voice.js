(() => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const canRecord = document.currentScript.dataset.transcribe === "1" &&
    window.MediaRecorder && navigator.mediaDevices?.getUserMedia;
  if (!window.isSecureContext || (!Recognition && !canRecord)) return;

  const noSpeech = "Речь не распознана. Повторите или введите текст.";
  const failed = "Не удалось распознать запись. Попробуйте ещё раз или введите текст.";
  const denied = "Браузер не разрешил доступ к микрофону. Проверьте разрешения сайта или введите текст.";
  const formats = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];
  let active;

  function dictate(field, button, status) {
    const recognition = Recognition ? new Recognition() : null;
    let stream;
    let recorder;
    let releaseRecording;
    let fallback = !recognition;
    let stopping = false;
    let processing = false;
    let timer;
    const phrases = [];
    const session = { button, stop };
    active = session;
    button.textContent = "Остановить";
    button.setAttribute("aria-pressed", "true");
    status.textContent = "Подключаю микрофон…";

    function finish(text, message = noSpeech) {
      if (active !== session) return;
      active = undefined;
      clearTimeout(timer);
      stream?.getTracks().forEach(track => track.stop());
      button.disabled = false;
      button.textContent = "🎙 Диктовать";
      button.setAttribute("aria-pressed", "false");
      if (text) {
        const value = [field.value.trimEnd(), text].filter(Boolean).join(" ");
        field.value = value.slice(0, field.maxLength > 0 ? field.maxLength : value.length);
        field.dispatchEvent(new Event("input", { bubbles: true }));
      }
      status.textContent = text ? "Текст можно поправить и отправить." : message;
    }

    async function transcribe() {
      if (processing || active !== session) return;
      processing = true;
      status.textContent = "Распознаю запись на сервере…";
      try {
        if (recorder.state !== "inactive") recorder.stop();
        const audio = await releaseRecording;
        stream.getTracks().forEach(track => track.stop());
        if (!audio.size) return finish("", noSpeech);
        const response = await fetch("/assist/transcribe", {
          method: "POST",
          headers: { "Content-Type": audio.type, "X-Advisor-Dictation": "1" },
          body: audio,
          signal: AbortSignal.timeout(53000)
        });
        const result = await response.json();
        finish(response.ok ? result.text : "", result.error || noSpeech);
      } catch {
        finish("", failed);
      }
    }

    function useServer() {
      if (!recorder) return false;
      fallback = true;
      if (stopping) void transcribe();
      else status.textContent = "Слушаю. При остановке запись распознает сервер.";
      return true;
    }

    function stop() {
      if (stopping) return;
      stopping = true;
      clearTimeout(timer);
      button.disabled = true;
      status.textContent = "Завершаю диктовку…";
      if (fallback) {
        if (recorder) void transcribe();
        else finish("", noSpeech);
        return;
      }
      try {
        timer = setTimeout(() => {
          const text = phrases.join(" ");
          if (text || !useServer()) finish(text);
          recognition.abort();
        }, 3500);
        recognition.stop();
      } catch {
        if (!useServer()) finish(phrases.join(" "));
      }
    }

    if (recognition) {
      recognition.lang = "ru-RU";
      recognition.continuous = true;
      recognition.interimResults = false;
      recognition.onstart = () => {
        if (active === session && !fallback && !stopping) status.textContent = "Слушаю. Речь распознаёт браузер.";
      };
      recognition.onresult = event => {
        if (active !== session || fallback) return;
        for (const result of Array.from(event.results).slice(event.resultIndex)) {
          if (result.isFinal && result[0].transcript.trim()) phrases.push(result[0].transcript.trim());
        }
      };
      recognition.onerror = event => {
        if (active !== session || fallback) return;
        if (["network", "service-not-allowed", "audio-capture", "no-speech"].includes(event.error) && useServer()) return;
        finish(phrases.join(" "), event.error === "not-allowed" ? denied : failed);
      };
      recognition.onend = () => {
        if (active !== session || fallback) return;
        const text = phrases.join(" ");
        if (text || !useServer()) finish(text);
      };
    }

    async function start() {
      try {
        const trackInput = typeof Recognition?.available === "function" && navigator.mediaDevices?.getUserMedia;
        const mimeType = canRecord && formats.find(format => MediaRecorder.isTypeSupported(format));
        if (mimeType || trackInput) {
          stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          if (active !== session) {
            stream.getTracks().forEach(track => track.stop());
            return;
          }
        }
        if (mimeType) {
          recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32000 });
          const chunks = [];
          releaseRecording = new Promise(resolve => {
            recorder.addEventListener("dataavailable", event => {
              if (event.data.size) chunks.push(event.data);
            });
            recorder.addEventListener("stop", () => resolve(new Blob(chunks, { type: recorder.mimeType })), { once: true });
            recorder.addEventListener("error", () => resolve(new Blob()), { once: true });
          });
          try {
            recorder.start();
          } catch (error) {
            recorder = undefined;
            throw error;
          }
        }
        timer = setTimeout(stop, 30000);
        if (fallback) {
          if (!useServer()) finish("", failed);
        } else if (trackInput) recognition.start(stream.getAudioTracks()[0]);
        else recognition.start();
      } catch (error) {
        if (error.name === "NotAllowedError") finish("", denied);
        else if (!useServer()) finish("", failed);
      }
    }
    void start();
  }

  for (const field of document.querySelectorAll(".advisor-search textarea[name=q], .consult-reply input[name=reply]")) {
    const form = field.form;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "voice-input";
    button.textContent = "🎙 Диктовать";
    button.setAttribute("aria-pressed", "false");
    button.title = canRecord
      ? "Речь распознаёт браузер. При сбое запись распознает сервер стенда."
      : "Речь распознаёт браузер. Звук может обрабатываться его сервисом.";
    const status = document.createElement("span");
    status.className = "voice-status";
    status.setAttribute("role", "status");
    form.append(button, status);
    button.addEventListener("click", () => {
      if (!active) dictate(field, button, status);
      else if (active.button === button) active.stop();
      else status.textContent = "Сначала остановите текущую диктовку.";
    });
    form.addEventListener("submit", event => {
      if (active?.button !== button) return;
      event.preventDefault();
      active.stop();
    });
  }
})();
