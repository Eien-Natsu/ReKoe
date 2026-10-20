package org.eien.rekoe;

import android.app.Instrumentation;
import android.os.Bundle;
import org.json.*;
import java.io.*;
import java.nio.*;
import java.util.Arrays;

public final class DeviceProbe extends Instrumentation {
    private Bundle args;
    @Override public void onCreate(Bundle args) { super.onCreate(args); this.args = args; start(); }
    static byte[] read(File file) throws IOException {
        try (InputStream in = new FileInputStream(file); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[65536]; int n;
            while ((n = in.read(buffer)) != -1) out.write(buffer, 0, n); return out.toByteArray();
        }
    }
    @Override public void onStart() {
        Bundle result = new Bundle(); long engine = 0;
        try {
            if ("microphone".equals(args.getString("mode"))) { microphone(result); return; }
            File folder = new File(getTargetContext().getFilesDir(), "probe");
            long begin = System.nanoTime();
            String voiceId = args.getString("voice_id", "");
            File builtin = ModelFiles.prepare(getTargetContext());
            ModelFiles.Voice voice = ModelFiles.find(ModelFiles.voices(getTargetContext(), builtin), voiceId);
            engine = ModelFiles.load(getTargetContext(), builtin, voice);
            double loadMs = (System.nanoTime() - begin) / 1e6;
            JSONObject manifest = new JSONObject(new String(read(new File(folder, "inputs.json")), java.nio.charset.StandardCharsets.UTF_8));
            JSONArray cases = manifest.getJSONArray("sources"), rows = new JSONArray();
            for (int c = 0; c < cases.length(); c++) {
                String name = cases.getString(c);
                ByteBuffer pcmBytes = ByteBuffer.wrap(read(new File(folder, name + ".pcm"))).order(ByteOrder.LITTLE_ENDIAN);
                short[] pcm = new short[pcmBytes.remaining() / 2]; pcmBytes.asShortBuffer().get(pcm);
                ByteBuffer noiseBytes = ByteBuffer.wrap(read(new File(folder, name + ".noise"))).order(ByteOrder.LITTLE_ENDIAN);
                float[] noise = new float[noiseBytes.remaining() / 4]; noiseBytes.asFloatBuffer().get(noise);
                NativeEngine.reset(engine); NativeEngine.testNoise(engine, noise);
                JSONArray times = new JSONArray(); int samples = 0;
                try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(new FileOutputStream(new File(folder, name + ".f32")), 65536))) {
                    begin = System.nanoTime();
                    for (int pos = 0; pos < pcm.length; pos += 2560) {
                        short[] chunk = Arrays.copyOfRange(pcm, pos, Math.min(pcm.length, pos + 2560));
                        long tick = System.nanoTime(); float[] wave = NativeEngine.process(engine, chunk, chunk.length);
                        times.put((System.nanoTime() - tick) / 1e6); samples += wave.length;
                        for (float value : wave) out.writeInt(Integer.reverseBytes(Float.floatToIntBits(value)));
                    }
                    float[] tail = NativeEngine.flush(engine); samples += tail.length;
                    for (float value : tail) out.writeInt(Integer.reverseBytes(Float.floatToIntBits(value)));
                }
                double elapsed = (System.nanoTime() - begin) / 1e9;
                rows.put(new JSONObject().put("source", name).put("samples", samples).put("seconds", elapsed)
                        .put("rtf", elapsed / (pcm.length / 16000.0)).put("chunk_ms", times));
            }
            // Also verify a reset returns to fresh normal noise rather than
            // reusing the finite test feed. The long paired source crosses
            // both ASR and DiT positional-cache resets.
            NativeEngine.reset(engine); NativeEngine.testNoise(engine, new float[0]);
            begin = System.nanoTime(); int longSamples = 0;
            for (int i = 0; i < 16; i++) longSamples += NativeEngine.process(engine, new short[2560], 2560).length;
            longSamples += NativeEngine.flush(engine).length;
            JSONObject report = new JSONObject().put("load_ms", loadMs).put("rows", rows).put("voice_id", voiceId)
                    .put("external_voice", true)
                    .put("voice_directory", voice.directory.getName())
                    .put("random_noise_reset_input_seconds", 2.56).put("random_noise_reset_output_samples", longSamples)
                    .put("random_noise_reset_rtf", (System.nanoTime() - begin) / 1e9 / 2.56);
            try (FileOutputStream out = new FileOutputStream(new File(folder, "device.json"))) {
                out.write(report.toString(2).getBytes(java.nio.charset.StandardCharsets.UTF_8));
            }
            result.putString("stream", "ReKoe device inference passed\n" + report.toString());
            finish(-1, result);
        } catch (Throwable error) {
            result.putString("stream", "FAILED: " + android.util.Log.getStackTraceString(error)); finish(0, result);
        } finally { if (engine != 0) NativeEngine.destroy(engine); }
    }
    private void microphone(Bundle result) throws Exception {
        MainActivity activity = (MainActivity)startActivitySync(new android.content.Intent(getTargetContext(), MainActivity.class)
                .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
        for (int i = 0; i < 300 && (activity.serviceForProbe() == null || !activity.serviceForProbe().ready); i++) Thread.sleep(100);
        VoiceService service = activity.serviceForProbe();
        if (service == null || !service.ready) throw new IllegalStateException("App did not reach ready state");
        boolean record = Boolean.parseBoolean(args.getString("record", "false"));
        runOnMainSync(() -> { service.setRecordingEnabled(record); activity.startForProbe(); });
        Thread.sleep(15000);
        service.stopVoice();
        for (int i = 0; i < 100 && service.busy; i++) Thread.sleep(100);
        if (service.busy) throw new IllegalStateException("Microphone did not stop");
        Thread.sleep(300);
        String metrics = new String(read(new File(getTargetContext().getFilesDir(), "live_session.json")), java.nio.charset.StandardCharsets.UTF_8);
        JSONObject report = new JSONObject(metrics);
        if (!report.isNull("failure") || report.getLong("output_samples") < 16000 * 5) throw new IllegalStateException(metrics);
        if (report.getInt("output_device_type") == 0 || !report.isNull("recording_error")) throw new IllegalStateException(metrics);
        if (record != (report.getLong("recorded_samples") > 0)) throw new IllegalStateException(metrics);
        result.putString("stream", "ReKoe live microphone passed\n" + metrics);
        finish(-1, result);
    }
}
