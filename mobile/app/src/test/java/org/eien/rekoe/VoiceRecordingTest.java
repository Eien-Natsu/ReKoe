package org.eien.rekoe;

import org.junit.*;
import java.io.*;
import java.nio.*;
import java.nio.file.Files;
import java.util.Arrays;
import static org.junit.Assert.*;

public final class VoiceRecordingTest {
    private File root;
    private VoiceRecording recording;
    @Before public void setup() throws Exception {
        root = Files.createTempDirectory("recording-test-").toFile();
        recording = new VoiceRecording(root, "test-voice");
    }
    @After public void cleanup() throws Exception { recording.close(); VoicePack.delete(root); }

    private short[] pcm(File file) throws Exception {
        byte[] bytes = Files.readAllBytes(file.toPath());
        ByteBuffer wav = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
        assertEquals("RIFF", new String(bytes, 0, 4, java.nio.charset.StandardCharsets.US_ASCII));
        assertEquals(bytes.length - 8, wav.getInt(4));
        assertEquals(16000, wav.getInt(24));
        assertEquals(bytes.length - 44, wav.getInt(40));
        short[] values = new short[(bytes.length - 44) / 2];
        wav.position(44); wav.asShortBuffer().get(values);
        return values;
    }

    @Test public void disabledCreatesNoFiles() throws Exception {
        recording.write(new short[]{1, 2, 3}, false);
        recording.close();
        assertEquals(0, root.list().length);
        assertNull(recording.lastSaved());
        assertEquals(0, recording.samples);
    }
    @Test public void enabledWritesOnlySelectedAudio() throws Exception {
        recording.write(new short[]{9}, false);
        recording.write(new short[]{1, -2}, true);
        recording.write(new short[]{3}, true);
        recording.write(new short[]{8}, false);
        assertArrayEquals(new short[]{1, -2, 3}, pcm(recording.lastSaved()));
        assertEquals(3, recording.samples);
    }
    @Test public void togglingProducesSeparateRecordings() throws Exception {
        recording.write(new short[]{1}, true);
        recording.write(new short[]{9}, false);
        File first = recording.lastSaved();
        recording.write(new short[]{2, 3}, true);
        recording.close();
        assertEquals(2, recording.saved.size());
        assertNotEquals(first, recording.lastSaved());
        assertArrayEquals(new short[]{1}, pcm(first));
        assertArrayEquals(new short[]{2, 3}, pcm(recording.lastSaved()));
        assertEquals(3, recording.samples);
    }
    @Test public void emptyOutputCreatesNoFileEvenWhenEnabled() throws Exception {
        recording.write(new short[0], true);
        recording.close();
        assertEquals(0, root.list().length);
    }
    @Test public void closeFinalizesCurrentSegmentAndIsIdempotent() throws Exception {
        recording.write(new short[]{-32768, 32767}, true);
        recording.close(); recording.close();
        assertEquals(1, recording.saved.size());
        assertArrayEquals(new short[]{-32768, 32767}, pcm(recording.lastSaved()));
    }
    @Test public void disabledSessionPreservesOlderRecording() throws Exception {
        recording.write(new short[]{1}, true);
        recording.close();
        File previous = recording.lastSaved();
        byte[] before = Files.readAllBytes(previous.toPath());
        try (VoiceRecording next = new VoiceRecording(root, "test-voice")) {
            next.write(new short[]{8}, false);
            assertNull(next.lastSaved());
        }
        assertTrue(Arrays.equals(before, Files.readAllBytes(previous.toPath())));
        assertEquals(1, root.list().length);
    }
    @Test public void unwritableDestinationDoesNotCreateRecording() throws Exception {
        File invalid = new File(root, "not-a-directory");
        Files.write(invalid.toPath(), new byte[]{1});
        try (VoiceRecording failed = new VoiceRecording(invalid, "test-voice")) {
            try { failed.write(new short[]{1}, true); fail("Invalid destination accepted"); }
            catch (IOException expected) { }
            failed.write(new short[]{2}, false);
            assertNull(failed.lastSaved());
            assertEquals(0, failed.samples);
        }
    }
}
