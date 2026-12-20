package org.eien.rekoe;

import org.json.JSONObject;
import org.junit.*;
import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import java.util.zip.*;
import static org.junit.Assert.*;

public final class VoicePackTest {
    private File root, fixture;
    private JSONObject manifest, shared;
    private Map<String, byte[]> content;
    @Before public void setup() throws Exception {
        root = Files.createTempDirectory("voices-test-").toFile();
        fixture = Files.createTempDirectory("voice-fixture-").toFile();
        shared = new JSONObject(); JSONObject required = new JSONObject(), assets = new JSONObject();
        for (String file : VoicePack.SHARED) {
            String hash = "a".repeat(64);
            shared.put(file, new JSONObject().put("sha256", hash)); required.put(file, hash);
        }
        content = new LinkedHashMap<>();
        content.put("dit.onnx", new byte[]{1, 2, 3, 4});
        content.put("spks.f32", new byte[1024]);
        content.put("gtm_k.f32", new byte[32768]); content.put("gtm_v.f32", new byte[32768]);
        for (Map.Entry<String, byte[]> row : content.entrySet()) {
            File file = new File(fixture, row.getKey()); Files.write(file.toPath(), row.getValue());
            assets.put(row.getKey(), new JSONObject().put("bytes", row.getValue().length).put("sha256", VoicePack.digest(file)));
        }
        manifest = new JSONObject().put("format_version", 1).put("id", "test-voice-v1").put("name", "测试音色")
                .put("engine", VoicePack.ENGINE).put("shared_assets", required).put("assets", assets);
    }
    @After public void cleanup() throws Exception { VoicePack.delete(root); VoicePack.delete(fixture); }
    private byte[] archive() throws Exception {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
            for (Map.Entry<String, byte[]> row : content.entrySet()) {
                zip.putNextEntry(new ZipEntry(row.getKey())); zip.write(row.getValue()); zip.closeEntry();
            }
            zip.putNextEntry(new ZipEntry("manifest.json"));
            zip.write(manifest.toString().getBytes(StandardCharsets.UTF_8)); zip.closeEntry();
        }
        return bytes.toByteArray();
    }
    private VoicePack extract() throws Exception { return VoicePack.extract(new ByteArrayInputStream(archive()), root, shared); }
    private void rejected() throws Exception {
        try (VoicePack ignored = extract()) { fail("Invalid pack accepted"); }
        catch (Exception expected) { assertEquals(0, Objects.requireNonNull(root.list()).length); }
    }
    @Test public void validPackCommitsWithoutSharedModels() throws Exception {
        try (VoicePack pack = extract()) {
            assertEquals("测试音色", pack.name);
            File destination = pack.commit(root);
            assertEquals(5, Objects.requireNonNull(destination.list()).length);
            assertFalse(new File(destination, "asr.onnx").exists());
        }
        assertEquals(1, Objects.requireNonNull(root.list()).length);
    }
    @Test public void failedInstallLeavesNoPartialVoice() throws Exception {
        try (VoicePack ignored = extract()) { }
        assertEquals(0, Objects.requireNonNull(root.list()).length);
    }
    @Test public void samePackCanBeImportedTwice() throws Exception {
        try (VoicePack pack = extract()) { pack.commit(root); }
        try (VoicePack pack = extract()) { assertEquals("test-voice-v1", pack.commit(root).getName()); }
        assertEquals(1, Objects.requireNonNull(root.list()).length);
    }
    @Test public void builtinVoiceCacheIsReusedAndRepaired() throws Exception {
        File directory = new File(root, "test-voice-v1");
        ModelFiles.Voice voice = new ModelFiles.Voice("test-voice-v1", "测试音色", directory, "test-voice-v1.rekoevoice");
        byte[] bytes = archive();
        ModelFiles.prepareBuiltinVoice(voice, shared, () -> new ByteArrayInputStream(bytes));
        ModelFiles.prepareBuiltinVoice(voice, shared, () -> { throw new AssertionError("Cached voice was reopened"); });
        File model = new File(directory, "dit.onnx");
        Files.write(model.toPath(), new byte[]{0});
        ModelFiles.prepareBuiltinVoice(voice, shared, () -> new ByteArrayInputStream(bytes));
        assertArrayEquals(content.get("dit.onnx"), Files.readAllBytes(model.toPath()));
        assertArrayEquals(new String[]{voice.id}, root.list());
    }
    @Test public void builtinVoiceMustMatchReleaseIndex() throws Exception {
        ModelFiles.Voice voice = new ModelFiles.Voice("another-id", "测试音色", new File(root, "another-id"), "another-id.rekoevoice");
        byte[] bytes = archive();
        assertThrows(IOException.class, () -> ModelFiles.prepareBuiltinVoice(voice, shared, () -> new ByteArrayInputStream(bytes)));
        assertArrayEquals(new String[0], root.list());
    }
    @Test public void conflictingIdCannotOverwriteInstalledVoice() throws Exception {
        try (VoicePack pack = extract()) { pack.commit(root); }
        manifest.put("name", "不同版本");
        try (VoicePack pack = extract()) {
            try { pack.commit(root); fail("Existing voice overwritten"); } catch (IOException expected) { }
        }
        assertEquals("测试音色", VoicePack.json(new File(root, "test-voice-v1/manifest.json")).getString("name"));
        assertEquals(1, Objects.requireNonNull(root.list()).length);
    }
    @Test public void invalidHashIsRejected() throws Exception { content.get("spks.f32")[0] = 1; rejected(); }
    @Test public void incompatibleEngineIsRejected() throws Exception { manifest.put("engine", "other"); rejected(); }
    @Test public void incompatibleSharedModelIsRejected() throws Exception {
        manifest.getJSONObject("shared_assets").put("asr.onnx", "b".repeat(64)); rejected();
    }
    @Test public void unsupportedVersionIsRejected() throws Exception { manifest.put("format_version", 2); rejected(); }
    @Test public void missingFileIsRejected() throws Exception { content.remove("gtm_k.f32"); rejected(); }
    @Test public void traversalIsRejected() throws Exception { content.put("../outside", new byte[]{1}); rejected(); assertFalse(new File(root.getParentFile(), "outside").exists()); }
    @Test public void invalidIdIsRejected() throws Exception { manifest.put("id", "../shared"); rejected(); }
    @Test public void invalidTensorSizeIsRejected() throws Exception {
        manifest.getJSONObject("assets").getJSONObject("spks.f32").put("bytes", 1028); rejected();
    }
    @Test public void nonFiniteConditioningIsRejected() throws Exception {
        byte[] value = content.get("spks.f32"); ByteBuffer.wrap(value).order(ByteOrder.LITTLE_ENDIAN).putFloat(Float.NaN);
        File file = new File(fixture, "nan"); Files.write(file.toPath(), value);
        manifest.getJSONObject("assets").getJSONObject("spks.f32").put("sha256", VoicePack.digest(file)); rejected();
    }
    @Test public void extractionLimitStopsOversizedConditioning() throws Exception {
        content.put("gtm_k.f32", new byte[32769]); rejected();
    }
}
