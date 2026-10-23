package org.eien.rekoe;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Objects;

final class OutputRouter {
    static final class Device {
        final int id;
        final String label;
        Device(int id, String label) { this.id = id; this.label = label; }
        @Override public boolean equals(Object other) {
            if (!(other instanceof Device)) return false;
            Device device = (Device)other;
            return id == device.id && label.equals(device.label);
        }
        @Override public int hashCode() { return Objects.hash(id, label); }
    }
    interface Target { boolean prefer(int deviceId); }

    private final Device system;
    private List<Device> devices;
    private final List<Target> targets = new ArrayList<>();
    private int selected;

    OutputRouter() { this("系统默认"); }
    OutputRouter(String defaultLabel) { system = new Device(0, defaultLabel); devices = Collections.singletonList(system); }

    synchronized List<Device> devices() { return devices; }
    synchronized Device selected() {
        for (Device device : devices) if (device.id == selected) return device;
        return system;
    }
    synchronized boolean update(List<Device> available) {
        List<Device> next = new ArrayList<>();
        next.add(system);
        for (Device device : available) if (device.id != 0) next.add(device);
        devices = Collections.unmodifiableList(next);
        if (contains(selected)) return false;
        selected = 0;
        for (Target target : targets) target.prefer(0);
        return true;
    }
    synchronized boolean select(int id) {
        if (!contains(id)) return false;
        if (id == selected) return true;
        // Restore already-updated players if another player rejects the route.
        for (int i = 0; i < targets.size(); i++) {
            if (!targets.get(i).prefer(id)) {
                for (int j = 0; j <= i; j++) targets.get(j).prefer(selected);
                return false;
            }
        }
        selected = id;
        return true;
    }
    synchronized boolean attach(Target target) {
        if (!target.prefer(selected)) return false;
        targets.add(target);
        return true;
    }
    synchronized void detach(Target target) { targets.remove(target); }
    synchronized boolean reapply() {
        for (Target target : targets) if (!target.prefer(selected)) return false;
        return true;
    }
    private boolean contains(int id) {
        for (Device device : devices) if (device.id == id) return true;
        return false;
    }
}
