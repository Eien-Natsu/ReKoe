package org.eien.rekoe;

final class NativeEngine {
    static { System.loadLibrary("onnxruntime"); System.loadLibrary("rekoe"); }
    static native long create(String folder, int threads);
    static native long createVoice(String sharedFolder, String voiceFolder, int threads);
    static native void destroy(long handle);
    static native void reset(long handle);
    static native void inputGate(long handle, String model);
    static native float[] process(long handle, short[] pcm, int count);
    static native float[] flush(long handle);
    static native void testNoise(long handle, float[] noise);
}
