package org.eien.rekoe;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.os.Process;
import java.io.File;
import java.io.FileOutputStream;
import org.json.JSONObject;
import org.json.JSONArray;
import java.util.concurrent.*;
import java.util.Collections;
import java.util.List;
import android.net.Uri;

public final class VoiceService extends Service {
    public final class LocalBinder extends Binder { VoiceService get() { return VoiceService.this; } }
    private final LocalBinder binder = new LocalBinder();
    private final ExecutorService coordinator = Executors.newSingleThreadExecutor();
    volatile boolean ready, running, busy, sharedReady;
    volatile boolean recordingEnabled;
    private String recordingError;
    volatile boolean modelBusy = true;
    volatile String voiceId = "", voiceName = "未添加音色";
    volatile List<ModelFiles.Voice> voices = Collections.emptyList();
    volatile String status = "正在准备模型…";
    volatile float inputLevel;
    volatile double averageMs, lastMs;
    volatile long startedAt, processedSamples, outputSamples;
    volatile int underruns;
    volatile String outputDevice = "系统默认设备";
    private volatile int outputDeviceType = AudioDeviceInfo.TYPE_UNKNOWN;
    volatile File lastRecording;
    private long engine;
    private File builtin;
    private volatile AudioRecord recorder;
    private volatile AudioTrack track;
    private PowerManager.WakeLock wakeLock;
    private final ArrayBlockingQueue<short[]> input = new ArrayBlockingQueue<>(15);
    private final ArrayBlockingQueue<short[]> output = new ArrayBlockingQueue<>(6);
    private volatile String failure;
    private volatile boolean cancelRequested;
    private long firstOutputAt;
    volatile boolean inputGateEnabled = true;

