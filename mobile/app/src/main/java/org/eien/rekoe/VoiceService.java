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
import java.util.ArrayList;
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
    volatile int outputDeviceId;
    volatile int inputDeviceId, inputDeviceType;
    volatile String inputDevice = "尚未采集";
    volatile int outputDeviceType = AudioDeviceInfo.TYPE_UNKNOWN;
    private final OutputRouter outputRouter = new OutputRouter();
    private final OutputRouter inputRouter = new OutputRouter("自动（优先外接麦克风）");
    private AudioManager audioManager;
    private MediaRouter mediaRouter;
    private BluetoothAudio bluetoothAudio;
    private int outputClients;
    private final MediaRouter.Callback mediaRouteCallback = new MediaRouter.SimpleCallback() {
        @Override public void onRouteAdded(MediaRouter router, MediaRouter.RouteInfo route) { refreshOutputDevices(); }
        @Override public void onRouteChanged(MediaRouter router, MediaRouter.RouteInfo route) { refreshOutputDevices(); }
        @Override public void onRouteRemoved(MediaRouter router, MediaRouter.RouteInfo route) { refreshOutputDevices(); }
    };
    private final AudioDeviceCallback deviceCallback = new AudioDeviceCallback() {
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] devices) { refreshOutputDevices(); }
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] devices) { refreshOutputDevices(); }
    };
    volatile File lastRecording;
    private long engine;
    private File builtin;
    private volatile AudioRecord recorder;
    private volatile AudioTrack track;
    private final Object playbackLock = new Object();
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
        audioManager = getSystemService(AudioManager.class);
        mediaRouter = getSystemService(MediaRouter.class);
        bluetoothAudio = new BluetoothAudio(this, this::refreshOutputDevices);
        mediaRouter.addCallback(MediaRouter.ROUTE_TYPE_LIVE_AUDIO, mediaRouteCallback,
                MediaRouter.CALLBACK_FLAG_UNFILTERED_EVENTS);
        audioManager.registerAudioDeviceCallback(deviceCallback, new Handler(Looper.getMainLooper()));
        refreshOutputDevices();
        inputGateEnabled = getSharedPreferences("input", MODE_PRIVATE).getBoolean("enabled", true);
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("voice", "实时变声", NotificationManager.IMPORTANCE_LOW));
        coordinator.execute(() -> {
            try {
                builtin = ModelFiles.prepare(this);
                sharedReady = true;
                voices = ModelFiles.voices(this);
                if (voices.isEmpty()) { clearVoice(); return; }
                String selected = getSharedPreferences("voices", MODE_PRIVATE).getString("selected", voices.get(0).id);
                ModelFiles.Voice initial = voices.stream().filter(voice -> voice.id.equals(selected)).findFirst().orElse(voices.get(0));
                try { activate(initial); }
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
                    if (voices.stream().anyMatch(voice -> voice.isBuiltin() && voice.id.equals(pack.id)))
                        throw new java.io.IOException("该音色编号已用于内置音色");
                    replacement = ModelFiles.loadChecked(builtin, pack.directory);
                    File installed = pack.commit(ModelFiles.voicesRoot(this));
                    adopt(new ModelFiles.Voice(pack.id, pack.name, installed), replacement);
                    replacement = 0;
                    voices = ModelFiles.voices(this);
                    status = "已导入 · " + voiceName;
                }
            } catch (Exception error) { status = "导入失败：" + error.getMessage(); ready = engine != 0; }
            finally { if (replacement != 0) NativeEngine.destroy(replacement); modelBusy = false; }
        });
    }
    boolean canRemoveVoice() {
        String selected = voiceId;
        return voices.stream().anyMatch(voice -> voice.id.equals(selected) && !voice.isBuiltin());
    }
    synchronized void removeVoice(String id) {
        if (busy || modelBusy || id.isEmpty()) return;
        ready = false; modelBusy = true; status = "正在移除音色…";
        coordinator.execute(() -> {
            try {
                ModelFiles.Voice voice = ModelFiles.find(voices, id);
                if (voice.isBuiltin()) throw new java.io.IOException("无法移除内置音色");
                if (id.equals(voiceId)) {
                    ModelFiles.Voice next = null;
                    for (ModelFiles.Voice candidate : voices) if (!candidate.id.equals(id)) { next = candidate; break; }
                    if (next == null) clearVoice(); else activate(next);
                }
                VoicePack.delete(voice.directory);
                voices = ModelFiles.voices(this);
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
    List<OutputRouter.Device> outputDevices() { return outputRouter.devices(); }
    OutputRouter.Device selectedOutput() { return outputRouter.selected(); }
    List<OutputRouter.Device> inputDevices() { return inputRouter.devices(); }
    OutputRouter.Device selectedInput() { return inputRouter.selected(); }
    boolean selectInput(int id) { refreshOutputDevices(); return !busy && inputRouter.select(id); }
    void refreshBluetooth() { bluetoothAudio.refresh(); refreshOutputDevices(); }
    boolean selectOutput(int id) {
        refreshOutputDevices();
        boolean available = false;
        for (OutputRouter.Device device : outputDevices()) if (device.id == id) available = true;
        if (!available) return false;
        int previous = selectedOutput().id;
        if (outputClients > 0) applyMediaRoute(id);
        if (!outputRouter.select(id)) {
            if (outputClients > 0) applyMediaRoute(previous);
            return false;
        }
        return true;
    }
    void refreshOutputDevices() {
        if (Looper.myLooper() != Looper.getMainLooper()) { onAudioMain(this::refreshOutputDevices); return; }
        synchronized (outputRouter) {
            List<OutputRouter.Device> devices = new ArrayList<>();
            for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
                int type = device.getType();
                if (!device.isSink() || type == AudioDeviceInfo.TYPE_UNKNOWN
                        || type == AudioDeviceInfo.TYPE_TELEPHONY || type == AudioDeviceInfo.TYPE_REMOTE_SUBMIX
                        || (type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO && recorder == null)
                        || !bluetoothAudio.available(device)) continue;
                devices.add(new OutputRouter.Device(device.getId(), describeOutput(device)));
            }
            int selected = selectedOutput().id;
            boolean missing = selected != 0;
            for (OutputRouter.Device device : devices) if (device.id == selected) missing = false;
            boolean changed = !outputRouter.devices().subList(1, outputRouter.devices().size()).equals(devices);
            if (outputClients > 0 && (missing || (selected == 0 && changed))) applyMediaRoute(0);
            if (outputRouter.update(devices)) new Handler(Looper.getMainLooper()).post(() ->
                    android.widget.Toast.makeText(this, "输出设备已断开，已恢复系统默认", android.widget.Toast.LENGTH_SHORT).show());
            else if (outputClients > 0 && selected == 0 && changed && !outputRouter.reapply())
                fail("无法切换到当前可用的输出设备");
            List<OutputRouter.Device> inputs = new ArrayList<>();
            for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_INPUTS))
                if (inputPriority(device.getType()) > 0 && bluetoothAudio.available(device))
                    inputs.add(new OutputRouter.Device(device.getId(), describeOutput(device)));
            inputRouter.update(inputs);
        }
    }
    boolean hasBluetoothOutput() {
        for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_ALL))
            if (isBluetoothOutput(device.getType()) || device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO) return true;
        return false;
    }
    boolean needsBluetoothCapture() {
        AudioDeviceInfo input = captureDevice();
        return input != null && (input.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                || input.getType() == AudioDeviceInfo.TYPE_BLE_HEADSET);
    }
    private static boolean isBluetoothOutput(int type) {
        return type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || type == AudioDeviceInfo.TYPE_BLE_HEADSET
                || type == AudioDeviceInfo.TYPE_BLE_SPEAKER || type == AudioDeviceInfo.TYPE_BLE_BROADCAST
                || type == AudioDeviceInfo.TYPE_HEARING_AID;
    }
    String outputLabel(AudioDeviceInfo device) {
        return describeDevice(device, true);
    }
    private String describeOutput(AudioDeviceInfo device) { return describeDevice(device, false); }
    private String describeDevice(AudioDeviceInfo device, boolean playing) {
        if (!bluetoothAudio.available(device)) return "设备已断开";
        String type;
        switch (device.getType()) {
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER: return "手机扬声器";
            case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE: return "听筒";
            case AudioDeviceInfo.TYPE_BUILTIN_MIC: return "back".equals(device.getAddress()) ? "手机后置麦克风" : "手机麦克风";
            case AudioDeviceInfo.TYPE_WIRED_HEADSET: type = "有线耳麦"; break;
            case AudioDeviceInfo.TYPE_WIRED_HEADPHONES: type = "有线耳机"; break;
            case AudioDeviceInfo.TYPE_BLUETOOTH_A2DP: type = "蓝牙音频"; break;
            case AudioDeviceInfo.TYPE_BLUETOOTH_SCO: type = "蓝牙耳麦（通话）"; break;
            case AudioDeviceInfo.TYPE_USB_HEADSET: type = "USB 耳麦"; break;
            case AudioDeviceInfo.TYPE_USB_DEVICE:
            case AudioDeviceInfo.TYPE_USB_ACCESSORY: type = "USB 音频"; break;
            case AudioDeviceInfo.TYPE_BLE_HEADSET: type = "蓝牙 LE 耳麦"; break;
            case AudioDeviceInfo.TYPE_BLE_SPEAKER: type = "蓝牙 LE 音箱"; break;
            case AudioDeviceInfo.TYPE_BLE_BROADCAST: type = "蓝牙 LE 广播"; break;
            case AudioDeviceInfo.TYPE_HEARING_AID: type = "助听设备"; break;
            case AudioDeviceInfo.TYPE_HDMI:
            case AudioDeviceInfo.TYPE_HDMI_ARC:
            case AudioDeviceInfo.TYPE_HDMI_EARC: type = "HDMI"; break;
            default: type = "音频设备";
        }
        CharSequence product = device.getProductName();
        if (isBluetoothOutput(device.getType()) || device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO) {
            product = bluetoothAudio.name(device, playing);
            if ((product == null || product.length() == 0) && device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP)
                return "蓝牙媒体（系统当前设备）";
        }
        return product == null || product.length() == 0 ? type : type + " · " + product;
    }
    static int inputPriority(int type) {
        switch (type) {
            case AudioDeviceInfo.TYPE_USB_HEADSET:
            case AudioDeviceInfo.TYPE_USB_DEVICE: return 5;
            case AudioDeviceInfo.TYPE_WIRED_HEADSET: return 4;
            case AudioDeviceInfo.TYPE_BLE_HEADSET: return 3;
            case AudioDeviceInfo.TYPE_BLUETOOTH_SCO: return 2;
            case AudioDeviceInfo.TYPE_BUILTIN_MIC: return 1;
            default: return 0;
        }
    }
    private AudioDeviceInfo captureDevice() {
        int id = selectedInput().id;
        AudioDeviceInfo chosen = null;
        for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_INPUTS)) {
            if (!bluetoothAudio.available(device)) continue;
            if (id != 0 && device.getId() == id) return device;
            if (id == 0 && inputPriority(device.getType()) > 0
                    && (chosen == null || inputPriority(device.getType()) > inputPriority(chosen.getType()))) chosen = device;
        }
        return chosen;
    }
    private void onAudioMain(Runnable task) {
        if (Looper.myLooper() == Looper.getMainLooper()) { task.run(); return; }
        FutureTask<Void> work = new FutureTask<>(task, null);
        new Handler(Looper.getMainLooper()).post(work);
        try { work.get(5, TimeUnit.SECONDS); }
        catch (Exception error) { throw new IllegalStateException("音频路由切换失败", error); }
    }
    private void applyMediaRoute(int id) {
        if (id == 0) {
            boolean media = false, wired = false;
            for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
                if (!bluetoothAudio.available(device)) continue;
                if (isBluetoothOutput(device.getType())) media = true;
                if (device.getType() == AudioDeviceInfo.TYPE_WIRED_HEADSET || device.getType() == AudioDeviceInfo.TYPE_WIRED_HEADPHONES
                        || device.getType() == AudioDeviceInfo.TYPE_USB_HEADSET || device.getType() == AudioDeviceInfo.TYPE_USB_DEVICE)
                    wired = true;
            }
            if (outputClients > 0 && defaultCommunicationOutput() != null) media = false;
            if (media && !wired) {
                for (int i = 0; i < mediaRouter.getRouteCount(); i++) {
                    MediaRouter.RouteInfo route = mediaRouter.getRouteAt(i);
                    if (route.getDeviceType() == MediaRouter.RouteInfo.DEVICE_TYPE_BLUETOOTH) {
                        mediaRouter.selectRoute(MediaRouter.ROUTE_TYPE_LIVE_AUDIO, route); return;
                    }
                }
            }
            mediaRouter.selectRoute(MediaRouter.ROUTE_TYPE_LIVE_AUDIO, mediaRouter.getDefaultRoute());
            return;
        }
        for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) if (device.getId() == id) {
            if (device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP) {
                for (int i = 0; i < mediaRouter.getRouteCount(); i++) {
                    MediaRouter.RouteInfo route = mediaRouter.getRouteAt(i);
                    if (route.getDeviceType() == MediaRouter.RouteInfo.DEVICE_TYPE_BLUETOOTH) {
                        mediaRouter.selectRoute(MediaRouter.ROUTE_TYPE_LIVE_AUDIO, route); return;
                    }
                }
            } else if (!isBluetoothOutput(device.getType()))
                mediaRouter.selectRoute(MediaRouter.ROUTE_TYPE_LIVE_AUDIO, mediaRouter.getDefaultRoute());
            return;
        }
    }
    private AudioDeviceInfo defaultCommunicationOutput() {
        if (recorder == null || bluetoothAudio.independentMedia()) return null;
        AudioDeviceInfo input = captureDevice();
        if (input == null || input.getType() != AudioDeviceInfo.TYPE_BLUETOOTH_SCO) return null;
        for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS))
            if (device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO && bluetoothAudio.available(device)) return device;
        return null;
    }
    AudioDeviceInfo outputDevice(int id) {
        if (id == 0) return defaultCommunicationOutput();
        for (AudioDeviceInfo device : audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS))
            if (device.getId() == id && bluetoothAudio.available(device)) return device;
        throw new IllegalStateException("所选输出设备已断开");
    }
    OutputRouter.Target attachOutput(OutputRouter.Target target) {
        refreshOutputDevices();
        onAudioMain(() -> {
            outputClients++;
            applyMediaRoute(selectedOutput().id);
        });
        boolean attached = false;
        try {
            if (!outputRouter.attach(target)) throw new IllegalStateException("无法使用所选输出设备，请重新选择");
            attached = true;
            return target;
        } finally {
            if (!attached) releaseMediaRoute();
        }
    }
    private boolean replaceTrack(int id) {
        synchronized (playbackLock) {
            AudioTrack replacement = null;
            try {
                AudioTrack previous = track;
                track = null;
                if (previous != null) { previous.stop(); previous.flush(); previous.release(); }
                AudioDeviceInfo preferred = outputDevice(id);
                boolean call = preferred != null && preferred.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO;
                int size = AudioTrack.getMinBufferSize(16000, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
                if (size < 0) throw new IllegalStateException("播放设备不支持 16kHz 输出");
                replacement = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(
                                call ? AudioAttributes.USAGE_VOICE_COMMUNICATION : AudioAttributes.USAGE_MEDIA)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        .setAudioFormat(new AudioFormat.Builder().setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(Math.max(size, 7680))
                        .setTransferMode(AudioTrack.MODE_STREAM).build();
                if (replacement.getState() != AudioTrack.STATE_INITIALIZED || !replacement.setPreferredDevice(preferred))
                    throw new IllegalStateException("播放初始化失败");
                replacement.play();
                track = replacement; replacement = null;
                output.clear();
                return true;
            } catch (Exception error) {
                if (replacement != null) replacement.release();
                return false;
            }
        }
    }
    private void releaseMediaRoute() {
        onAudioMain(() -> {
            if (--outputClients == 0) applyMediaRoute(0);
        });
    }
    void detachOutput(OutputRouter.Target target) { outputRouter.detach(target); releaseMediaRoute(); }
    private synchronized void startVoice() {
        if (running || busy) return;
        if (!ready || modelBusy) { status = "音色尚未就绪"; stopForeground(STOP_FOREGROUND_REMOVE); return; }
        cancelRequested = false; busy = true; status = "正在启动麦克风…";
        coordinator.execute(this::runVoice);
    }
    synchronized void stopVoice() {
        cancelRequested = true;
        running = false;
        AudioRecord active = recorder;
        if (active != null) try { active.stop(); } catch (IllegalStateException ignored) { }
    }
    private synchronized void fail(String message) {
        if (cancelRequested) return;
        failure = message; stopVoice();
    }
    private void runVoice() {
        Thread capture = null, playback = null;
        OutputRouter.Target playbackRoute = null;
        final String recordingVoice = voiceId;
        final boolean gateEnabled = inputGateEnabled;
        VoiceRecording recording = new VoiceRecording(getFilesDir(), voiceId);
        failure = null; input.clear(); output.clear(); averageMs = lastMs = 0; processedSamples = outputSamples = 0;
        recordingError = null; underruns = 0; startedAt = SystemClock.elapsedRealtime();
        outputDevice = "系统默认设备"; outputDeviceId = 0; outputDeviceType = AudioDeviceInfo.TYPE_UNKNOWN;
        inputDevice = "正在连接…"; inputDeviceId = 0; inputDeviceType = AudioDeviceInfo.TYPE_UNKNOWN;
        firstOutputAt = 0;
        long calls = 0, totalNs = 0;
        try {
            NativeEngine.reset(engine);
            NativeEngine.inputGate(engine, gateEnabled ? ModelFiles.prepareInput(this).getAbsolutePath() : "");
            final AudioDeviceInfo wantedInput = captureDevice();
            if (wantedInput == null) throw new IllegalStateException("所选麦克风已断开");
            bluetoothAudio.startCapture(wantedInput, () -> cancelRequested);
            if (cancelRequested) return;
            int minimum = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            if (minimum < 0) throw new IllegalStateException("手机不支持 16kHz 麦克风输入");
            recorder = new AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
                    .setAudioFormat(new AudioFormat.Builder().setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setBufferSizeInBytes(Math.max(minimum, 2560 * 4)).build();
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("麦克风初始化失败");
            if (!recorder.setPreferredDevice(wantedInput)) throw new IllegalStateException("无法选择该麦克风");
            playbackRoute = attachOutput(this::replaceTrack);
            wakeLock = ((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "rekoe:voice");
            wakeLock.acquire(60 * 60 * 1000L);
            if (cancelRequested) return;
            running = true; status = "实时变声中";
            recorder.startRecording();
            capture = new Thread(() -> {
                Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
                long lastLabelAt = 0;
                long routeDeadline = SystemClock.elapsedRealtime() + 5000;
                boolean confirmed = false;
                try {
                    while (running) {
                        short[] chunk = new short[512]; int count = 0;
                        while (running && count < chunk.length) {
                            int n = recorder.read(chunk, count, chunk.length - count, AudioRecord.READ_BLOCKING);
                            if (n < 0) { if (running) fail("麦克风读取失败：" + n); break; }
                            if (n == 0) continue;
                            count += n;
                        }
                        if (!running) break;
                        AudioDeviceInfo actualInput = recorder.getRoutedDevice();
                        // Discard fallback microphone audio while the requested route connects.
                        if (actualInput == null || actualInput.getId() != wantedInput.getId()) {
                            if (!confirmed && SystemClock.elapsedRealtime() < routeDeadline) continue;
                            fail("麦克风路由未生效，请重新选择输入设备"); break;
                        }
                        confirmed = true;
                        long now = SystemClock.elapsedRealtime();
                        if (actualInput.getId() != inputDeviceId || now - lastLabelAt >= 1000) {
                            inputDevice = describeOutput(actualInput); lastLabelAt = now;
                        }
                        inputDeviceId = actualInput.getId(); inputDeviceType = actualInput.getType();
                        if (count > 0) {
                            if (count < chunk.length) chunk = java.util.Arrays.copyOf(chunk, count);
                            double power = 0; for (short v : chunk) power += (double)v * v;
                            inputLevel = (float)Math.min(1, Math.sqrt(power / count) / 10000);
                            if (!input.offer(chunk)) { fail("手机处理速度不足，转换已停止"); break; }
                        }
                    }
                } catch (Exception e) { if (running) fail("采集失败：" + e.getMessage()); }
            }, "rekoe-capture");
            playback = new Thread(() -> {
                Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
                long lastLabelAt = 0;
                long lastBluetoothCheck = 0, mediaStoppedAt = 0;
                try {
                    while (running || !output.isEmpty()) {
                        short[] pcm = output.poll(100, TimeUnit.MILLISECONDS);
                        if (pcm == null) continue;
                        AudioTrack active = track;
                        if (active == null) continue;
                        try {
                            int pos = 0;
                            while (running && pos < pcm.length && active == track) {
                                int n;
                                synchronized (playbackLock) {
                                    if (active != track) break;
                                    n = active.write(pcm, pos, pcm.length - pos, AudioTrack.WRITE_NON_BLOCKING);
                                }
                                if (active != track) break;
                                if (n < 0) { if (running) fail("播放设备已断开"); return; }
                                long now = SystemClock.elapsedRealtime();
                                if (now - lastBluetoothCheck >= 1000) {
                                    lastBluetoothCheck = now;
                                    AudioDeviceInfo routed = active.getRoutedDevice();
                                    boolean stalled = wantedInput.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                                            && routed != null && routed.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP
                                            && !bluetoothAudio.mediaPlaying();
                                    if (!stalled) mediaStoppedAt = 0;
                                    else if (mediaStoppedAt == 0) mediaStoppedAt = now;
                                    else if (now - mediaStoppedAt >= 5000) {
                                        fail("蓝牙媒体输出未进入播放状态，请重新选择输出设备"); return;
                                    }
                                }
                                if (n == 0) { Thread.sleep(5); continue; }
                                pos += n;
                            }
                            if (active != track) continue;
                            AudioDeviceInfo device = active.getRoutedDevice();
                            if (device != null) {
                                boolean changed = outputDeviceId != device.getId();
                                outputDeviceId = device.getId();
                                outputDeviceType = device.getType();
                                long now = SystemClock.elapsedRealtime();
                                if (changed || now - lastLabelAt >= 1000) { outputDevice = outputLabel(device); lastLabelAt = now; }
                            }
                            underruns = active.getUnderrunCount();
                        } catch (IllegalStateException error) {
                            if (active == track) throw error;
                        }
                    }
                } catch (Exception e) { if (running) fail("播放失败：" + e.getMessage()); }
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
        } catch (Exception e) { if (!cancelRequested) failure = e.getMessage(); }
        finally {
            stopVoice();
            finishRecording(recording);
            recordingEnabled = false;
            if (capture != null) try { capture.join(1500); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            if (playbackRoute != null) detachOutput(playbackRoute);
            synchronized (playbackLock) {
                if (track != null) try { track.stop(); track.flush(); } catch (Exception ignored) { }
            }
            if (playback != null) try { playback.join(1500); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            if (recorder != null) { recorder.release(); recorder = null; }
            bluetoothAudio.stopCapture();
            synchronized (playbackLock) {
                if (track != null) { track.release(); track = null; }
            }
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
                metrics.put("output_device_id", outputDeviceId).put("preferred_output_device_id", selectedOutput().id);
                metrics.put("input_device_type", inputDeviceType).put("input_device", inputDevice)
                        .put("input_device_id", inputDeviceId).put("preferred_input_device_id", selectedInput().id);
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
        audioManager.unregisterAudioDeviceCallback(deviceCallback);
        mediaRouter.removeCallback(mediaRouteCallback);
        bluetoothAudio.close();
        coordinator.execute(() -> { if (engine != 0) { NativeEngine.destroy(engine); engine = 0; } });
        coordinator.shutdown(); super.onDestroy();
    }
}
