"use strict";

document.documentElement.classList.add("js");

for (const form of document.querySelectorAll("[data-busy-form]")) {
  let pressed, original;
  form.addEventListener("submit", (event) => {
    if (pressed) {
      event.preventDefault();
      return;
    }
    if (!event.submitter?.dataset.busyLabel) return;
    pressed = event.submitter;
    original = pressed.textContent;
    form.setAttribute("aria-busy", "true");
    pressed.setAttribute("aria-disabled", "true");
    pressed.textContent = pressed.dataset.busyLabel;
  });
  window.addEventListener("pageshow", () => {
    if (!pressed) return;
    pressed.textContent = original;
    pressed.removeAttribute("aria-disabled");
    form.removeAttribute("aria-busy");
    pressed = null;
  });
}

document.addEventListener("htmx:afterSettle", (event) => {
  if (event.target.id === "email-preview") event.target.classList.add("preview-refreshed");
});

const upload = document.querySelector("[data-upload]");
if (upload) {
  const drop = upload.querySelector("[data-drop]");
  const input = upload.querySelector("input[type=file]");
  const label = upload.querySelector("[data-filename]");
  const show = () => { label.textContent = input.files[0]?.name ?? ""; };
  input.addEventListener("change", show);
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    drop.classList.add("dragging");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragging"));
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove("dragging");
    if (!event.dataTransfer.files.length) return;
    const files = new DataTransfer();
    files.items.add(event.dataTransfer.files[0]);
    input.files = files.files;
    show();
  });
}

const waiting = document.querySelector("[data-job-status]");
if (waiting) {
  const check = async () => {
    try {
      const response = await fetch(waiting.dataset.jobStatus, { cache: "no-store" });
      if (response.ok && !response.redirected) {
        const state = await response.json();
        if (state.key !== "queued" && state.key !== "parsing") {
          location.reload();
          return;
        }
      }
    } catch {
      // Manual refresh remains available.
    }
    setTimeout(check, 2500);
  };
  setTimeout(check, 1400);
}

const tabs = document.querySelector("[data-tabs]");
if (tabs) {
  const grid = document.querySelector("[data-import-grid]");
  tabs.addEventListener("click", (event) => {
    const target = event.target.closest("[data-tab]");
    if (!target) return;
    grid.dataset.active = target.dataset.tab;
    for (const button of tabs.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button === target));
    }
  });
}

