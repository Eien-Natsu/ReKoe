package org.eien.rekoe;

import android.Manifest;
import android.bluetooth.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.media.*;
import android.os.Build;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;

final class BluetoothAudio implements AutoCloseable {
    private final Context context;
    private final AudioManager manager;
    private final BluetoothAdapter adapter;
    private final Runnable changed;
    private volatile BluetoothA2dp media;
    private volatile BluetoothHeadset headset;
    private boolean mediaRequested, headsetRequested, closed;
    private volatile boolean captureRequested;
    private final BluetoothProfile.ServiceListener listener = new BluetoothProfile.ServiceListener() {
        @Override public void onServiceConnected(int profile, BluetoothProfile proxy) {
            if (closed) { adapter.closeProfileProxy(profile, proxy); return; }
            if (profile == BluetoothProfile.A2DP) media = (BluetoothA2dp)proxy;
            if (profile == BluetoothProfile.HEADSET) headset = (BluetoothHeadset)proxy;
            changed.run();
        }
        @Override public void onServiceDisconnected(int profile) {
            if (profile == BluetoothProfile.A2DP) { media = null; mediaRequested = false; }
            if (profile == BluetoothProfile.HEADSET) { headset = null; headsetRequested = false; }
            changed.run();
        }
    };
    private final BroadcastReceiver playbackChanged = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent intent) { changed.run(); }
    };
    BluetoothAudio(Context context, Runnable changed) {
        this.context = context; this.changed = changed;
        manager = context.getSystemService(AudioManager.class);
        BluetoothManager bluetooth = context.getSystemService(BluetoothManager.class);
        adapter = bluetooth == null ? null : bluetooth.getAdapter();
        IntentFilter filter = new IntentFilter(BluetoothA2dp.ACTION_PLAYING_STATE_CHANGED);
        filter.addAction(BluetoothA2dp.ACTION_CONNECTION_STATE_CHANGED);
        filter.addAction(BluetoothHeadset.ACTION_CONNECTION_STATE_CHANGED);
        if (Build.VERSION.SDK_INT >= 33) context.registerReceiver(playbackChanged, filter, Context.RECEIVER_EXPORTED);
        else context.registerReceiver(playbackChanged, filter);
        refresh();
    }
    boolean permitted() {
        return Build.VERSION.SDK_INT < 31 || context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)
                == PackageManager.PERMISSION_GRANTED;
    }
    void refresh() {
        if (closed || adapter == null || !permitted()) return;
        if (!mediaRequested) mediaRequested = adapter.getProfileProxy(context, listener, BluetoothProfile.A2DP);
        if (!headsetRequested) headsetRequested = adapter.getProfileProxy(context, listener, BluetoothProfile.HEADSET);
    }
    static final class Peer {
        final String address, name;
        final boolean playing;
        Peer(String address, String name, boolean playing) {
            this.address = address; this.name = name == null ? "" : name; this.playing = playing;
        }
    }
    static boolean connected(String address, List<Peer> peers) {
        if (address.isEmpty()) return !peers.isEmpty();
        for (Peer peer : peers) if (address.equalsIgnoreCase(peer.address)) return true;
        return false;
    }
    static String connectedName(String address, boolean playing, List<Peer> peers) {
        if (!address.isEmpty()) {
            for (Peer peer : peers) if (address.equalsIgnoreCase(peer.address)) return peer.name;
            return "";
        }
        if (playing) for (Peer peer : peers) if (peer.playing) return peer.name;
        return peers.size() == 1 ? peers.get(0).name : "";
    }
    private String address(AudioDeviceInfo device) {
        String address = device.getAddress();
        return BluetoothAdapter.checkBluetoothAddress(address) && !"00:00:00:00:00:00".equals(address) ? address : "";
    }
    private List<Peer> peers(int type) {
        if (!permitted()) return null;
        BluetoothProfile profile = type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ? media
                : type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ? headset : null;
        if (profile == null) return null;
        try {
            List<Peer> peers = new ArrayList<>();
            for (BluetoothDevice device : profile.getConnectedDevices()) peers.add(new Peer(device.getAddress(), device.getName(),
                    type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP && ((BluetoothA2dp)profile).isA2dpPlaying(device)));
            return peers;
        } catch (SecurityException ignored) { return null; }
    }
    boolean available(AudioDeviceInfo device) {
        List<Peer> peers = peers(device.getType());
        if (peers == null && device.isSink() && (device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP
                || device.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO)) return false;
        return peers == null || connected(address(device), peers);
    }
    String name(AudioDeviceInfo device, boolean playing) {
        List<Peer> peers = peers(device.getType());
        return peers == null ? "" : connectedName(address(device), playing, peers);
    }
    boolean independentMedia() {
        List<Peer> outputs = peers(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP), inputs = peers(AudioDeviceInfo.TYPE_BLUETOOTH_SCO);
        if (outputs == null || inputs == null) return true;
        for (Peer output : outputs) if (!connected(output.address, inputs)) return true;
        return false;
    }
    boolean mediaPlaying() {
        if (!permitted() || media == null) return false;
        try {
            for (BluetoothDevice device : media.getConnectedDevices()) if (media.isA2dpPlaying(device)) return true;
        } catch (SecurityException ignored) { }
        return false;
    }
    void startCapture(AudioDeviceInfo input, BooleanSupplier cancelled) throws Exception {
        if (input == null || (input.getType() != AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                && input.getType() != AudioDeviceInfo.TYPE_BLE_HEADSET)) return;
        if (!permitted()) throw new IllegalStateException("需要蓝牙设备权限才能使用耳机麦克风");
        captureRequested = true;
        if (Build.VERSION.SDK_INT >= 31) {
            AudioDeviceInfo output = null;
            for (AudioDeviceInfo d : manager.getAvailableCommunicationDevices())
                if (d.getType() == input.getType() && (input.getAddress().isEmpty() || input.getAddress().equals(d.getAddress())))
                    { output = d; break; }
            if (output == null || !manager.setCommunicationDevice(output))
                throw new IllegalStateException("无法连接蓝牙麦克风");
        } else {
            CountDownLatch connected = new CountDownLatch(1);
            BroadcastReceiver receiver = new BroadcastReceiver() {
                @Override public void onReceive(Context c, Intent intent) {
                    if (intent.getIntExtra(AudioManager.EXTRA_SCO_AUDIO_STATE, -1) == AudioManager.SCO_AUDIO_STATE_CONNECTED)
                        connected.countDown();
                }
            };
            context.registerReceiver(receiver, new IntentFilter(AudioManager.ACTION_SCO_AUDIO_STATE_UPDATED));
            try {
                manager.startBluetoothSco();
                for (int i = 0; i < 120; i++) {
                    if (cancelled.getAsBoolean()) throw new InterruptedException("已取消启动");
                    if (connected.await(100, TimeUnit.MILLISECONDS)) return;
                }
                throw new IllegalStateException("蓝牙麦克风连接超时");
            } finally { context.unregisterReceiver(receiver); }
        }
    }
    void stopCapture() {
        if (!captureRequested) return;
        captureRequested = false;
        if (Build.VERSION.SDK_INT >= 31) manager.clearCommunicationDevice(); else manager.stopBluetoothSco();
    }
    @Override public void close() {
        closed = true;
        stopCapture();
        context.unregisterReceiver(playbackChanged);
        if (media != null) adapter.closeProfileProxy(BluetoothProfile.A2DP, media);
        if (headset != null) adapter.closeProfileProxy(BluetoothProfile.HEADSET, headset);
    }
}
