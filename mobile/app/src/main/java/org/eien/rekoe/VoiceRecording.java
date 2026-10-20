package org.eien.rekoe;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

final class VoiceRecording implements AutoCloseable {
    private final File folder;
    private final String voiceId;
    private WaveFile writer;
    private File active;
    final List<File> saved = new ArrayList<>();
    long samples;

    VoiceRecording(File folder, String voiceId) { this.folder = folder; this.voiceId = voiceId; }

    void write(short[] pcm, boolean enabled) throws IOException {
        if (!enabled) { close(); return; }
        if (pcm.length == 0) return;
        if (writer == null) {
            active = File.createTempFile("voice-" + voiceId + "-", ".wav", folder);
            try { writer = new WaveFile(active); }
            catch (IOException error) { active.delete(); active = null; throw error; }
        }
        writer.write(pcm);
        samples += pcm.length;
    }

    File lastSaved() { return saved.isEmpty() ? null : saved.get(saved.size() - 1); }

    @Override public void close() throws IOException {
        if (writer == null) return;
        WaveFile closing = writer;
        File completed = active;
        writer = null; active = null;
        try { closing.close(); saved.add(completed); }
        catch (IOException error) { completed.delete(); throw error; }
    }
}