const importSelection = document.querySelector("#candidate-actions[data-selection-key]");
if (importSelection) {
  const filtered = importSelection.querySelector("[data-select-filtered]");
  const page = importSelection.querySelector("[data-select-all]");
  const count = importSelection.querySelector("[data-selection-count]");
  const accept = importSelection.querySelector("[data-accept-selection]");
  const boxes = [...importSelection.elements].filter((input) => input.name === "candidate" && input.type === "checkbox");
  const pageIds = new Set(boxes.map((input) => input.value));
  const storageKey = "import-selection:" + importSelection.dataset.selectionKey;
  const selected = new Set();
  const excluded = new Set();
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    for (const [stored, collection] of [[saved?.selected, selected], [saved?.excluded, excluded]]) {
      if (Array.isArray(stored)) {
        for (const id of stored) if (/^[0-9]{1,18}$/.test(id)) collection.add(id);
      }
    }
    if (saved) filtered.checked = saved.filtered === true;
  } catch {
    // The current page and the server-side filtered scope still work.
  }

  const renderSelection = () => {
    const acrossPages = filtered.checked;
    const total = Number(importSelection.dataset.pendingCount);
    for (const input of boxes) {
      input.checked = acrossPages ? !excluded.has(input.value) : selected.has(input.value);
    }
    const onPage = boxes.filter((input) => input.checked).length;
    page.disabled = boxes.length === 0;
    page.checked = boxes.length > 0 && onPage === boxes.length;
    page.indeterminate = onPage > 0 && onPage < boxes.length;
    if (acrossPages && excluded.size) {
      count.textContent = "已勾选 " + Math.max(0, total - excluded.size) + " 项，已排除 " + excluded.size + " 项";
    } else {
      count.textContent = acrossPages ? "已选中全部 " + total + " 项" : (selected.size ? "已勾选 " + selected.size + " 项" : "");
    }
    accept.textContent = acrossPages && !excluded.size ? "采纳全部选中项" : "采纳选中";
    for (const control of importSelection.querySelectorAll("[data-manual-selection]")) {
      control.disabled = acrossPages;
    }
  };
  const saveSelection = () => {
    try {
      if (selected.size || filtered.checked) {
        sessionStorage.setItem(storageKey, JSON.stringify({
          selected: [...selected], excluded: [...excluded], filtered: filtered.checked,
        }));
      } else {
        sessionStorage.removeItem(storageKey);
      }
    } catch {
      // Selection can still be submitted for the open page.
    }
  };
  filtered.addEventListener("change", () => {
    excluded.clear();
    renderSelection();
    saveSelection();
  });
  const changeChoice = (input, checked) => {
    const collection = filtered.checked ? excluded : selected;
    const add = filtered.checked ? !checked : checked;
    if (add) collection.add(input.value);
    else collection.delete(input.value);
  };
  page.addEventListener("change", () => {
    const checked = page.checked;
    for (const input of boxes) {
      if (!input.closest("details") || input.closest("details").open || !checked) {
        changeChoice(input, checked);
      }
    }
    renderSelection();
    saveSelection();
  });
  for (const input of boxes) {
    input.addEventListener("change", () => {
      changeChoice(input, input.checked);
      renderSelection();
      saveSelection();
    });
  }
  importSelection.addEventListener("submit", () => {
    if (filtered.checked) {
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = "excluded_candidates";
      input.value = [...excluded].join(",");
      importSelection.append(input);
    } else {
      for (const id of selected) {
        if (pageIds.has(id)) continue;
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "candidate";
        input.value = id;
        importSelection.append(input);
      }
    }
    try {
      sessionStorage.removeItem(storageKey);
    } catch {
      // Submitted choices already belong to this request.
    }
  });
  renderSelection();
}

if (document.querySelector("[data-library]")) {
  const key = "library-scroll:" + location.pathname + location.search;
  try {
    const saved = sessionStorage.getItem(key);
    if (saved !== null) {
      requestAnimationFrame(() => window.scrollTo(0, Number(saved)));
      sessionStorage.removeItem(key);
    }
    for (const detail of document.querySelectorAll("[data-library-detail]")) {
      detail.addEventListener("click", () => sessionStorage.setItem(key, String(window.scrollY)));
    }
  } catch {
    // The back link preserves filters when storage is unavailable.
  }
}

const reviewForm = document.querySelector("[data-review-form]");
if (reviewForm) {
  let submitting = false;
  reviewForm.addEventListener("submit", (event) => {
    if (submitting) {
      event.preventDefault();
      return;
    }
    submitting = true;
    reviewForm.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", () => {
    submitting = false;
    reviewForm.removeAttribute("aria-busy");
  });
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || event.isComposing ||
        event.target.closest("input,textarea,select,button,[contenteditable=true]")) return;
    if (!/^[1-4]$/.test(event.key)) return;
    const rating = reviewForm.querySelector('[data-shortcut="' + event.key + '"]');
    if (rating) {
      event.preventDefault();
      rating.click();
    }
  });
}

const synth = window.speechSynthesis;
const englishVoices = () => synth ? synth.getVoices().filter((voice) => /^en\b/i.test(voice.lang)) : [];
const preferred = (voices) => voices.find((voice) => /^en-US$/i.test(voice.lang)) || voices[0];
const announceVoice = (button, voice) => {
  let status = button.parentNode.querySelector("[data-inline-voice]");
  if (!status) {
    status = document.createElement("small");
    status.dataset.inlineVoice = "1";
    status.setAttribute("role", "status");
    button.after(status);
  }
  status.textContent = voice ? "语音 " + voice.name + " · " + voice.lang : "本设备未列出英语语音。";
};
for (const button of document.querySelectorAll("[data-speak]")) {
  button.addEventListener("click", () => {
    const voice = preferred(englishVoices());
    announceVoice(button, voice);
    if (!synth || !voice) return;
    synth.cancel();
    const utterance = new SpeechSynthesisUtterance(button.dataset.speak);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    synth.speak(utterance);
  });
}

