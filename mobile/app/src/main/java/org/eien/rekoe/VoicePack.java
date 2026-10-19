package org.eien.rekoe;

import org.json.JSONObject;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

final class VoicePack implements AutoCloseable {
    static final String ENGINE = "meanvc2-120ms-40ms-fp32-s2-v1";
    static final List<String> SHARED = Arrays.asList("asr.onnx", "vocos.onnx", "mel_matrix.f32");
    static final List<String> FILES = Arrays.asList("dit.onnx", "spks.f32", "gtm_k.f32", "gtm_v.f32");
    private static final long MAX_MODEL = 100L * 1024 * 1024;
    final File directory;
    final JSONObject manifest;
    final String id, name;
    private boolean committed;

    private VoicePack(File directory, JSONObject manifest) throws Exception {
        this.directory = directory; this.manifest = manifest;
        id = manifest.getString("id"); name = manifest.getString("name");
    }
    static String digest(File file) throws Exception {
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[65536]; int n;
            while ((n = in.read(buffer)) != -1) hash.update(buffer, 0, n);
        }
        StringBuilder out = new StringBuilder();
        for (byte b : hash.digest()) out.append(String.format(Locale.ROOT, "%02x", b & 255));
        return out.toString();
    }
    static JSONObject json(File file) throws Exception {
        if (file.length() > 65536) throw new IOException("音色包清单过大");
        return new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8));
    }
    static void verify(File directory, JSONObject manifest, JSONObject shared) throws Exception {
        String id = manifest.getString("id"), name = manifest.getString("name");
        if (!id.matches("[a-z0-9][a-z0-9_-]{0,79}"))
            throw new IOException("音色包编号无效");
        if (name.trim().isEmpty() || name.length() > 64 || name.chars().anyMatch(c -> Character.isISOControl(c)))
            throw new IOException("音色名称无效");
        if (manifest.getInt("format_version") != 1 || !ENGINE.equals(manifest.getString("engine")))
            throw new IOException("此音色包与当前变声引擎不兼容");
        JSONObject required = manifest.getJSONObject("shared_assets");
        if (required.length() != SHARED.size()) throw new IOException("共享模型清单不完整");
        for (String file : SHARED)
            if (!shared.getJSONObject(file).getString("sha256").equals(required.getString(file)))
                throw new IOException("音色包需要不同版本的共享模型：" + file);
        JSONObject assets = manifest.getJSONObject("assets");
        if (assets.length() != FILES.size()) throw new IOException("音色文件清单不完整");
        for (String file : FILES) {
            JSONObject spec = assets.getJSONObject(file);
            long size = spec.getLong("bytes");
            long expected = file.equals("spks.f32") ? 1024 : 32768;
            if (size <= 0 || size > MAX_MODEL || (!file.equals("dit.onnx") && size != expected))
                throw new IOException("音色文件尺寸不兼容：" + file);
            File path = new File(directory, file);
            if (path.length() != size || !digest(path).equals(spec.getString("sha256")))
                throw new IOException("音色包校验失败：" + file);
            if (!file.equals("dit.onnx")) {
                ByteBuffer values = ByteBuffer.wrap(Files.readAllBytes(path.toPath())).order(ByteOrder.LITTLE_ENDIAN);
                while (values.hasRemaining()) if (!Float.isFinite(values.getFloat()))
                    throw new IOException("音色条件包含无效数值：" + file);
            }
        }
    }
    static VoicePack extract(InputStream source, File root, JSONObject shared) throws Exception {
        if (!root.isDirectory() && !root.mkdirs()) throw new IOException("无法创建音色目录");
        File stage = Files.createTempDirectory(root.toPath(), ".import-").toFile();
        boolean success = false;
        try (ZipInputStream zip = new ZipInputStream(source)) {
            Set<String> seen = new HashSet<>(); ZipEntry entry;
            while ((entry = zip.getNextEntry()) != null) {
                String name = entry.getName();
                if ((!FILES.contains(name) && !name.equals("manifest.json")) || entry.isDirectory() || !seen.add(name))
                    throw new IOException("音色包包含重复或不支持的文件：" + name);
                long limit = name.equals("dit.onnx") ? MAX_MODEL : name.equals("manifest.json") ? 65536 : 32768;
                try (OutputStream out = new FileOutputStream(new File(stage, name))) {
                    byte[] buffer = new byte[65536]; int n; long total = 0;
                    while ((n = zip.read(buffer)) != -1) {
                        total += n;
                        if (total > limit) throw new IOException("音色包文件超过大小限制：" + name);
                        out.write(buffer, 0, n);
                    }
                }
                zip.closeEntry();
            }
            if (seen.size() != FILES.size() + 1) throw new IOException("音色包文件缺失");
            JSONObject manifest = json(new File(stage, "manifest.json"));
            verify(stage, manifest, shared);
            VoicePack pack = new VoicePack(stage, manifest); success = true; return pack;
        } finally { if (!success) delete(stage); }
    }
    File commit(File root) throws Exception {
        File target = new File(root, id);
        if (target.exists()) {
            if (!digest(new File(target, "manifest.json")).equals(digest(new File(directory, "manifest.json"))))
                throw new IOException("该音色编号已存在，请使用新版本编号");
            for (String file : FILES)
                if (!digest(new File(target, file)).equals(manifest.getJSONObject("assets").getJSONObject(file).getString("sha256")))
                    throw new IOException("已有音色包损坏，请移除后重新导入");
            return target;
        }
        if (!directory.renameTo(target)) throw new IOException("无法保存音色包");
        committed = true; return target;
    }
    static void delete(File file) throws IOException {
        File[] children = file.listFiles();
        if (children != null) for (File child : children) delete(child);
        if (file.exists() && !file.delete()) throw new IOException("无法清理音色临时文件");
    }
    @Override public void close() throws IOException { if (!committed) delete(directory); }
}
