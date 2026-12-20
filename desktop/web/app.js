"use strict";

const form = document.querySelector("#converter");
const pack = document.querySelector("#pack");
const file = document.querySelector("#file");
const voice = document.querySelector("#voice");
const channel = document.querySelector("#channel");
const microphone = document.querySelector("#microphone");
const gate = document.querySelector("#gate");
const record = document.querySelector("#record");
const preview = document.querySelector("#recording");
const convert = document.querySelector("#convert");
const status = document.querySelector("#status");
const results = document.querySelector("#results");
const track = document.querySelector("#track");

let recorder, recorded, recordingURL, stopTimer;
let busy = false;
let configured = false;
let gateAvailable = false;
let maxSeconds = 60;
const canRecord = !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
const resultURLs = [];

function announce(message, error = false) {
  status.classList.toggle("error", error);
  status.textContent = message;
}

function refresh() {
  const active = !!recorder;
  const ready = voice.options.length > 0;
  convert.disabled = busy || !ready || active || !(file.files[0] || recorded);
  record.disabled = busy || !ready || !canRecord;
  pack.disabled = !configured || busy || active;
  file.disabled = busy || active;
  microphone.disabled = busy || active;
  voice.disabled = busy || !ready;
  channel.disabled = busy;
  gate.disabled = busy || !gateAvailable;
}

function clearPreview() {
  recorded = undefined;
  preview.hidden = true;
  preview.removeAttribute("src");
  if (recordingURL) URL.revokeObjectURL(recordingURL);
  recordingURL = undefined;
}

file.addEventListener("change", () => {
  clearPreview();
  refresh();
});

pack.addEventListener("change", async () => {
  const selected = pack.files[0];
  if (!selected || busy) return;
  busy = true;
  refresh();
  announce("正在导入音色包…");
  try {
    const response = await fetch("/api/voice-packs", {
      method: "POST", headers: { "Content-Type": "application/zip" }, body: selected,
    });
    const imported = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof imported.detail === "string" ? imported.detail : "导入音色包失败。");
    if (![...voice.options].some(option => option.value === imported.id)) {
      voice.add(new Option(imported.name, imported.id));
    }
    voice.value = imported.id;
    announce(`已导入音色包「${imported.name}」。`);
  } catch (error) {
    announce(error.message, true);
  } finally {
    pack.value = "";
    busy = false;
    refresh();
  }
});

async function refreshMicrophones() {
  try {
    const current = microphone.value;
    const devices = await navigator.mediaDevices.enumerateDevices();
    microphone.replaceChildren(new Option("系统默认麦克风", ""));
    for (const device of devices) {
      if (device.kind === "audioinput" && device.deviceId && device.deviceId !== "default") {
        microphone.add(new Option(device.label || "麦克风 " + microphone.length, device.deviceId));
      }
    }
    if ([...microphone.options].some(option => option.value === current)) microphone.value = current;
  } catch {
    // The current system default remains available when enumeration is restricted.
  }
}

function stopRecording() {
  if (recorder?.state !== "recording") return;
  busy = true;
  recorder.stop();
  refresh();
}

record.addEventListener("click", async () => {
  if (recorder) {
    stopRecording();
    return;
  }
  busy = true;
  refresh();
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(microphone.value && { deviceId: { exact: microphone.value } }),
        echoCancellation: false, autoGainControl: false, noiseSuppression: false,
      },
    });
    void refreshMicrophones();
    const capture = new MediaRecorder(stream);
    const parts = [];
    capture.addEventListener("dataavailable", event => {
      if (event.data.size) parts.push(event.data);
    });
    capture.addEventListener("stop", () => {
      clearTimeout(stopTimer);
      for (const input of stream.getTracks()) input.stop();
      recorder = undefined;
      busy = false;
      recorded = new Blob(parts, { type: capture.mimeType });
      if (recorded.size) {
        recordingURL = URL.createObjectURL(recorded);
        preview.src = recordingURL;
        preview.hidden = false;
      } else {
        recorded = undefined;
      }
      record.textContent = "录制麦克风";
      announce(recorded ? "录音完成，可以开始变声。" : "未收到麦克风音频。", !recorded);
      refresh();
    }, { once: true });
    capture.start();
    recorder = capture;
    file.value = "";
    clearPreview();
    record.textContent = "停止录音";
    announce("正在录音…");
    stopTimer = setTimeout(stopRecording, (maxSeconds - 1) * 1000);
  } catch (error) {
    for (const input of stream?.getTracks() ?? []) input.stop();
    announce(`无法开始录音：${error.message}`, true);
  } finally {
    busy = false;
    refresh();
  }
});

if (canRecord) {
  document.querySelector("#microphone-field").hidden = false;
  navigator.mediaDevices.addEventListener("devicechange", refreshMicrophones);
  void refreshMicrophones();
}

function render(payload) {
  for (const url of resultURLs.splice(0)) URL.revokeObjectURL(url);
  results.replaceChildren();
  for (const [id, item] of Object.entries(payload.results)) {
    const fragment = track.content.cloneNode(true);
    fragment.querySelector("h2").textContent = item.title;
    if (item.seconds !== null) fragment.querySelector(".timing").textContent = `${item.seconds.toFixed(2)} 秒`;
    const bytes = Uint8Array.from(atob(item.wav), byte => byte.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
    fragment.querySelector("audio").src = url;
    const download = fragment.querySelector("a");
    download.href = url;
    download.download = `rekoe-${id}.wav`;
    results.append(fragment);
    resultURLs.push(url);
  }
  results.hidden = false;
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const source = file.files[0] ?? recorded;
  if (!source || !voice.value || busy) return;
  busy = true;
  refresh();
  results.hidden = true;
  announce("正在处理录音…");
  try {
    const query = new URLSearchParams({
      voice: voice.value, channel: channel.value, gate: gate.checked,
    });
    const response = await fetch(`/api/convert?${query}`, { method: "POST", body: source });
    const payload = await response.json();
    if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "请求失败。");
    render(payload);
    announce("处理完成。");
  } catch (error) {
    announce(error.message, true);
  } finally {
    busy = false;
    refresh();
  }
});

fetch("/api/options").then(async response => {
  if (!response.ok) throw new Error("无法读取服务设置。");
  const options = await response.json();
  for (const pack of options.voices) voice.add(new Option(pack.name, pack.id));
  gateAvailable = options.gate;
  configured = true;
  maxSeconds = options.max_seconds;
  announce(options.voices.length ? "选择音色后录音或上传音频。" : "请先导入 .voicepack.zip 音色包。");
  refresh();
}).catch(error => announce(error.message, true));