const player = document.querySelector("[data-player]");
if (player) {
  const clips = [...player.querySelectorAll("[data-clip]")];
  const play = player.querySelector("[data-play]");
  const progress = player.querySelector("[data-voice]");
  const choices = player.querySelector("[data-voice-select]");
  const mode = player.querySelector("[data-mode]");
  let index = 0, playing = false, generation = 0, timer;
  if (clips.length) {
    const load = () => {
      const old = choices.value;
      const voices = englishVoices();
      choices.replaceChildren(...voices.map((voice) => new Option(voice.name + " · " + voice.lang, voice.voiceURI)));
      const voice = voices.find((option) => option.voiceURI === old) || preferred(voices);
      if (voice) choices.value = voice.voiceURI;
      progress.textContent = voice
        ? (/^en-US$/i.test(voice.lang) ? "美式英语语音 · " : "当前可用英语语音 · ") + voice.name
        : "本设备未列出英语语音。请检查系统语音设置。";
      play.disabled = !voice;
    };
    const stop = () => {
      generation += 1;
      playing = false;
      clearTimeout(timer);
      synth?.cancel();
      play.textContent = "播放";
    };
    const move = (target) => {
      index = Math.max(0, Math.min(clips.length - 1, target));
      clips.forEach((clip, number) => { clip.hidden = number !== index; });
      player.querySelector("[data-prev]").disabled = index === 0;
      player.querySelector("[data-next]").disabled = index === clips.length - 1;
    };
    const run = () => {
      const token = generation;
      const voices = englishVoices();
      const voice = voices.find((option) => option.voiceURI === choices.value) || preferred(voices);
      if (!voice) { stop(); return; }
      const speak = (text, selected, onEnd) => {
        if (!playing || token !== generation) return;
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.voice = selected;
        utterance.lang = selected.lang;
        utterance.onend = () => { if (playing && token === generation) onEnd(); };
        utterance.onerror = () => {
          if (token !== generation) return;
          stop();
          progress.textContent = "播放失败，请重试或切换语音。";
        };
        synth.speak(utterance);
      };
      const speakEnglish = () => speak(clips[index].querySelector("[data-en]").textContent.trim(), voice, () => {
        if (index + 1 >= clips.length) stop();
        else {
          move(index + 1);
          timer = setTimeout(run, 650);
        }
      });
      const chinese = clips[index].querySelector("[data-zh]").textContent.trim();
      const chineseVoice = synth.getVoices().find((option) => /^zh\b/i.test(option.lang));
      if (mode.value === "bilingual" && chinese && chineseVoice) {
        speak(chinese, chineseVoice, () => { timer = setTimeout(speakEnglish, 850); });
      } else {
        if (mode.value === "bilingual" && chinese) progress.textContent = "设备没有中文语音，当前播放 " + voice.lang + "。";
        speakEnglish();
      }
    };
    play.addEventListener("click", () => {
      if (playing && synth.speaking) {
        if (synth.paused) { synth.resume(); play.textContent = "暂停"; }
        else { synth.pause(); play.textContent = "继续"; }
      } else if (playing) {
        stop();
      } else {
        playing = true;
        play.textContent = "暂停";
        run();
      }
    });
    player.querySelector("[data-prev]").onclick = () => { stop(); move(index - 1); };
    player.querySelector("[data-next]").onclick = () => { stop(); move(index + 1); };
    for (const select of [choices, mode]) select.addEventListener("change", stop);
    window.addEventListener("pagehide", stop);
    synth?.addEventListener("voiceschanged", load);
    move(0);
    load();
  }
}
