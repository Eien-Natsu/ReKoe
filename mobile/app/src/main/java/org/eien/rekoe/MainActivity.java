package org.eien.rekoe;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.media.AudioManager;
import android.media.AudioDeviceInfo;
import android.media.MediaPlayer;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.Locale;

public final class MainActivity extends Activity {
    private VoiceService service;
    private TextView state, elapsed, route, inputRoute;
    private ProgressBar meter;
    private Button start, play, save, voiceSelect, outputSelect, inputSelect;
    private AlertDialog outputDialog;
    private java.util.List<OutputRouter.Device> dialogOutputs;
    private ImageButton importPack, removePack;
    private CheckBox record, inputGate;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean bound, pendingStart, bluetoothNamePermissionRequested, pendingInputChoice;
    private MediaPlayer player;
    private VoiceService playerService;
    private OutputRouter.Target playerRoute;
    VoiceService serviceForProbe() { return service; }
    void startForProbe() { start.performClick(); }
    private static void label(TextView view, String value) { if (!view.getText().toString().equals(value)) view.setText(value); }
    private final ServiceConnection connection = new ServiceConnection() {
        public void onServiceConnected(ComponentName name, IBinder binder) { service = ((VoiceService.LocalBinder)binder).get(); }
        public void onServiceDisconnected(ComponentName name) { service = null; }
    };
    private int dp(int value) { return (int)(value * getResources().getDisplayMetrics().density + .5f); }
    private TextView text(String value, int size, int color) {
        TextView view = new TextView(this); view.setText(value); view.setTextSize(size); view.setTextColor(color);
        view.setPadding(0, dp(10), 0, dp(10)); return view;
    }
    private Button command(String label, int icon) {
        Button button = new Button(this); button.setText(label); button.setAllCaps(false); button.setTextSize(17);
        button.setCompoundDrawablesWithIntrinsicBounds(icon, 0, 0, 0); button.setCompoundDrawablePadding(dp(12));
        button.setPadding(dp(24), dp(12), dp(24), dp(12)); return button;
    }
    private ImageButton tool(String name, int icon) {
        ImageButton button = new ImageButton(this); button.setImageResource(icon);
        button.setContentDescription(name); button.setTooltipText(name);
        button.setBackgroundColor(Color.TRANSPARENT);
        return button;
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);
        getWindow().setStatusBarColor(Color.rgb(250, 251, 252)); getWindow().setNavigationBarColor(Color.rgb(250, 251, 252));
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        LinearLayout content = new LinearLayout(this); content.setOrientation(LinearLayout.VERTICAL);
        content.setBackgroundColor(Color.rgb(250, 251, 252)); content.setPadding(dp(24), dp(22), dp(24), dp(24));
        scroll.addView(content); setContentView(scroll);
        if (Build.VERSION.SDK_INT >= 30) scroll.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom); return insets;
        });
        TextView title = text("ReKoe", 28, Color.rgb(25, 33, 39)); title.setTypeface(null, Typeface.BOLD); content.addView(title);
        content.addView(text("音色", 15, Color.rgb(98, 108, 118)));
        LinearLayout voices = new LinearLayout(this); voices.setOrientation(LinearLayout.HORIZONTAL);
        voiceSelect = command("未添加音色", android.R.drawable.arrow_down_float);
        voiceSelect.setContentDescription("选择音色");
        voiceSelect.setTextSize(17); voiceSelect.setSingleLine(true); voiceSelect.setEllipsize(android.text.TextUtils.TruncateAt.END);
        importPack = tool("导入音色包", android.R.drawable.ic_menu_upload);
        removePack = tool("移除当前音色", android.R.drawable.ic_menu_delete);
        voices.addView(voiceSelect, new LinearLayout.LayoutParams(0, dp(56), 1));
        voices.addView(importPack, new LinearLayout.LayoutParams(dp(48), dp(56)));
        voices.addView(removePack, new LinearLayout.LayoutParams(dp(48), dp(56))); content.addView(voices);
        voiceSelect.setOnClickListener(v -> {
            if (service == null || service.busy || service.modelBusy) return;
            stopPlayer();
            java.util.List<ModelFiles.Voice> options = service.voices;
            String[] names = new String[options.size()]; int selected = -1;
            for (int i = 0; i < names.length; i++) {
                names[i] = options.get(i).name;
                if (options.get(i).id.equals(service.voiceId)) selected = i;
            }
            new android.app.AlertDialog.Builder(this).setTitle("选择音色")
                    .setSingleChoiceItems(names, selected, (dialog, which) -> {
                        if (service != null) service.selectVoice(options.get(which).id);
                        dialog.dismiss();
                    }).setNegativeButton("取消", null).show();
        });
        importPack.setOnClickListener(v -> {
            stopPlayer();
            Intent open = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
            startActivityForResult(open, 21);
        });
        removePack.setOnClickListener(v -> {
            if (service == null || !service.canRemoveVoice()) return;
            String id = service.voiceId, name = service.voiceName;
            new android.app.AlertDialog.Builder(this).setTitle("移除“" + name + "”？")
                    .setPositiveButton("移除", (dialog, which) -> { stopPlayer(); if (service != null) service.removeVoice(id); })
                    .setNegativeButton("取消", null).show();
        });
        View rule = new View(this); rule.setBackgroundColor(Color.rgb(220, 226, 230));
        LinearLayout.LayoutParams ruleParams = new LinearLayout.LayoutParams(-1, dp(1)); ruleParams.setMargins(0, dp(18), 0, dp(22)); content.addView(rule, ruleParams);
        state = text("正在准备模型…", 18, Color.rgb(26, 105, 87)); content.addView(state);
        elapsed = text("00:00", 34, Color.rgb(25, 33, 39)); content.addView(elapsed);
        content.addView(text("麦克风", 15, Color.rgb(98, 108, 118)));
        inputSelect = command("自动（优先外接麦克风）", android.R.drawable.arrow_down_float);
        inputSelect.setContentDescription("选择输入设备"); inputSelect.setEnabled(false);
        inputSelect.setSingleLine(true); inputSelect.setEllipsize(android.text.TextUtils.TruncateAt.END);
        content.addView(inputSelect, new LinearLayout.LayoutParams(-1, dp(56)));
        inputSelect.setOnClickListener(v -> chooseInput());
        inputRoute = text("", 14, Color.rgb(98, 108, 118)); content.addView(inputRoute);
        meter = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal); meter.setMax(100);
        meter.setProgressTintList(android.content.res.ColorStateList.valueOf(Color.rgb(35, 137, 112)));
        content.addView(meter, new LinearLayout.LayoutParams(-1, dp(10)));
        content.addView(text("输出设备", 15, Color.rgb(98, 108, 118)));
        outputSelect = command("系统默认", android.R.drawable.arrow_down_float);
        outputSelect.setContentDescription("选择输出设备"); outputSelect.setEnabled(false);
        outputSelect.setSingleLine(true); outputSelect.setEllipsize(android.text.TextUtils.TruncateAt.END);
        content.addView(outputSelect, new LinearLayout.LayoutParams(-1, dp(56)));
        outputSelect.setOnClickListener(v -> chooseOutput());
        route = text("", 15, Color.rgb(98, 108, 118)); content.addView(route);
        record = new CheckBox(this); record.setText("录音"); record.setTextSize(17); record.setEnabled(false);
        record.setOnCheckedChangeListener((button, checked) -> { if (service != null) service.setRecordingEnabled(checked); });
        content.addView(record);
        inputGate = new CheckBox(this); inputGate.setText("非语音静音"); inputGate.setTextSize(17);
        inputGate.setChecked(getSharedPreferences("input", MODE_PRIVATE).getBoolean("enabled", true));
        inputGate.setEnabled(false);
        inputGate.setOnCheckedChangeListener((button, checked) -> { if (service != null) service.setInputGateEnabled(checked); });
        content.addView(inputGate);
        start = command("开始变声", android.R.drawable.ic_btn_speak_now); start.setEnabled(false);
        start.setOnClickListener(v -> {
            stopPlayer();
            if (service != null && service.busy) service.stopVoice(); else requestStart();
        });
        LinearLayout.LayoutParams startParams = new LinearLayout.LayoutParams(-1, dp(64)); startParams.setMargins(0, dp(22), 0, dp(18)); content.addView(start, startParams);
        content.addView(text("最近录音", 18, Color.rgb(25, 33, 39)));
        LinearLayout commands = new LinearLayout(this); commands.setOrientation(LinearLayout.HORIZONTAL);
        play = command("播放", android.R.drawable.ic_media_play); save = command("导出", android.R.drawable.ic_menu_save);
        commands.addView(play, new LinearLayout.LayoutParams(0, dp(60), 1)); commands.addView(save, new LinearLayout.LayoutParams(0, dp(60), 1)); content.addView(commands);
        play.setOnClickListener(v -> {
            if (player != null) { stopPlayer(); return; }
            if (service == null) return;
            File file = recording(); if (file == null) return;
            try {
                playerService = service;
                playerRoute = playerService.attachOutput(id -> replacePlayer(file, id));
                play.setText("停止播放");
            } catch (Exception e) { stopPlayer(); Toast.makeText(this, e.getMessage(), Toast.LENGTH_LONG).show(); }
        });
        save.setOnClickListener(v -> {
            Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("audio/wav").addCategory(Intent.CATEGORY_OPENABLE);
            intent.putExtra(Intent.EXTRA_TITLE, recording().getName()); startActivityForResult(intent, 20);
        });
        Intent serviceIntent = new Intent(this, VoiceService.class);
        startService(serviceIntent); bound = bindService(serviceIntent, connection, BIND_AUTO_CREATE);
    }
    private File recording() {
        if (service != null && service.lastRecording != null) return service.lastRecording;
        File[] files = getFilesDir().listFiles((dir, name) -> name.startsWith("voice-") && name.endsWith(".wav"));
        if (files == null || files.length == 0) return null;
        java.util.Arrays.sort(files, (a,b) -> Long.compare(b.lastModified(), a.lastModified())); return files[0];
    }
    private void requestStart() {
        if (service == null || !service.ready) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            pendingStart = true; requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 10); return;
        }
        if (Build.VERSION.SDK_INT >= 31 && service.needsBluetoothCapture()
                && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            pendingStart = true; requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 12); return;
        }
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 11);
        startForegroundService(new Intent(this, VoiceService.class).setAction("start"));
    }
    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request == 12) {
            bluetoothNamePermissionRequested = true;
            if (service != null) service.refreshBluetooth();
            if (pendingStart) {
                pendingStart = false;
                if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) requestStart();
                else Toast.makeText(this, "需要蓝牙设备权限才能使用耳机麦克风", Toast.LENGTH_LONG).show();
            } else if (pendingInputChoice) { pendingInputChoice = false; chooseInput(); }
            else chooseOutput();
            return;
        }
        if (request == 10 && pendingStart) {
            pendingStart = false;
            if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) requestStart();
            else Toast.makeText(this, "需要麦克风权限才能变声", Toast.LENGTH_LONG).show();
        }
    }
    @Override public void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 21 && result == RESULT_OK && data != null && data.getData() != null) {
            if (service != null && !service.busy && !service.modelBusy) service.importVoice(data.getData());
            else Toast.makeText(this, "请等待当前操作结束后重新导入", Toast.LENGTH_LONG).show();
            return;
        }
        if (request != 20 || result != RESULT_OK || data == null) return;
        File file = recording(); if (file == null) return;
        new Thread(() -> {
            try (InputStream in = new FileInputStream(file); OutputStream out = getContentResolver().openOutputStream(data.getData())) {
                if (out == null) throw new IOException("无法打开导出位置");
                byte[] buffer = new byte[65536]; int n; while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
                runOnUiThread(() -> Toast.makeText(this, "录音已导出", Toast.LENGTH_SHORT).show());
            } catch (Exception e) { runOnUiThread(() -> Toast.makeText(this, "导出失败：" + e.getMessage(), Toast.LENGTH_LONG).show()); }
        }, "rekoe-export").start();
    }
    private void chooseOutput() {
        if (service == null) return;
        if (Build.VERSION.SDK_INT >= 31 && service.hasBluetoothOutput() && !bluetoothNamePermissionRequested
                && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            bluetoothNamePermissionRequested = true;
            requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 12);
            return;
        }
        service.refreshBluetooth();
        dialogOutputs = service.outputDevices();
        String[] labels = new String[dialogOutputs.size()];
        int selected = 0, id = service.selectedOutput().id;
        for (int i = 0; i < labels.length; i++) {
            labels[i] = dialogOutputs.get(i).label;
            if (dialogOutputs.get(i).id == id) selected = i;
        }
        java.util.List<OutputRouter.Device> options = dialogOutputs;
        outputDialog = new AlertDialog.Builder(this).setTitle("选择输出设备")
                .setSingleChoiceItems(labels, selected, (dialog, which) -> {
                    if (service == null || !service.selectOutput(options.get(which).id))
                        Toast.makeText(this, "无法切换到该输出设备", Toast.LENGTH_SHORT).show();
                    dialog.dismiss();
                }).setNeutralButton("蓝牙设置", (dialog, which) ->
                        startActivity(new Intent(android.provider.Settings.ACTION_BLUETOOTH_SETTINGS)))
                .setNegativeButton("取消", null).create();
        outputDialog.show();
    }
    private void chooseInput() {
        if (service == null || service.busy) return;
        if (Build.VERSION.SDK_INT >= 31 && service.hasBluetoothOutput() && !bluetoothNamePermissionRequested
                && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            bluetoothNamePermissionRequested = true; pendingInputChoice = true;
            requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 12); return;
        }
        service.refreshBluetooth();
        java.util.List<OutputRouter.Device> options = service.inputDevices();
        String[] names = new String[options.size()]; int selected = 0;
        for (int i = 0; i < names.length; i++) {
            names[i] = options.get(i).label;
            if (options.get(i).id == service.selectedInput().id) selected = i;
        }
        new AlertDialog.Builder(this).setTitle("选择输入设备").setSingleChoiceItems(names, selected, (dialog, which) -> {
            if (service == null || !service.selectInput(options.get(which).id))
                Toast.makeText(this, "无法选择该麦克风", Toast.LENGTH_SHORT).show();
            dialog.dismiss();
        }).setNegativeButton("取消", null).show();
    }
    private void stopPlayer() {
        if (playerService != null && playerRoute != null) playerService.detachOutput(playerRoute);
        playerRoute = null; playerService = null;
        if (player != null) { player.release(); player = null; }
        if (play != null) play.setText("播放");
    }
    private boolean replacePlayer(File file, int id) {
        MediaPlayer replacement = new MediaPlayer();
        try {
            int position = player == null ? 0 : player.getCurrentPosition();
            replacement.setDataSource(file.getAbsolutePath()); replacement.prepare();
            if (!replacement.setPreferredDevice(playerService.outputDevice(id))) throw new IllegalStateException("无法切换播放设备");
            if (position > 0) replacement.seekTo(position);
            replacement.setOnCompletionListener(p -> { if (player == p) stopPlayer(); });
            replacement.start();
            MediaPlayer previous = player; player = replacement;
            if (previous != null) previous.release();
            return true;
        } catch (Exception error) { replacement.release(); return false; }
    }
    private final Runnable refresh = new Runnable() {
        public void run() {
            if (service != null) {
                label(state, service.status); start.setEnabled(service.ready && !service.modelBusy);
                label(voiceSelect, service.voiceName);
                voiceSelect.setEnabled(!service.voices.isEmpty() && !service.busy && !service.modelBusy);
                importPack.setEnabled(service.sharedReady && !service.busy && !service.modelBusy);
                removePack.setEnabled(service.ready && !service.busy && !service.modelBusy && service.canRemoveVoice());
                label(start, service.busy ? "停止变声" : "开始变声");
                start.setCompoundDrawablesWithIntrinsicBounds(service.busy ? android.R.drawable.ic_media_pause : android.R.drawable.ic_btn_speak_now, 0, 0, 0);
                record.setEnabled(service.ready && !service.modelBusy);
                if (record.isChecked() != service.recordingEnabled) record.setChecked(service.recordingEnabled);
                inputGate.setEnabled(!service.busy);
                if (inputGate.isChecked() != service.inputGateEnabled) inputGate.setChecked(service.inputGateEnabled);
                OutputRouter.Device selectedOutput = service.selectedOutput();
                label(outputSelect, selectedOutput.label); outputSelect.setEnabled(true);
                label(inputSelect, service.selectedInput().label); inputSelect.setEnabled(!service.busy);
                label(inputRoute, "当前输入 · " + (service.busy ? service.inputDevice : "尚未采集"));
                if (outputDialog != null && outputDialog.isShowing() && !dialogOutputs.equals(service.outputDevices())) outputDialog.dismiss();
                AudioDeviceInfo actual = player == null ? null : player.getRoutedDevice();
                int outputType = actual != null ? actual.getType() : service.busy ? service.outputDeviceType : 0;
                setVolumeControlStream(outputType == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                        ? AudioManager.STREAM_VOICE_CALL : AudioManager.STREAM_MUSIC);
                String actualLabel = actual != null ? service.outputLabel(actual)
                        : service.busy ? service.outputDeviceId == 0 ? "正在连接…" : service.outputDevice : "未播放";
                int actualId = actual != null ? actual.getId() : service.busy ? service.outputDeviceId : 0;
                String pending = selectedOutput.id != 0 && actualId != 0 && actualId != selectedOutput.id ? "（所选设备尚未生效）" : "";
                label(route, "当前输出 · " + actualLabel + pending);
                meter.setProgress((int)(service.inputLevel * 100));
                long seconds = service.processedSamples / 16000;
                label(elapsed, String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60));
                boolean exists = !service.busy && recording() != null;
                play.setEnabled(exists); save.setEnabled(exists);
                if (service.busy) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            }
            handler.postDelayed(this, 400);
        }
    };
    @Override protected void onResume() { super.onResume(); handler.post(refresh); }
    @Override protected void onPause() { handler.removeCallbacks(refresh); stopPlayer(); super.onPause(); }
    @Override protected void onDestroy() {
        if (outputDialog != null) outputDialog.dismiss();
        if (bound) unbindService(connection);
        super.onDestroy();
    }
}
