(() => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!window.isSecureContext || !Recognition) return;

  const failures = {
    "not-allowed": "Браузер не разрешил доступ к микрофону. Проверьте разрешения сайта или введите текст.",
    "service-not-allowed": "Браузер не разрешил распознавание речи. Можно ввести текст с клавиатуры.",
    "audio-capture": "Микрофон недоступен. Проверьте подключение или введите текст.",
    "no-speech": "Речь не распознана. Повторите или введите текст.",
    network: "Сервис распознавания браузера недоступен. Можно ввести текст с клавиатуры.",
    "language-not-supported": "Браузер не поддерживает распознавание русского языка."
  };
  let active;

  for (const field of document.querySelectorAll(
    ".advisor-search textarea[name=q], .consult-reply input[name=reply]"
  )) {
    const form = field.form;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "voice-input";
    button.textContent = "🎙 Диктовать";
    button.setAttribute("aria-pressed", "false");
    button.title = "Речь распознаёт браузер. Звук может обрабатываться его сервисом.";
    const status = document.createElement("span");
    status.className = "voice-status";
    status.setAttribute("role", "status");
    form.append(button, status);

    button.addEventListener("click", () => {
      if (active) {
        if (active.button === button) active.stop();
        else status.textContent = "Сначала остановите текущую диктовку.";
        return;
      }

      const recognition = new Recognition();
      recognition.lang = "ru-RU";
      recognition.continuous = true;
      recognition.interimResults = false;
      let received = false;
      let timer;
      let stream;
      let stopping = false;
      const session = { button, stop };
      active = session;
      button.textContent = "Остановить";
      button.setAttribute("aria-pressed", "true");
      status.textContent = "Подключаю микрофон…";

      function finish(message) {
        if (active !== session) return;
        active = undefined;
        clearTimeout(timer);
        stream?.getTracks().forEach(track => track.stop());
        button.disabled = false;
        button.textContent = "🎙 Диктовать";
        button.setAttribute("aria-pressed", "false");
        status.textContent = message;
      }

      function stop() {
        if (stopping) return;
        stopping = true;
        clearTimeout(timer);
        button.disabled = true;
        status.textContent = "Завершаю диктовку…";
        try {
          timer = setTimeout(() => {
            try {
              recognition.abort();
            } finally {
              finish(received ? "Текст можно поправить и отправить." : failures["no-speech"]);
            }
          }, 8000);
          recognition.stop();
        } catch {
          finish(received ? "Текст можно поправить и отправить." : failures["no-speech"]);
        }
      }

      recognition.onstart = () => {
        if (active !== session || stopping) return;
        status.textContent = "Слушаю. Речь распознаёт браузер.";
        timer = setTimeout(stop, 60000);
      };
      recognition.onresult = (event) => {
        if (active !== session) return;
        const phrases = Array.from(event.results).slice(event.resultIndex)
          .filter(result => result.isFinal).map(result => result[0].transcript.trim()).filter(Boolean);
        if (!phrases.length) return;
        const text = [field.value.trimEnd(), ...phrases].filter(Boolean).join(" ");
        field.value = text.slice(0, field.maxLength > 0 ? field.maxLength : text.length);
        field.dispatchEvent(new Event("input", { bubbles: true }));
        received = true;
      };
      recognition.onerror = (event) => {
        finish(failures[event.error] || "Диктовка прервалась. Повторите или введите текст.");
      };
      recognition.onend = () => {
        finish(received ? "Текст можно поправить и отправить." : failures["no-speech"]);
      };
      async function start() {
        try {
          if (typeof Recognition.available === "function" && navigator.mediaDevices?.getUserMedia) {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            if (active !== session) {
              stream.getTracks().forEach(track => track.stop());
              return;
            }
            recognition.start(stream.getAudioTracks()[0]);
          } else {
            recognition.start();
          }
        } catch (error) {
          const message = error.name === "NotAllowedError" ? failures["not-allowed"] :
            error.name === "NotFoundError" ? failures["audio-capture"] :
            "Не удалось включить микрофон. Попробуйте ещё раз или введите текст.";
          finish(message);
        }
      }
      start();
    });

    form.addEventListener("submit", event => {
      if (active?.button !== button) return;
      event.preventDefault();
      active.stop();
    });
  }
})();