    @Override public IBinder onBind(Intent intent) { return binder; }
    @Override public void onCreate() {
        super.onCreate();
        inputGateEnabled = getSharedPreferences("input", MODE_PRIVATE).getBoolean("enabled", true);
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("voice", "实时变声", NotificationManager.IMPORTANCE_LOW));
        coordinator.execute(() -> {
            try {
                builtin = ModelFiles.prepare(this);
                sharedReady = true;
                voices = ModelFiles.voices(this, builtin);
                if (voices.isEmpty()) { clearVoice(); return; }
                String selected = getSharedPreferences("voices", MODE_PRIVATE).getString("selected", voices.get(0).id);
                try { activate(ModelFiles.find(voices, selected)); }
                catch (Exception error) {
                    status = "上次音色加载失败，请选择或重新导入音色";
                }
            }
            catch (Exception e) { status = "模型加载失败：" + e.getMessage(); }
            finally { modelBusy = false; }
        });
    }
    private void clearVoice() throws Exception {
        if (!getSharedPreferences("voices", MODE_PRIVATE).edit().remove("selected").commit())
            throw new java.io.IOException("无法保存音色选择");
        if (engine != 0) { NativeEngine.destroy(engine); engine = 0; }
        ready = false; voiceId = ""; voiceName = "未添加音色"; status = "等待导入音色包";
    }
    private void adopt(ModelFiles.Voice voice, long replacement) throws Exception {
        if (!getSharedPreferences("voices", MODE_PRIVATE).edit().putString("selected", voice.id).commit())
            throw new java.io.IOException("无法保存音色选择");
        long previous = engine;
        engine = replacement; voiceId = voice.id; voiceName = voice.name;
        if (previous != 0) NativeEngine.destroy(previous);
        status = "就绪"; ready = true;
    }
    private void activate(ModelFiles.Voice voice) throws Exception {
        long replacement = ModelFiles.load(this, builtin, voice);
        try { adopt(voice, replacement); }
        catch (Exception error) { NativeEngine.destroy(replacement); throw error; }
    }
    synchronized void selectVoice(String id) {
        if (busy || modelBusy || id.equals(voiceId)) return;
        ready = false; modelBusy = true; status = "正在切换音色…";
        coordinator.execute(() -> {
            try { activate(ModelFiles.find(voices, id)); }
            catch (Exception error) { status = "切换失败：" + error.getMessage(); ready = engine != 0; }
            finally { modelBusy = false; }
        });
    }
    synchronized void importVoice(Uri uri) {
        if (busy || modelBusy || !sharedReady) return;
        ready = false; modelBusy = true; status = "正在导入音色包…";
        coordinator.execute(() -> {
            long replacement = 0;
            try (java.io.InputStream source = getContentResolver().openInputStream(uri)) {
                if (source == null) throw new java.io.IOException("无法读取音色包");
                try (VoicePack pack = VoicePack.extract(source, ModelFiles.voicesRoot(this), ModelFiles.sharedSpec(this))) {
                    replacement = ModelFiles.loadChecked(builtin, pack.directory);
                    File installed = pack.commit(ModelFiles.voicesRoot(this));
                    adopt(new ModelFiles.Voice(pack.id, pack.name, installed), replacement);
                    replacement = 0;
                    voices = ModelFiles.voices(this, builtin);
                    status = "已导入 · " + voiceName;
                }
            } catch (Exception error) { status = "导入失败：" + error.getMessage(); ready = engine != 0; }
            finally { if (replacement != 0) NativeEngine.destroy(replacement); modelBusy = false; }
        });
    }
    synchronized void removeVoice(String id) {
        if (busy || modelBusy || id.isEmpty()) return;
        ready = false; modelBusy = true; status = "正在移除音色…";
        coordinator.execute(() -> {
            try {
                ModelFiles.Voice voice = ModelFiles.find(voices, id);
                if (id.equals(voiceId)) {
                    ModelFiles.Voice next = null;
                    for (ModelFiles.Voice candidate : voices) if (!candidate.id.equals(id)) { next = candidate; break; }
                    if (next == null) clearVoice(); else activate(next);
                }
                VoicePack.delete(voice.directory);
                voices = ModelFiles.voices(this, builtin);
                status = voices.isEmpty() ? "等待导入音色包" : "音色已移除";
            } catch (Exception error) { status = "移除失败：" + error.getMessage(); }
            finally { ready = engine != 0; modelBusy = false; }
        });
    }
    @Override public int onStartCommand(Intent intent, int flags, int id) {
        if (intent != null && "stop".equals(intent.getAction())) { stopVoice(); return START_NOT_STICKY; }
        if (intent != null && "start".equals(intent.getAction())) {
            Intent open = new Intent(this, MainActivity.class);
            PendingIntent content = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE);
            PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, VoiceService.class).setAction("stop"), PendingIntent.FLAG_IMMUTABLE);
            startForeground(1, new Notification.Builder(this, "voice").setSmallIcon(android.R.drawable.ic_btn_speak_now)
                    .setContentTitle(voiceName + " · 实时变声").setContentText("麦克风转换中").setContentIntent(content).setOngoing(true)
                    .addAction(new Notification.Action.Builder(null, "停止", stop).build()).build());
            startVoice();
        }
        return START_NOT_STICKY;
    }
    synchronized void setInputGateEnabled(boolean enabled) {
        if (busy) return;
        inputGateEnabled = enabled;
        getSharedPreferences("input", MODE_PRIVATE).edit().putBoolean("enabled", enabled).apply();
    }
    void setRecordingEnabled(boolean enabled) { recordingEnabled = enabled; }
    private synchronized void startVoice() {
        if (running || busy) return;
        if (!ready || modelBusy) { status = "音色尚未就绪"; stopForeground(STOP_FOREGROUND_REMOVE); return; }
        cancelRequested = false; busy = true; status = "正在启动麦克风…";
        coordinator.execute(this::runVoice);
    }
    void stopVoice() {
        cancelRequested = true;
        running = false;
        AudioRecord active = recorder;
        if (active != null) try { active.stop(); } catch (IllegalStateException ignored) { }
    }
    private void fail(String message) { failure = message; stopVoice(); }
    private void runVoice() {
        Thread capture = null, playback = null;
        final String recordingVoice = voiceId;
        final boolean gateEnabled = inputGateEnabled;
        VoiceRecording recording = new VoiceRecording(getFilesDir(), voiceId);
        failure = null; input.clear(); output.clear(); averageMs = lastMs = 0; processedSamples = outputSamples = 0;
        recordingError = null; underruns = 0; startedAt = SystemClock.elapsedRealtime();
        outputDevice = "系统默认设备"; outputDeviceType = AudioDeviceInfo.TYPE_UNKNOWN;
        firstOutputAt = 0;
        long calls = 0, totalNs = 0;
        try {
            NativeEngine.reset(engine);
            NativeEngine.inputGate(engine, gateEnabled ? ModelFiles.prepareInput(this).getAbsolutePath() : "");
            int minimum = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            if (minimum < 0) throw new IllegalStateException("手机不支持 16kHz 麦克风输入");
            recorder = new AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
                    .setAudioFormat(new AudioFormat.Builder().setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(Math.max(minimum, 2560 * 4)).build();
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("麦克风初始化失败");
            int size = AudioTrack.getMinBufferSize(16000, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
            if (size < 0) throw new IllegalStateException("播放设备不支持 16kHz 输出");
            track = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                    .setAudioFormat(new AudioFormat.Builder().setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(Math.max(size, 7680))
                    .setTransferMode(AudioTrack.MODE_STREAM).setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY).build();
            if (track.getState() != AudioTrack.STATE_INITIALIZED) throw new IllegalStateException("播放初始化失败");
            track.play();
            wakeLock = ((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "rekoe:voice");
            wakeLock.acquire(60 * 60 * 1000L);
            if (cancelRequested) return;
            running = true; status = "实时变声中";
            recorder.startRecording();
            capture = new Thread(() -> {
                Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
                try {
                    while (running) {
                        short[] chunk = new short[512]; int count = 0;
                        while (running && count < chunk.length) {
                            int n = recorder.read(chunk, count, chunk.length - count, AudioRecord.READ_BLOCKING);
                            if (n < 0) { if (running) fail("麦克风读取失败：" + n); break; }
                            if (n == 0) continue;
                            count += n;
                        }
                        if (count > 0) {
                            if (count < chunk.length) chunk = java.util.Arrays.copyOf(chunk, count);
                            double power = 0; for (short v : chunk) power += (double)v * v;
                            inputLevel = (float)Math.min(1, Math.sqrt(power / count) / 10000);
                            if (!input.offer(chunk)) { fail("手机处理速度不足，转换已停止"); break; }
                        }
                    }
                } catch (Exception e) { fail("采集失败：" + e.getMessage()); }
            }, "rekoe-capture");
            playback = new Thread(() -> {
                Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
                try {
                    while (running || !output.isEmpty()) {
                        short[] pcm = output.poll(100, TimeUnit.MILLISECONDS);
                        if (pcm == null) continue;
                        int pos = 0;
                        while (pos < pcm.length) {
                            int n = track.write(pcm, pos, pcm.length - pos, AudioTrack.WRITE_BLOCKING);
                            if (n <= 0) { fail("播放设备已断开"); return; } pos += n;
                        }
                        AudioDeviceInfo device = track.getRoutedDevice();
                        if (device != null) {
                            outputDeviceType = device.getType();
                            outputDevice = device.getType() == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
                                    ? "手机扬声器" : device.getProductName().toString();
                        }
                        underruns = track.getUnderrunCount();
                    }
                } catch (Exception e) { fail("播放失败：" + e.getMessage()); }
            }, "rekoe-playback");
            playback.start();
            capture.start();
            while (running || capture.isAlive() || !input.isEmpty()) {
                short[] pcm = input.poll(100, TimeUnit.MILLISECONDS);
                if (pcm == null) continue;
                long begin = System.nanoTime();
                float[] wave = NativeEngine.process(engine, pcm, pcm.length);
                long elapsed = System.nanoTime() - begin; totalNs += elapsed; calls++;
                processedSamples += pcm.length; lastMs = elapsed / 1e6; averageMs = totalNs / 1e6 / calls;
                emit(wave, recording, running);
            }
            emit(NativeEngine.flush(engine), recording, false);
        } catch (Exception e) { failure = e.getMessage(); }
        finally {
            stopVoice();
            finishRecording(recording);
            recordingEnabled = false;
            if (capture != null) try { capture.join(1500); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            if (track != null) try { track.pause(); track.flush(); } catch (Exception ignored) { }
            if (playback != null) try { playback.join(1500); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            if (recorder != null) { recorder.release(); recorder = null; }
            if (track != null) { track.release(); track = null; }
            if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
            inputLevel = 0;
            status = failure != null ? failure : recordingError != null ? "已停止 · " + recordingError
                    : recording.lastSaved() == null ? "已停止" : "已停止 · 录音已保存";
            try {
                JSONArray saved = new JSONArray();
                for (File file : recording.saved) saved.put(file.getName());
                JSONObject metrics = new JSONObject().put("input_samples", processedSamples)
                        .put("output_samples", outputSamples).put("average_chunk_ms", averageMs)
                        .put("first_generated_output_ms", firstOutputAt == 0 ? JSONObject.NULL : firstOutputAt - startedAt)
                        .put("wall_ms", SystemClock.elapsedRealtime() - startedAt).put("underruns", underruns)
                        .put("failure", failure == null ? JSONObject.NULL : failure)
                        .put("recording", recording.lastSaved() == null ? JSONObject.NULL : recording.lastSaved().getName())
                        .put("recordings", saved).put("recorded_samples", recording.samples)
                        .put("recording_error", recordingError == null ? JSONObject.NULL : recordingError)
                        .put("voice_id", recordingVoice).put("voice_name", voiceName);
                metrics.put("input_gate_enabled", gateEnabled).put("capture_frame_samples", 512);
                metrics.put("output_device_type", outputDeviceType).put("output_device", outputDevice);
                try (FileOutputStream file = new FileOutputStream(new File(getFilesDir(), "live_session.json"))) {
                    file.write(metrics.toString(2).getBytes(java.nio.charset.StandardCharsets.UTF_8));
                }
            } catch (Exception ignored) { }
            stopForeground(STOP_FOREGROUND_REMOVE);
            busy = false;
        }
    }
    private void finishRecording(VoiceRecording recording) {
        try { recording.close(); }
        catch (java.io.IOException error) { recordingError = "录音保存失败：" + error.getMessage(); }
        if (recording.lastSaved() != null) lastRecording = recording.lastSaved();
    }
    private void emit(float[] wave, VoiceRecording recording, boolean play) throws Exception {
        if (wave.length > 0 && firstOutputAt == 0) firstOutputAt = SystemClock.elapsedRealtime();
        short[] pcm = new short[wave.length];
        for (int i = 0; i < wave.length; ++i) pcm[i] = WaveFile.quantize(wave[i]);
        outputSamples += pcm.length;
        if (play && pcm.length > 0 && !output.offer(pcm)) fail("播放缓冲积压，变声已停止");
        try { recording.write(pcm, recordingEnabled); }
        catch (java.io.IOException error) {
            recordingEnabled = false;
            recordingError = "录音失败：" + error.getMessage();
            finishRecording(recording);
        }
        if (recording.lastSaved() != null) lastRecording = recording.lastSaved();
        if (running) status = recordingError != null ? "实时变声中 · " + recordingError
                : recordingEnabled ? "实时变声中 · 录音中" : "实时变声中";
    }
    @Override public void onDestroy() {
        stopVoice();
        coordinator.execute(() -> { if (engine != 0) { NativeEngine.destroy(engine); engine = 0; } });
        coordinator.shutdown(); super.onDestroy();
    }
}
