package org.eien.rekoe;

import android.content.Context;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

final class ModelFiles {
    private static final String BUILTIN_ASSETS = "builtin-voices";

    static final class Voice {
        final String id, name;
        final File directory;
        final String asset;
        Voice(String id, String name, File directory) { this(id, name, directory, null); }
        Voice(String id, String name, File directory, String asset) {
            this.id = id; this.name = name; this.directory = directory; this.asset = asset;
        }
        boolean isBuiltin() { return asset != null; }
        @Override public String toString() { return name; }
    }
    private static JSONObject assetJson(Context context, String asset) throws Exception {
        try (InputStream in = context.getAssets().open(asset); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192]; int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            return new JSONObject(new String(out.toByteArray(), StandardCharsets.UTF_8));
        }
    }
    static JSONObject sharedSpec(Context context) throws Exception {
        return assetJson(context, "shared/manifest.json").getJSONObject("assets");
    }
    static File voicesRoot(Context context) { return new File(context.getFilesDir(), "voices"); }
    static List<Voice> voices(Context context) throws Exception {
        ArrayList<Voice> result = new ArrayList<>();
        Set<String> ids = new HashSet<>();
        String[] bundled = context.getAssets().list(BUILTIN_ASSETS);
        if (bundled != null && Arrays.asList(bundled).contains("manifest.json")) {
            JSONArray entries = assetJson(context, BUILTIN_ASSETS + "/manifest.json").getJSONArray("voices");
            for (int i = 0; i < entries.length(); i++) {
                JSONObject entry = entries.getJSONObject(i);
                String id = entry.getString("id"), hash = entry.getString("sha256");
                if (!id.matches("[a-z0-9][a-z0-9_-]{0,79}") || !ids.add(id) || !hash.matches("[a-f0-9]{64}")) {
                    throw new IOException("内置音色清单无效");
                }
                File root = new File(context.getCacheDir(), BUILTIN_ASSETS + "/" + hash);
                result.add(new Voice(id, entry.getString("name"), new File(root, id), BUILTIN_ASSETS + "/" + id + ".rekoevoice"));
            }
        }
        File[] folders = voicesRoot(context).listFiles(File::isDirectory);
        if (folders != null) {
            Arrays.sort(folders, Comparator.comparing(File::getName));
            for (File folder : folders) {
                if (folder.getName().startsWith(".")) continue;
                try {
                    JSONObject spec = VoicePack.json(new File(folder, "manifest.json"));
                    if (!folder.getName().equals(spec.getString("id")) || ids.contains(folder.getName())) continue;
                    result.add(new Voice(spec.getString("id"), spec.getString("name"), folder));
                } catch (Exception ignored) { }
            }
        }
        return Collections.unmodifiableList(result);
    }
    static Voice find(List<Voice> voices, String id) throws IOException {
        for (Voice voice : voices) if (voice.id.equals(id)) return voice;
        throw new IOException("找不到该音色包，请重新导入");
    }
    static long load(Context context, File builtin, Voice voice) throws Exception {
        JSONObject shared = sharedSpec(context);
        if (voice.isBuiltin()) prepareBuiltinVoice(voice, shared, () -> context.getAssets().open(voice.asset));
        else VoicePack.verify(voice.directory, VoicePack.json(new File(voice.directory, "manifest.json")), shared);
        return loadChecked(builtin, voice.directory);
    }
    interface PackSource { InputStream open() throws IOException; }

    static synchronized void prepareBuiltinVoice(Voice voice, JSONObject shared, PackSource asset) throws Exception {
        if (voice.directory.exists()) {
            try {
                JSONObject manifest = VoicePack.json(new File(voice.directory, "manifest.json"));
                verifyBuiltinVoice(voice, manifest);
                VoicePack.verify(voice.directory, manifest, shared);
                return;
            } catch (Exception error) {
                VoicePack.delete(voice.directory);
            }
        }
        File root = voice.directory.getParentFile();
        try (InputStream source = asset.open();
             VoicePack pack = VoicePack.extract(source, root, shared)) {
            verifyBuiltinVoice(voice, pack.manifest);
            pack.commit(root);
        }
    }
    private static void verifyBuiltinVoice(Voice voice, JSONObject manifest) throws Exception {
        if (!voice.id.equals(manifest.getString("id")) || !voice.name.equals(manifest.getString("name"))) {
            throw new IOException("内置音色与清单不匹配");
        }
    }
    static long loadChecked(File builtin, File voice) throws Exception {
        long engine = NativeEngine.createVoice(builtin.getAbsolutePath(), voice.getAbsolutePath(), 4);
        try {
            // Validate all three sessions and their tensor contracts before activation.
            int samples = 0;
            for (int i = 0; i < 4; i++) {
                float[] wave = NativeEngine.process(engine, new short[2560], 2560);
                for (float value : wave) if (!Float.isFinite(value)) throw new IOException("音色模型输出无效");
                samples += wave.length;
            }
            float[] tail = NativeEngine.flush(engine);
            for (float value : tail) if (!Float.isFinite(value)) throw new IOException("音色模型输出无效");
            if (samples + tail.length == 0) throw new IOException("音色模型没有生成音频");
            NativeEngine.reset(engine);
            return engine;
        } catch (Exception error) { NativeEngine.destroy(engine); throw error; }
    }
    static File prepare(Context context) throws Exception {
        JSONObject spec = assetJson(context, "shared/manifest.json");
        File folder = new File(context.getFilesDir(), spec.getString("id"));
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("无法创建模型目录");
        JSONObject assets = spec.getJSONObject("assets");
        if (assets.length() != VoicePack.SHARED.size()) throw new IOException("共享模型清单无效");
        for (java.util.Iterator<String> names = assets.keys(); names.hasNext();) {
            String name = names.next();
            if (!VoicePack.SHARED.contains(name)) throw new IOException("共享模型文件无效");
            JSONObject entry = assets.getJSONObject(name);
            File file = new File(folder, name);
            if (file.length() == entry.getLong("bytes") && digest(file).equals(entry.getString("sha256"))) continue;
            File partial = new File(folder, name + ".partial");
            try (InputStream in = context.getAssets().open("shared/" + name); OutputStream out = new FileOutputStream(partial)) {
                byte[] buffer = new byte[65536]; int n;
                while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            }
            if (!digest(partial).equals(entry.getString("sha256"))) throw new IOException("模型校验失败：" + name);
            if (!partial.renameTo(file)) throw new IOException("无法保存模型：" + name);
        }
        return folder;
    }
    static String digest(File file) throws Exception {
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[65536]; int n;
            while ((n = in.read(buffer)) != -1) hash.update(buffer, 0, n);
        }
        StringBuilder result = new StringBuilder();
        for (byte b : hash.digest()) result.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
        return result.toString();
    }
    static File prepareInput(Context context) throws Exception {
        JSONObject spec;
        try (InputStream in = context.getAssets().open("input/manifest.json"); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192]; int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            spec = new JSONObject(out.toString(StandardCharsets.UTF_8.name()));
        }
        String name = spec.getString("file");
        if (!"silero_vad.onnx".equals(name)) throw new IOException("输入模型清单无效");
        File folder = new File(context.getFilesDir(), "input-model");
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("无法创建输入模型目录");
        File file = new File(folder, name);
        if (file.length() == spec.getLong("bytes") && digest(file).equals(spec.getString("sha256"))) return file;
        File partial = new File(folder, name + ".partial");
        try {
            try (InputStream in = context.getAssets().open("input/" + name); OutputStream out = new FileOutputStream(partial)) {
                byte[] buffer = new byte[65536]; int n;
                while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n);
            }
            if (partial.length() != spec.getLong("bytes") || !digest(partial).equals(spec.getString("sha256")))
                throw new IOException("输入模型校验失败");
            if (!partial.renameTo(file)) throw new IOException("无法保存输入模型");
            return file;
        } finally { if (partial.exists()) partial.delete(); }
    }
}
