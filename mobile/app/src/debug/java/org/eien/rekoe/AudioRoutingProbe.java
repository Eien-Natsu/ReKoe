package org.eien.rekoe;

import android.app.Instrumentation;
import android.content.*;
import android.media.*;
import android.os.*;
import org.json.*;
import java.io.*;
import java.util.concurrent.*;

public final class AudioRoutingProbe extends Instrumentation {
    private Bundle args;
    @Override public void onCreate(Bundle args) { super.onCreate(args); this.args = args; start(); }
    private int deviceId(int type, boolean input) {
        if (type == 0) return 0;
        AudioManager manager = getTargetContext().getSystemService(AudioManager.class);
        for (AudioDeviceInfo device : manager.getDevices(input ? AudioManager.GET_DEVICES_INPUTS : AudioManager.GET_DEVICES_OUTPUTS))
            if (device.getType() == type) return device.getId();
        throw new IllegalStateException("Device type unavailable: " + type);
    }
    private long playbackPosition(VoiceService voice) throws Exception {
        java.lang.reflect.Field field = VoiceService.class.getDeclaredField("track");
        field.setAccessible(true);
        AudioTrack track = (AudioTrack)field.get(voice);
        if (track != null && "true".equals(args.getString("mute_playback"))) track.setVolume(0);
        return track == null ? 0 : Integer.toUnsignedLong(track.getPlaybackHeadPosition());
    }
    @Override public void onStart() {
        VoiceService service = null;
        CountDownLatch connected = new CountDownLatch(1);
        VoiceService[] services = new VoiceService[1];
        ServiceConnection connection = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder binder) {
                services[0] = ((VoiceService.LocalBinder)binder).get(); connected.countDown();
            }
            @Override public void onServiceDisconnected(ComponentName name) { }
        };
        boolean[] bound = new boolean[1];
        Bundle result = new Bundle();
        try {
            runOnMainSync(() -> {
                getTargetContext().startActivity(new Intent(getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                bound[0] = getTargetContext().bindService(new Intent(getTargetContext(), VoiceService.class), connection, Context.BIND_AUTO_CREATE);
            });
            if (!connected.await(10, TimeUnit.SECONDS)) throw new IllegalStateException("Service did not connect");
            service = services[0];
            for (int i = 0; i < 300 && !service.ready; i++) Thread.sleep(100);
            if (service == null || !service.ready) throw new IllegalStateException("App did not reach ready state");
            final VoiceService voice = service;
            int inputType = Integer.parseInt(args.getString("input_type", "0"));
            int expectedInput = Integer.parseInt(args.getString("expect_input_type", "0"));
            String[] outputs = args.getString("outputs", "2,1,8,0").split(",");
            String expectedFailure = args.getString("expect_failure", "");
            runOnMainSync(() -> {
                if (!voice.selectInput(deviceId(inputType, true))) throw new IllegalStateException("Input selection rejected");
                if (!voice.selectOutput(deviceId(Integer.parseInt(outputs[0]), false))) throw new IllegalStateException("Output selection rejected");
                getTargetContext().startForegroundService(new Intent(getTargetContext(), VoiceService.class).setAction("start"));
            });
            for (int i = 0; i < 50 && !voice.busy; i++) Thread.sleep(100);
            JSONArray rows = new JSONArray();
            for (int i = 0; i < outputs.length; i++) {
                final int type = Integer.parseInt(outputs[i]);
                if (i > 0) runOnMainSync(() -> {
                    if (!voice.selectOutput(deviceId(type, false))) throw new IllegalStateException("Output selection rejected");
                });
                long deadline = SystemClock.elapsedRealtime() + 18000;
                while ((!voice.running || voice.inputDeviceId == 0 || (type != 0 && voice.outputDeviceType != type))
                        && SystemClock.elapsedRealtime() < deadline) {
                    playbackPosition(voice);
                    if (!voice.busy) throw new IllegalStateException(voice.status);
                    Thread.sleep(100);
                }
                if (!voice.running || voice.inputDeviceId == 0 || (type != 0 && voice.outputDeviceType != type))
                    throw new IllegalStateException("Audio route did not take effect");
                if (expectedInput != 0 && voice.inputDeviceType != expectedInput)
                    throw new IllegalStateException("Unexpected input: " + voice.inputDeviceType);
                playbackPosition(voice);
                Thread.sleep(1500);
                long position = playbackPosition(voice);
                JSONObject row = new JSONObject().put("step", i).put("requested_output_type", type)
                        .put("elapsed_ms", SystemClock.elapsedRealtime() - voice.startedAt)
                        .put("input_device_type", voice.inputDeviceType).put("input_device", voice.inputDevice)
                        .put("input_device_id", voice.inputDeviceId).put("output_device_type", voice.outputDeviceType)
                        .put("output_device_id", voice.outputDeviceId).put("output_device", voice.outputDevice)
                        .put("playback_head_samples", position);
                rows.put(row);
                try (FileOutputStream out = new FileOutputStream(new File(getTargetContext().getFilesDir(), "route_probe.json"))) {
                    out.write(row.toString(2).getBytes(java.nio.charset.StandardCharsets.UTF_8));
                }
                Bundle status = new Bundle(); status.putString("route", row.toString()); sendStatus(0, status);
                Thread.sleep(Long.parseLong(args.getString("hold_ms", "7000")));
                if (expectedFailure.isEmpty()) {
                    long after = playbackPosition(voice);
                    row.put("playback_head_after", after).put("selected_output_after", voice.selectedOutput().id)
                            .put("output_device_type_after", voice.outputDeviceType).put("output_device_after", voice.outputDevice)
                            .put("output_device_id_after", voice.outputDeviceId);
                    if (!voice.running || after <= position)
                        throw new IllegalStateException("Playback did not continue: " + voice.status);
                }
            }
            Bundle stopping = new Bundle();
            stopping.putString("stopping", "running=" + service.running + ", elapsed_ms="
                    + (SystemClock.elapsedRealtime() - service.startedAt) + ", status=" + service.status);
            sendStatus(0, stopping);
            if (expectedFailure.isEmpty() && !service.running)
                throw new IllegalStateException("Conversion stopped before the stop command: " + service.status);
            if (!expectedFailure.isEmpty()) {
                for (int i = 0; i < 150 && service.busy; i++) Thread.sleep(100);
                if (service.busy) throw new IllegalStateException("Expected playback failure did not occur");
            }
            service.stopVoice();
            for (int i = 0; i < 100 && service.busy; i++) Thread.sleep(100);
            if (service.busy) throw new IllegalStateException("Audio did not stop");
            JSONObject metrics = new JSONObject(new String(DeviceProbe.read(new File(getTargetContext().getFilesDir(), "live_session.json")),
                    java.nio.charset.StandardCharsets.UTF_8));
            if (expectedFailure.isEmpty() ? !metrics.isNull("failure")
                    : !metrics.optString("failure").contains(expectedFailure)) throw new IllegalStateException(metrics.toString());
            result.putString("stream", "ReKoe audio routing passed\n" + rows);
        } catch (Throwable error) {
            result.putString("stream", "FAILED: " + android.util.Log.getStackTraceString(error));
        } finally {
            if (service != null) {
                service.stopVoice();
                for (int i = 0; i < 100 && service.busy; i++) SystemClock.sleep(100);
            }
            if (bound[0]) runOnMainSync(() -> getTargetContext().unbindService(connection));
        }
        finish(result.getString("stream", "").startsWith("FAILED") ? 0 : -1, result);
    }
}
